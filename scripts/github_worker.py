"""
scripts/github_worker.py
Runs inside GitHub Actions. Downloads PDF from B2, extracts text,
processes questions, updates Supabase. No FastAPI dependency.
"""
from __future__ import annotations

import io
import json
import logging
import os
import random
import re
import sys
import time
from datetime import datetime, timezone

import boto3
from botocore.client import Config
from google import genai
from google.genai import errors, types
from pypdf import PdfReader, PdfWriter
from supabase import create_client, Client

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger("github_worker")

# ── Env ───────────────────────────────────────────────────────────────────────

RECORD_ID   = os.environ["RECORD_ID"]
FILE_KEY    = os.environ["FILE_KEY"]
MIME_TYPE   = os.environ["MIME_TYPE"]
COURSE_NAME = os.environ.get("COURSE_NAME", "")
INSTITUTION = os.environ.get("INSTITUTION", "")

GEMINI_API_KEY      = os.environ["GEMINI_API_KEY"]
GEMINI_VISION_MODEL = os.environ.get("GEMINI_VISION_MODEL", "gemini-3.5-flash")
GEMINI_TEXT_MODEL   = os.environ.get("GEMINI_TEXT_MODEL",   "gemini-3.5-flash")
FALLBACK_MODEL      = os.environ.get("GEMINI_FALLBACK_MODEL", "gemini-3.1-flash-lite")

B2_ENDPOINT = os.environ["B2_ENDPOINT"]
B2_KEY_ID   = os.environ["B2_KEY_ID"]
B2_APP_KEY  = os.environ["B2_APP_KEY"]
B2_BUCKET   = os.environ.get("B2_BUCKET_NAME", "sparkl-questions")

SUPABASE_URL         = os.environ["SUPABASE_URL"]
SUPABASE_SERVICE_KEY = os.environ["SUPABASE_SERVICE_KEY"]

# ── Clients ───────────────────────────────────────────────────────────────────

def _b2():
    endpoint = B2_ENDPOINT if B2_ENDPOINT.startswith("http") else f"https://{B2_ENDPOINT}"
    return boto3.client(
        "s3",
        endpoint_url=endpoint,
        aws_access_key_id=B2_KEY_ID,
        aws_secret_access_key=B2_APP_KEY,
        config=Config(signature_version="s3v4"),
    )

def _supabase() -> Client:
    return create_client(SUPABASE_URL, SUPABASE_SERVICE_KEY)

gemini = genai.Client(api_key=GEMINI_API_KEY)

# ── Gemini retry helper ───────────────────────────────────────────────────────

def generate_with_retry(primary_model, contents, config, attempts: int = 4):
    models = [primary_model]
    if FALLBACK_MODEL and FALLBACK_MODEL != primary_model:
        models.append(FALLBACK_MODEL)

    last_err = None
    for model in models:
        for i in range(attempts):
            try:
                return gemini.models.generate_content(
                    model=model, contents=contents, config=config
                )
            except errors.APIError as e:
                code = getattr(e, "code", None)
                last_err = e
                if code == 404:
                    logger.warning("%s not available (404), trying next model", model)
                    break
                if code in (429, 500, 503, 504):
                    wait = min(60, 3 * 2 ** i) + random.random()
                    logger.warning(
                        "%s got %s, retry %d/%d in %.0fs",
                        model, code, i + 1, attempts, wait,
                    )
                    time.sleep(wait)
                    continue
                raise
    raise last_err

# ── B2 helpers ────────────────────────────────────────────────────────────────

def download_from_b2(key: str) -> bytes:
    logger.info("Downloading %s from B2", key)
    response = _b2().get_object(Bucket=B2_BUCKET, Key=key)
    return response["Body"].read()

# ── Text extraction ───────────────────────────────────────────────────────────

def _score_text(text: str) -> float:
    if not text:
        return 0.0
    words = text.split()
    if len(words) < 10:
        return 0.1
    clean = sum(1 for w in words if any(c.isalpha() for c in w))
    ratio = clean / len(words)
    if ratio > 0.7: return 1.0
    if ratio > 0.4: return 0.6
    return 0.3

def _strip_thinking(text: str) -> str:
    return re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()

def _extract_pdf_native(file_bytes: bytes) -> str:
    try:
        reader = PdfReader(io.BytesIO(file_bytes))
        pages  = [(p.extract_text() or "").strip() for p in reader.pages]
        return "\n\n".join(p for p in pages if p).strip()
    except Exception as e:
        logger.warning("pypdf failed: %s", e)
        return ""

def _gemini_vision(file_bytes: bytes, mime_type: str) -> str:
    response = generate_with_retry(
        GEMINI_VISION_MODEL,
        contents=[
            types.Part.from_bytes(data=file_bytes, mime_type=mime_type),
            (
                "This is an academic past-examination paper. Extract all readable text. "
                "Preserve page order, question numbering, options, mathematical notation, "
                "tables, and section structure. Do not summarize or add commentary. "
                "Return only the transcription. If a region cannot be read, write [unreadable section]."
            ),
        ],
        config=types.GenerateContentConfig(
            temperature=0.0,
            max_output_tokens=30000,
            # Gemini 3.x models "think" by default, and thinking tokens are taken
            # out of the SAME max_output_tokens budget as the actual answer. For a
            # plain transcription task we don't want any of the budget spent on
            # hidden reasoning, so turn thinking down to the minimum.
            thinking_config=types.ThinkingConfig(thinking_level="MINIMAL"),
        ),
    )
    finish_reason = getattr(response.candidates[0], "finish_reason", None) if response.candidates else None
    usage = getattr(response, "usage_metadata", None)
    logger.info(
        "Vision call finished: finish_reason=%s thoughts_tokens=%s output_tokens=%s",
        finish_reason,
        getattr(usage, "thoughts_token_count", None),
        getattr(usage, "candidates_token_count", None),
    )
    return _strip_thinking((response.text or "").strip())

def extract_text(file_bytes: bytes, mime_type: str) -> tuple[str, float]:
    if mime_type == "application/pdf":
        native = _extract_pdf_native(file_bytes)
        score  = _score_text(native)
        if native and score >= 0.4:
            logger.info("Using native PDF extraction, quality=%.2f", score)
            return native, score
        logger.info("Native quality low (%.2f), falling back to Gemini vision", score)
        vision = _gemini_vision(file_bytes, mime_type)
        if vision:
            vscore = _score_text(vision)
            if len(vision) < 200:
                logger.warning(
                    "Vision extraction is thin (%d chars) — will rely on the "
                    "revision fallback if full question extraction fails",
                    len(vision),
                )
            return vision, vscore
        if native:
            return native, score
        raise RuntimeError("Gemini vision returned no text at all for this PDF")
    else:
        vision = _gemini_vision(file_bytes, mime_type)
        if not vision:
            raise RuntimeError("Gemini vision returned no text at all for this image")
        if len(vision) < 50:
            logger.warning(
                "Vision extraction is thin (%d chars) — will rely on the "
                "revision fallback if full question extraction fails",
                len(vision),
            )
        return vision, _score_text(vision)

# ── Question processing ───────────────────────────────────────────────────────

PROCESS_PROMPT = """
You are converting an academic past examination paper into structured practice questions.
Return ONLY valid JSON: an array of objects. Do not use markdown or commentary.

Rules:
- Skip the paper header, institution name, course title, instructions, time allowed, and section headings.
- For theory questions: question_type='theory'; options and correct_answer must be null; write a study-oriented model_answer.
- For MCQs: question_type='mcq'; preserve all available options; correct_answer must be one of a, b, c, d only when supported by the paper; otherwise null.
- Keep theory sub-parts together in one question_text.
- Number sequentially across the whole paper.
- Do not invent missing questions, options, answers, marks, or explanations. Use null when the source does not support a field.
- topic_tag must be a short phrase or null.
- difficulty must be easy, medium, hard, or null.
- marks must be a whole number or null.

Required object shape:
[
  {
    "question_number": 1,
    "question_text": "...",
    "question_type": "theory",
    "option_a": null,
    "option_b": null,
    "option_c": null,
    "option_d": null,
    "correct_answer": null,
    "model_answer": "...",
    "explanation": "...",
    "topic_tag": "...",
    "difficulty": "medium",
    "marks": null
  }
]

Course: __COURSE__
Institution: __INSTITUTION__

Extracted paper text:
---
__TEXT__
---
"""

REVISION_PROMPT = """
The uploaded past-question paper could not be reliably read in full — only a
small fragment came through (this might just be a title, a heading, a course
name, or a few scattered lines). Do NOT invent fake exam questions and present
them as if they came from the original paper.

Instead, using whatever context you do have (course name, institution, and
the fragment below), generate general REVISION material: broad study
questions covering topics a student would typically need to know for this
course. Write 5 to 8 theory-type revision questions with helpful
study-oriented model answers.

Return ONLY valid JSON: an array of objects in this exact shape, nothing else:
[
  {
    "question_number": 1,
    "question_text": "...",
    "question_type": "theory",
    "option_a": null,
    "option_b": null,
    "option_c": null,
    "option_d": null,
    "correct_answer": null,
    "model_answer": "...",
    "explanation": "General revision question — the original paper could not be fully read.",
    "topic_tag": "General Revision",
    "difficulty": "medium",
    "marks": null
  }
]

Course: __COURSE__
Institution: __INSTITUTION__
Whatever fragment could be read from the paper (may be very short):
---
__TEXT__
---
"""

def generate_revision_questions(text: str, course_name: str, institution: str) -> list[dict]:
    prompt = (
        REVISION_PROMPT
        .replace("__COURSE__", course_name or "not specified")
        .replace("__INSTITUTION__", institution or "not specified")
        .replace("__TEXT__", (text or "").strip() or "(nothing readable — go purely by the course name)")
    )
    response = generate_with_retry(
        GEMINI_TEXT_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.3,
            max_output_tokens=16000,
            thinking_config=types.ThinkingConfig(thinking_level="MINIMAL"),
        ),
    )
    raw = re.sub(r"^```(?:json)?\s*", "", (response.text or "")).strip()
    raw = re.sub(r"\s*```$", "", raw).strip()
    raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()

    data = json.loads(raw)
    if isinstance(data, dict):
        lists = [v for v in data.values() if isinstance(v, list)]
        data  = lists[0] if lists else []
    if not isinstance(data, list) or not data:
        raise RuntimeError("Revision fallback also returned no usable content")

    result = []
    for i, item in enumerate(data):
        try:
            item.setdefault("topic_tag", "General Revision")
            item.setdefault(
                "explanation",
                "General revision question — the original paper could not be fully read.",
            )
            result.append(_validate_question(item, i))
        except Exception as e:
            logger.warning("Skipping revision item %d: %s", i, e)
    if not result:
        raise RuntimeError("No valid revision questions parsed")
    return result

def _to_int_or_none(v):
    if v is None or v == "": return None
    try: return int(float(str(v).strip()))
    except: return None

def _validate_question(q: dict, i: int) -> dict:
    q["question_type"] = str(q.get("question_type", "theory")).lower()
    if q["question_type"] not in {"theory", "mcq"}:
        q["question_type"] = "theory"
    q["question_number"] = int(q.get("question_number", i + 1))
    q["question_text"]   = str(q.get("question_text", "")).strip()
    if not q["question_text"]:
        raise ValueError(f"Item {i} has empty question_text")
    for f in ("option_a","option_b","option_c","option_d","correct_answer",
              "model_answer","explanation","topic_tag","difficulty","marks"):
        q.setdefault(f, None)
    if q["question_type"] == "theory":
        for f in ("option_a","option_b","option_c","option_d","correct_answer"):
            q[f] = None
    elif q["correct_answer"] is not None:
        ans = str(q["correct_answer"]).strip().lower()
        q["correct_answer"] = ans if ans in {"a","b","c","d"} else None
    if q["difficulty"] not in {None,"easy","medium","hard"}:
        q["difficulty"] = None
    q["marks"] = _to_int_or_none(q["marks"])
    return q

def process_questions(text: str, course_name: str, institution: str) -> list[dict]:
    try:
        return _extract_exact_questions(text, course_name, institution)
    except Exception as e:
        logger.warning("Exact question extraction failed (%s) — trying revision fallback", e)
        has_basis = bool((text or "").strip()) or bool((course_name or "").strip())
        if not has_basis:
            # Nothing at all to work from — no text, no title, no course name.
            raise
        return generate_revision_questions(text, course_name, institution)

def _extract_exact_questions(text: str, course_name: str, institution: str) -> list[dict]:
    prompt = (
        PROCESS_PROMPT
        .replace("__COURSE__", course_name or "not specified")
        .replace("__INSTITUTION__", institution or "not specified")
        .replace("__TEXT__", text.strip())
    )
    response = generate_with_retry(
        GEMINI_TEXT_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.1,
            max_output_tokens=24000,
            # Same reasoning as the vision call: don't let thinking tokens eat
            # the output budget. The task here (reformat text into JSON) does
            # not need deep reasoning.
            thinking_config=types.ThinkingConfig(thinking_level="MINIMAL"),
        ),
    )
    raw = re.sub(r"^```(?:json)?\s*", "", (response.text or "")).strip()
    raw = re.sub(r"\s*```$", "", raw).strip()
    raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL).strip()

    data = json.loads(raw)
    if isinstance(data, dict):
        lists = [v for v in data.values() if isinstance(v, list)]
        data  = lists[0] if lists else []
    if not isinstance(data, list) or not data:
        raise RuntimeError("Gemini returned no questions")

    result = []
    for i, item in enumerate(data):
        try:
            result.append(_validate_question(item, i))
        except Exception as e:
            logger.warning("Skipping item %d: %s", i, e)
    if not result:
        raise RuntimeError("No valid questions parsed")
    return result

# ── Shared question columns ───────────────────────────────────────────────────

QUESTION_COLUMNS = (
    "question_number", "question_text", "question_type",
    "option_a", "option_b", "option_c", "option_d",
    "correct_answer", "model_answer", "explanation",
    "topic_tag", "difficulty", "marks",
)

# ── Supabase helpers ──────────────────────────────────────────────────────────

def mark_extracting(sb: Client):
    sb.table("past_questions").update({
        "processing_status": "extracting",
        "processing_started_at": datetime.now(timezone.utc).isoformat(),
    }).eq("id", RECORD_ID).execute()

def save_text(sb: Client, text: str, quality: float):
    sb.table("past_questions").update({
        "extracted_text": text,
        "extraction_quality": quality,
    }).eq("id", RECORD_ID).execute()

def mark_ready(sb: Client):
    sb.table("past_questions").update({
        "processing_status": "ready",
        "processing_error": None,
    }).eq("id", RECORD_ID).execute()

def mark_failed(sb: Client, error: str):
    sb.table("past_questions").update({
        "processing_status": "failed",
        "processing_error": error[:500],
    }).eq("id", RECORD_ID).execute()

def questions_exist(sb: Client) -> bool:
    res = (
        sb.table("questions")
        .select("id")
        .eq("past_question_id", RECORD_ID)
        .limit(1)
        .execute()
    )
    return bool(res and res.data)

def insert_questions(sb: Client, questions: list[dict]):
    rows = [
        {
            **{col: q.get(col) for col in QUESTION_COLUMNS},
            "past_question_id": RECORD_ID,
            "ai_processed":     True,
            "is_verified":      False,
            "edited_by_admin":  False,
        }
        for q in questions
    ]
    sb.table("questions").insert(rows).execute()

# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    sb = _supabase()
    mark_extracting(sb)
    logger.info("Processing record %s", RECORD_ID)

    try:
        file_bytes = download_from_b2(FILE_KEY)
        logger.info("Downloaded %d bytes", len(file_bytes))

        text, quality = extract_text(file_bytes, MIME_TYPE)
        save_text(sb, text, quality)
        logger.info("Extracted text, quality=%.2f, chars=%d", quality, len(text))

        if not questions_exist(sb):
            questions = process_questions(text, COURSE_NAME, INSTITUTION)
            insert_questions(sb, questions)
            logger.info("Inserted %d questions", len(questions))
        else:
            logger.info("Questions already exist, skipping")

        mark_ready(sb)
        logger.info("Done — record %s is ready", RECORD_ID)

    except Exception as e:
        logger.exception("Worker failed")
        mark_failed(sb, str(e))
        sys.exit(1)

if __name__ == "__main__":
    main()