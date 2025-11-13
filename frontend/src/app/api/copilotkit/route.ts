import { CopilotRuntime, ExperimentalEmptyAdapter, copilotRuntimeNextJSAppRouterEndpoint } from "@copilotkit/runtime";
import { NextRequest, NextResponse } from "next/server";
import { getAuth } from "@clerk/nextjs/server";

// Use a full base URL including the agent path (e.g., http://127.0.0.1:8000/genesis)
// Normalize to remove trailing slash, as the runtime appends paths (e.g., /info)
const RAW_BASE = process.env.AGENT_BASE_URL || "http://127.0.0.1:8000/genesis";
const AGENT_BASE_URL = RAW_BASE.replace(/\/$/, "");

export const POST = async (req: NextRequest) => {
  const { userId } = getAuth(req);
  if (!userId) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  // Cria runtime apontando para o backend CopilotKit SDK
  const runtime = new CopilotRuntime({
    remoteEndpoints: [
      {
        url: AGENT_BASE_URL,
        onBeforeRequest: () => ({
          headers: {
            "X-User-ID": userId,
          },
        }),
      },
    ],
  });

  const { handleRequest } = copilotRuntimeNextJSAppRouterEndpoint({
    runtime,
    serviceAdapter: new ExperimentalEmptyAdapter(),
    endpoint: "/api/copilotkit",
  });

  return handleRequest(req);
};
