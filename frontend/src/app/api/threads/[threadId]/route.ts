import { NextRequest, NextResponse } from "next/server";
import { langgraphBaseUrl } from "@/lib/config";
import { getAuth } from "@clerk/nextjs/server";

function backend(path: string) {
  return `${langgraphBaseUrl}${path}`;
}

// Handler simples (KISS): lê a thread no backend e garante ownership via Clerk
export async function GET(
  req: NextRequest,
  { params }: { params: Promise<{ threadId: string | string[] | undefined }> }
) {
  const { userId } = getAuth(req);
  if (!userId) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  const awaited = await params;
  const rawThreadId = awaited?.threadId;
  const threadId: string | undefined = Array.isArray(rawThreadId) ? rawThreadId[0] : rawThreadId;
  if (!threadId) {
    return NextResponse.json({ error: "Missing threadId" }, { status: 400 });
  }
  const res = await fetch(backend(`/threads/${threadId}`), {
    method: "GET",
    cache: "no-store",
    headers: {
      "X-User-ID": userId,
    },
  });

  if (!res.ok) {
    return NextResponse.json({ error: "Failed to fetch thread" }, { status: res.status });
  }

  const payload = await res.json();
  // Backend returns { thread: {...} }; unwrap if needed
  const thread = payload?.thread ?? payload;
  return NextResponse.json({ thread });
}
