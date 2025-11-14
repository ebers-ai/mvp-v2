// src/components/state-visualizer.tsx
"use client";

import { useGlobalState } from "@/lib/stages";

type StepType = "auto" | "review";

type ClinicalStep = {
  id: string;
  label: string;
  type: StepType;
};

const STEPS: ClinicalStep[] = [
  { id: "input_text",          label: "Input Text (Texto clínico bruto)", type: "auto" },
  { id: "pre_process",         label: "PreProcess · Anonimização",        type: "auto" },
  { id: "review_pre_process",  label: "Review · Anonimização",            type: "review" },
  { id: "ingest_segment",      label: "Ingest & Segment",                 type: "auto" },
  { id: "review_segment",      label: "Review · Segmentação",             type: "review" },
  { id: "normalize",           label: "Normalize · Texto clínico",        type: "auto" },
  { id: "review_normalization",label: "Review · Normalização",            type: "review" },
  { id: "concept",             label: "Concept · Clinical Terms",         type: "auto" },
  { id: "review_concept",      label: "Review · Conceitos",               type: "review" },
  { id: "snomed",              label: "SNOMED Processing",                type: "auto" },
  { id: "review_snomed",       label: "Review · SNOMED",                  type: "review" },
  { id: "done",                label: "Done · Pipeline concluída",        type: "auto" },
];

export function StateVisualizer() {
  const { stage, clinicalTextRaw, backendState, loading, error } = useGlobalState();

  const currentIndex = STEPS.findIndex((s) => s.id === stage);

  return (
    <div className="w-full h-full flex flex-col gap-4 text-xs md:text-sm">
      {/* Linha de resumo */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        <div className="rounded-lg border border-slate-800 bg-slate-900/70 p-3">
          <div className="text-[11px] uppercase tracking-wide text-slate-400 mb-1">
            Stage da UI
          </div>
          <div className="font-mono text-sm text-emerald-400 break-all">
            {stage}
          </div>
        </div>

        <div className="rounded-lg border border-slate-800 bg-slate-900/70 p-3">
          <div className="text-[11px] uppercase tracking-wide text-slate-400 mb-1">
            Clinical text raw
          </div>
          <div className="text-[11px] text-slate-300 line-clamp-3 whitespace-pre-wrap">
            {clinicalTextRaw
              ? clinicalTextRaw
              : "Nenhum texto clínico inserido ainda."}
          </div>
        </div>

        <div className="rounded-lg border border-slate-800 bg-slate-900/70 p-3">
          <div className="text-[11px] uppercase tracking-wide text-slate-400 mb-1">
            Status pipeline
          </div>
          <div className="text-[11px] text-slate-300">
            {loading && <span className="text-amber-400">Processando pipeline…</span>}
            {!loading && !error && <span className="text-emerald-400">OK</span>}
            {error && <span className="text-red-400">{error}</span>}
          </div>
          <div className="text-[11px] text-slate-500 mt-1">
            hitl_stage:{" "}
            <span className="font-mono text-slate-300">
              {backendState?.hitl_stage ?? "nenhum"}
            </span>
          </div>
          <div className="text-[11px] text-slate-500">
            chunks:{" "}
            <span className="font-mono text-slate-300">
              {Array.isArray(backendState?.chunks)
                ? backendState.chunks.length
                : 0}
            </span>
          </div>
        </div>
      </div>

      {/* Timeline dos estágios */}
      <div className="flex-1 min-h-[280px] rounded-lg border border-slate-800 bg-slate-950/90 p-4 overflow-auto">
        <h3 className="text-xs font-semibold text-slate-200 mb-3">
          Fluxo da pipeline clínica
        </h3>

        <ol className="relative border-l border-slate-700 pl-4 space-y-4">
          {STEPS.map((step, index) => {
            const isActive = step.id === stage;
            const isCompleted = currentIndex !== -1 && index < currentIndex;

            const bulletColor =
              step.type === "review" ? "bg-amber-400" : "bg-emerald-400";

            return (
              <li key={step.id} className="ml-1">
                <span
                  className={`
                    absolute -left-[9px] mt-1 h-3 w-3 rounded-full ${bulletColor}
                    ${isActive ? "ring-4 ring-emerald-500/40" : ""}
                  `}
                />
                <div
                  className={`
                    rounded-md px-3 py-2 bg-slate-900/80 border text-[11px] md:text-xs
                    ${isActive
                      ? "border-emerald-500 text-slate-50"
                      : isCompleted
                      ? "border-slate-600 text-slate-200 opacity-80"
                      : "border-slate-800 text-slate-400 opacity-70"}
                  `}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium">{step.label}</span>
                    <span className="text-[10px] uppercase tracking-wide text-slate-500">
                      {step.type === "review" ? "HITL" : "AUTO"}
                    </span>
                  </div>
                </div>
              </li>
            );
          })}
        </ol>
      </div>

      {/* JSON cru opcional pra debug */}
      <div className="rounded-lg border border-slate-800 bg-slate-950/90 p-3 max-h-[260px] overflow-auto">
        <div className="flex items-center justify-between mb-2">
          <h3 className="text-xs font-semibold text-slate-200">
            ClinicalState (backendState)
          </h3>
          <span className="text-[10px] text-slate-500">
            {backendState ? "snapshot" : "ainda vazio"}
          </span>
        </div>
        {backendState ? (
          <pre className="text-[10px] md:text-[11px] leading-relaxed text-slate-200 whitespace-pre-wrap">
            {JSON.stringify(backendState, null, 2)}
          </pre>
        ) : (
          <div className="text-[11px] text-slate-400">
            Rode a pipeline na aba &quot;Pipeline Clínica&quot; para ver o estado
            completo aqui.
          </div>
        )}
      </div>
    </div>
  );
}
