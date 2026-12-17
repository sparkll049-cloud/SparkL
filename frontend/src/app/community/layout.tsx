import type { ReactNode } from "react";
import InactivitySessionManager from "@/components/session/InactivitySessionManager";

export default function CommunityLayout({ children }: { children: ReactNode }) {
  return <InactivitySessionManager>{children}</InactivitySessionManager>;
}
