"use client";

import { CopilotKit } from "@copilotkit/react-core";
import { useSearchParams } from "next/navigation";
import { ReactNode } from "react";

export function CopilotKitProvider({ children }: { children: ReactNode }) {
  const searchParams = useSearchParams();
  const threadId = searchParams.get("thread") || undefined;

  return (
    <CopilotKit 
      runtimeUrl="/api/copilotkit"
      agent="tophawks-agent"
      threadId={threadId}
    >
      {children}
    </CopilotKit>
  );
}
