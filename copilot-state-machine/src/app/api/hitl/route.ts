// app/api/hitl/route.ts
import { NextRequest, NextResponse } from "next/server";

const BACKEND_URL = process.env.BACKEND_URL || "http://127.0.0.1:8000";

export async function POST(req: NextRequest) {
  try {
    const { session_id, stage, action, args } = await req.json();

    if (!session_id) {
      return NextResponse.json(
        { error: "session_id é obrigatório em /api/hitl" },
        { status: 400 },
      );
    }

    // 🔹 Encaminha para o backend FastAPI /hitl
    const resp = await fetch(`${BACKEND_URL}/hitl`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        session_id,
        stage,
        action,
        args,
      }),
    });

    const data = await resp.json();

    if (!resp.ok) {
      return NextResponse.json(
        { error: data.detail || data.error || "Falha ao invocar /hitl no backend" },
        { status: resp.status },
      );
    }

    // O backend devolve diretamente um "backend_state"
    const backendState = data;

    return NextResponse.json({ backendState }, { status: 200 });
  } catch (e: any) {
    console.error("Erro em /api/hitl:", e);
    return NextResponse.json(
      { error: e?.message || "Erro interno em /api/hitl" },
      { status: 500 },
    );
  }
}
