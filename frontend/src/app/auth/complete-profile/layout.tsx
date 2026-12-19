import type { ReactNode } from "react";
import InactivitySessionManager from "@/components/session/InactivitySessionManager";

export default function CompleteProfileLayout({ children }: { children: ReactNode }) {
  return <InactivitySessionManager>{children}</InactivitySessionManager>;
}
