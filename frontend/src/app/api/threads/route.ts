import { NextRequest, NextResponse } from "next/server";
import { langgraphBaseUrl } from "@/lib/config";
import { getAuth } from "@clerk/nextjs/server";

function backend(path: string) {
  return `${langgraphBaseUrl}${path}`;
}

export async function GET(req: NextRequest) {
  const { userId } = getAuth(req);
  if (!userId) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const url = new URL(req.url);
  const limitParam = url.searchParams.get("limit");
  const limit = limitParam ? Number(limitParam) || 20 : 20;

  const backendUrl = backend(`/threads?summary=1&limit=${encodeURIComponent(String(limit))}`);
  const res = await fetch(backendUrl, {
    method: "GET",
    // Deixe o navegador/Next lidar com cache de forma leve
    headers: {
      "X-User-ID": userId,
    },
  });

  if (!res.ok) {
    return NextResponse.json({ error: "Failed to load threads" }, { status: res.status });
  }

  const data = await res.json();
  const threads = Array.isArray(data?.threads) ? data.threads : [];
  return NextResponse.json(
    { threads },
    {
      headers: {
        // Cache leve por usuário; evita refetch agressivo ao navegar
        "Cache-Control": "private, max-age=10, stale-while-revalidate=50",
      },
    }
  );
}

export async function POST(req: NextRequest) {
  const { userId } = getAuth(req);
  if (!userId) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  // Backend does not expose a thread creation endpoint.
  // Generate a new thread id here; the backend will materialize it on first message.
  const { randomUUID } = await import("node:crypto");
  const thread_id = randomUUID();
  return NextResponse.json({ thread: { thread_id, metadata: { step: 0 }, values: { messages: [] }, user_id: userId } });
}
