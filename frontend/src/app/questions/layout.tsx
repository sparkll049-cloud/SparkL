import type { ReactNode } from "react";
import InactivitySessionManager from "@/components/session/InactivitySessionManager";

export default function QuestionsLayout({ children }: { children: ReactNode }) {
  return <InactivitySessionManager>{children}</InactivitySessionManager>;
}
