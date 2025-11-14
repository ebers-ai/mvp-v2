// app/api/pipeline/route.ts
import { NextRequest, NextResponse } from "next/server";

const BACKEND_URL = process.env.BACKEND_URL || "http://127.0.0.1:8000";

export async function POST(req: NextRequest) {
  try {
    const { clinical_text_raw } = await req.json();

    if (!clinical_text_raw || typeof clinical_text_raw !== "string") {
      return NextResponse.json(
        { error: "clinical_text_raw é obrigatório" },
        { status: 400 },
      );
    }

    // 🔹 session_id simples por enquanto (se quiser podemos gerar algo por user depois)
    const session_id = "frontend-demo";

    // 🔹 Chama teu backend FastAPI em /chat
    const resp = await fetch(`${BACKEND_URL}/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        input: clinical_text_raw,
        session_id,
      }),
    });

    const data = await resp.json();

    if (!resp.ok) {
      return NextResponse.json(
        { error: data.detail || data.error || "Falha ao invocar /chat no backend" },
        { status: resp.status },
      );
    }

    // /chat responde algo assim:
    // {
    //   "reply_text": "...",
    //   "trace_id": "...",
    //   "hitl_stage": "review_pre_process",
    //   "hitl_ui_schema": {...},
    //   "ran_pipeline": false
    // }

    const backendState = {
      session_id,
      clinical_text_raw,
      reply_text: data.reply_text,
      trace_id: data.trace_id,
      hitl_stage: data.hitl_stage,
      hitl_ui_schema: data.hitl_ui_schema || null,
      ran_pipeline: data.ran_pipeline ?? false,
    };

    return NextResponse.json({ backendState }, { status: 200 });
  } catch (e: any) {
    console.error("Erro em /api/pipeline:", e);
    return NextResponse.json(
      { error: e?.message || "Erro interno em /api/pipeline" },
      { status: 500 },
    );
  }
}
