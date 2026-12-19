import InactivitySessionManager from "@/components/session/InactivitySessionManager";

export default function OnboardingLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <InactivitySessionManager>
      <div className="min-h-screen bg-[#F8FAFC]">
        {children}
      </div>
    </InactivitySessionManager>
  );
}
