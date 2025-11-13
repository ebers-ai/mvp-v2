import { NextRequest, NextResponse } from "next/server";
import { langgraphAssistantId, langgraphBaseUrl } from "@/lib/config";
import { getAuth } from "@clerk/nextjs/server";

function backend(path: string) {
  return `${langgraphBaseUrl}${path}`;
}

interface PostPayload {
  content: string;
  model: string;
  useTavily: boolean;
}

// Envia mensagem ao agente e aguarda o resultado (ownership garantida via Clerk)
export async function POST(
  req: NextRequest,
  { params }: { params: Promise<{ threadId: string | string[] | undefined }> }
) {
  const awaited = await params;
  const rawThreadId = awaited?.threadId;
  const threadId = Array.isArray(rawThreadId) ? rawThreadId[0] : rawThreadId;
  if (!threadId) {
    return NextResponse.json({ error: "Missing threadId" }, { status: 400 });
  }

  const body = (await req.json()) as Partial<PostPayload>;
  const { userId } = getAuth(req);

  if (!userId) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
  }

  if (!body?.content || !body.model) {
    return NextResponse.json({ error: "Missing content or model" }, { status: 400 });
  }

  const userContent = body.content;

  const payload = {
    assistant_id: langgraphAssistantId,
    input: {
      messages: [
        {
          role: "system",
          content: JSON.stringify({
            type: "settings",
            model: body.model,
            use_tavily: body.useTavily ?? false,
          }),
        },
        {
          role: "user",
          content: userContent,
        },
      ],

      // 🔹 Conexão com ClinicalState
      clinical_text_raw: userContent,
      clinical_text_original: userContent,
      session_id: userId,
    },
    config: {
      configurable: {
        model_name: body.model,
        use_tavily: body.useTavily ?? false,
      },
    },
  };

  const res = await fetch(backend(`/threads/${threadId}/runs/wait`), {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-User-ID": userId,
    },
    body: JSON.stringify(payload),
  });

  if (!res.ok) {
    const error = await res.text();
    return NextResponse.json({ error: error || "Failed to send message" }, { status: res.status });
  }

  const data = await res.json();
  return NextResponse.json({ result: data });
}