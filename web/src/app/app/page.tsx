import { Suspense } from "react";
import { WorkspaceApp } from "@/components/workspace/WorkspaceApp";

export default function AppWorkspacePage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-screen items-center justify-center bg-black font-mono-code text-[12px] text-white/50">
          Loading ForzaDrop Workspace...
        </div>
      }
    >
      <WorkspaceApp />
    </Suspense>
  );
}
