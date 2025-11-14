// src/components/clinical/hitl-panel.tsx
"use client";

import { useState } from "react";
import { useGlobalState } from "@/lib/stages";

type HitlPanelProps = {
  schema: any;
};

export function HitlPanel({ schema }: HitlPanelProps) {
  const {
    backendState,
    setBackendState,
    setStage,
    setLoading,
    setError,
  } = useGlobalState();

  // Só trata o tipo "form" por enquanto (review_pre_process)
  if (!schema || schema.type !== "form") {
    return (
      <div className="text-xs text-slate-400">
        Nenhuma UI de revisão disponível para este estágio.
      </div>
    );
  }

  const data = schema.data || {};

  const [anonOk, setAnonOk] = useState(false);
  const [anonFeedback, setAnonFeedback] = useState("");
  const [editedAnonText, setEditedAnonText] = useState<string>(
    data.anonymized_text || "",
  );

  async function handleSubmit() {
    setLoading(true);
    try {
      setError(undefined);

      const resp = await fetch("/api/hitl", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: backendState?.session_id || "demo-session",
          stage: backendState?.hitl_stage, // ex: "review_pre_process"
          action: "preprocess_revisar", // bate com make_manual_interrupt
          args: {
            anonymized_text: editedAnonText,
            anon_ok: anonOk,
            anon_feedback: anonFeedback,
          },
        }),
      });

      const data = await resp.json();
      if (!resp.ok) {
        throw new Error(data.error || "Falha ao enviar revisão");
      }

      setBackendState(data.backendState);
      // Próximo estágio (pode vir outro hitl_stage do backend)
      setStage(data.backendState.hitl_stage || "ingest_segment");
    } catch (e: any) {
      setError(e?.message ?? "Erro ao enviar revisão");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="flex flex-col gap-3 text-xs md:text-sm h-full">
      <div>
        <h3 className="text-sm font-semibold text-slate-100">
          {schema.title || "Revisão de Anonimização"}
        </h3>
        {schema.description && (
          <p className="text-[11px] text-slate-400 mt-1">
            {schema.description}
          </p>
        )}
      </div>

      {/* Original x Anonimizado */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        <div className="rounded-md border border-slate-800 bg-slate-950/80 p-2">
          <h4 className="text-[11px] font-semibold text-slate-300 mb-1">
            Texto original
          </h4>
          <pre className="text-[11px] text-slate-200 whitespace-pre-wrap max-h-48 overflow-auto">
            {data.original_text || "—"}
          </pre>
        </div>
        <div className="rounded-md border border-slate-800 bg-slate-950/80 p-2">
          <h4 className="text-[11px] font-semibold text-slate-300 mb-1">
            Texto anonimizado (editável)
          </h4>
          <textarea
            className="w-full min-h-[120px] rounded-md border border-slate-800 bg-slate-950/80 px-2 py-1 text-[11px] text-slate-100 resize-vertical"
            value={editedAnonText}
            onChange={(e) => setEditedAnonText(e.target.value)}
          />
        </div>
      </div>

      {/* Campos HITL */}
      <div className="mt-2 flex flex-col gap-2">
        <label className="inline-flex items-center gap-2 text-[11px] text-slate-200">
          <input
            type="checkbox"
            checked={anonOk}
            onChange={(e) => setAnonOk(e.target.checked)}
            className="h-3 w-3"
          />
          Anonimização correta?
        </label>

        <div className="flex flex-col gap-1">
          <span className="text-[11px] text-slate-200">
            Observações do médico
          </span>
          <textarea
            className="w-full min-h-[80px] rounded-md border border-slate-800 bg-slate-950/80 px-2 py-1 text-[11px] text-slate-100 resize-vertical"
            value={anonFeedback}
            onChange={(e) => setAnonFeedback(e.target.value)}
            placeholder="Comentários sobre a anonimização, ajustes necessários, etc."
          />
        </div>
      </div>

      <div className="mt-2 flex justify-end">
        <button
          onClick={handleSubmit}
          className="px-4 py-1.5 rounded-md bg-emerald-500 text-slate-950 text-xs font-medium"
        >
          Confirmar revisão
        </button>
      </div>
    </div>
  );
}
