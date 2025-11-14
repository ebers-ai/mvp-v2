// app/page.tsx
"use client";

import { useState } from "react";
import { useGlobalState } from "@/lib/stages";
import { Tabs } from "@/components/tabs";
import { StateVisualizer } from "@/components/state-visualizer";
import { HitlPanel } from "@/components/clinical/hitl-panel";

function PipelineView() {
  const {
    stage,
    setStage,
    clinicalTextRaw,
    setClinicalTextRaw,
    backendState,
    setBackendState,
    loading,
    setLoading,
    error,
    setError,
  } = useGlobalState();

  const [localError, setLocalError] = useState<string | null>(null);

  const handleRunPipeline = async () => {
    setLocalError(null);

    if (!clinicalTextRaw.trim()) {
      setLocalError("Cole um texto clínico antes de rodar a pipeline.");
      return;
    }

    try {
      setLoading(true);
      setError(undefined);

      const resp = await fetch("/api/pipeline", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ clinical_text_raw: clinicalTextRaw }),
      });

      const data = await resp.json();
      if (!resp.ok) {
        throw new Error(data.error || "Falha ao iniciar pipeline clínica");
      }

      setBackendState(data.backendState);
      setStage(data.backendState.hitl_stage || "done");
    } catch (e: any) {
      setError(e?.message ?? "Erro inesperado");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="h-full flex flex-col gap-4">
      <header className="flex items-center justify-between">
        <div>
          <h1 className="text-lg font-semibold">Pipeline Clínica HITL</h1>
          <p className="text-xs text-slate-400">
            Receba um texto clínico, processe e revise cada etapa com curadoria
            médica.
          </p>
        </div>
        <div className="text-[11px] text-slate-400">
          Stage atual:{" "}
          <span className="font-mono text-slate-200">{stage}</span>
        </div>
      </header>

      <div className="flex-1 grid grid-cols-1 md:grid-cols-2 gap-4">
        <section className="flex flex-col gap-3">
          <h2 className="text-sm font-semibold text-slate-200">
            1. Texto clínico de entrada
          </h2>

          <textarea
            className="w-full flex-1 min-h-[220px] rounded-lg border border-slate-800 bg-slate-900/70 px-3 py-2 text-sm font-mono resize-vertical outline-none focus:ring-2 focus:ring-emerald-500"
            placeholder="Cole aqui o clinical_text_raw (HDA, exame físico, evolução, impressão, conduta...)"
            value={clinicalTextRaw}
            onChange={(e) => setClinicalTextRaw(e.target.value)}
          />

          <div className="flex items-center justify-between gap-2">
            <button
              onClick={handleRunPipeline}
              disabled={loading}
              className="inline-flex items-center justify-center px-4 py-2 rounded-md bg-emerald-500 text-slate-950 text-sm font-medium disabled:opacity-60"
            >
              {loading ? "Processando..." : "Rodar pipeline clínica"}
            </button>

            {(localError || error) && (
              <p className="text-xs text-red-400">{localError || error}</p>
            )}
          </div>
        </section>

        <section className="flex flex-col gap-3">
          <h2 className="text-sm font-semibold text-slate-200">
            2. Revisão humana (HITL)
          </h2>

          <div className="flex-1 rounded-lg border border-slate-800 bg-slate-900/60 p-3 overflow-y-auto">
            {backendState?.hitl_ui_schema ? (
              <HitlPanel schema={backendState.hitl_ui_schema} />
            ) : (
              <div className="h-full flex items-center justify-center text-center text-xs text-slate-400">
                Nenhuma etapa de revisão ativa ainda.
                <br />
                Cole um texto clínico e clique em &quot;Rodar pipeline
                clínica&quot; para chegar no primeiro nó de revisão.
              </div>
            )}
          </div>
        </section>
      </div>
    </div>
  );
}

export default function HomePage() {
  const [activeTab, setActiveTab] = useState<string>("pipeline");

  const tabs = [
    {
      id: "pipeline",
      label: "Pipeline Clínica",
      content: <PipelineView />,
    },
    {
      id: "visualizer",
      label: "State Visualizer",
      content: (
        <div className="h-full flex flex-col">
          <h2 className="text-sm font-semibold text-slate-200 mb-3">
            Estado da Máquina (ClinicalState / Stages)
          </h2>
          <div className="flex-1 rounded-lg border border-slate-800 bg-slate-900/60 p-3 overflow-auto">
            <StateVisualizer />
          </div>
        </div>
      ),
    },
  ];

  return (
    <div className="min-h-screen p-6">
      <Tabs tabs={tabs} activeTab={activeTab} onTabChange={setActiveTab} />
    </div>
  );
}
