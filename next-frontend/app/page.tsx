"use client";

import dynamic from "next/dynamic";
import { useCallback, useEffect, useMemo, useState } from "react";
import { AlignLeft as LuAlignLeft, MessageSquare, RefreshCw, Send, Workflow } from "lucide-react";

import { FatalErrorBanner } from "../components/workflow/FatalErrorBanner";
import { RecentRunsList } from "../components/workflow/RecentRunsList";
import { RunHeader } from "../components/workflow/RunHeader";
import { RunMetrics } from "../components/workflow/RunMetrics";
import { StageTimeline } from "../components/workflow/StageTimeline";
import { WorkflowComposer } from "../components/workflow/WorkflowComposer";
import { useGlobalErrorLogging } from "../hooks/useGlobalErrorLogging";
import { useWorkflowPolling } from "../hooks/useWorkflowPolling";
import { deleteWorkflowRun, fetchArtifact, fetchWorkflowRun, listWorkflowRuns, saveArtifactCorrection, startWorkflowRun } from "../lib/api";
import type { ArtifactContent, WorkflowRun } from "../lib/types";
import { artifactRefsForRun, isLiveRun, prettyJson, type JsonObject } from "../lib/workflow";

const sampleText = "Paciente refere dor abdominal em epigástrio. Nega febre e vômitos. Prescrito sintomáticos.";

const WorkflowDashboard = dynamic(
  () => import("../components/workflow/WorkflowDashboard").then((module) => module.WorkflowDashboard),
  {
    ssr: false,
    loading: () => (
      <div className="dashboard-grid">
        <section className="dashboard-hero">
          <div>
            <div className="mono-label">Dashboard da run</div>
            <h3>Carregando métricas</h3>
            <p>Preparando os gráficos no navegador.</p>
          </div>
        </section>
      </div>
    )
  }
);

export default function Home() {
  const [text, setText] = useState(sampleText);
  const [sessionId, setSessionId] = useState("next-workflow");
  const [runs, setRuns] = useState<WorkflowRun[]>([]);
  const [activeRun, setActiveRun] = useState<WorkflowRun | null>(null);
  const [selectedSchema, setSelectedSchema] = useState<string | null>(null);
  const [artifactContent, setArtifactContent] = useState<ArtifactContent | null>(null);
  const [relatedPayloads, setRelatedPayloads] = useState<Record<string, JsonObject>>({});
  const [artifactDraft, setArtifactDraft] = useState("");
  const [viewMode, setViewMode] = useState<"pipeline" | "dashboard">("pipeline");
  const [isSidebarOpen, setIsSidebarOpen] = useState(true);
  const [isThreadChatOpen, setIsThreadChatOpen] = useState(true);
  const [isArtifactLoading, setIsArtifactLoading] = useState(false);
  const [isSavingArtifact, setIsSavingArtifact] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [deletingRunId, setDeletingRunId] = useState<string | null>(null);
  const [fatalError, setFatalError] = useState<string | null>(null);
  const [artifactError, setArtifactError] = useState<string | null>(null);

  const artifactRefs = useMemo(() => artifactRefsForRun(activeRun), [activeRun]);
  const selectedArtifactSha = selectedSchema ? activeRun?.artifacts[selectedSchema]?.sha256 : "";
  const liveRun = isLiveRun(activeRun);

  const updateRun = useCallback((run: WorkflowRun) => {
    setActiveRun(run);
    setRuns((current) => {
      const exists = current.some((item) => item.run_id === run.run_id);
      if (!exists) return [run, ...current];
      return current.map((item) => (item.run_id === run.run_id ? run : item));
    });
  }, []);

  const { pollingWarning } = useWorkflowPolling({ run: activeRun, onRun: updateRun });
  useGlobalErrorLogging(activeRun);

  const clearThreadSelection = useCallback(() => {
    setActiveRun(null);
    setSelectedSchema(null);
    setArtifactContent(null);
    setRelatedPayloads({});
    setArtifactDraft("");
    setArtifactError(null);
  }, []);

  const refreshRuns = useCallback(async () => {
    const items = await listWorkflowRuns();
    setRuns(items);
  }, []);

  const refreshActiveRun = useCallback(async () => {
    if (!activeRun?.run_id) {
      await refreshRuns();
      return;
    }
    const run = await fetchWorkflowRun(activeRun.run_id, {
      context: { run_id: activeRun.run_id, correlation_id: activeRun.correlation_id }
    });
    updateRun(run);
  }, [activeRun?.correlation_id, activeRun?.run_id, refreshRuns, updateRun]);

  const applyArtifactPayload = (payload: JsonObject) => {
    setArtifactContent((current) => (current ? { ...current, payload } : current));
    setArtifactDraft(prettyJson(payload));
  };

  const loadSelectedArtifact = useCallback(async (run: WorkflowRun, schemaName: string, signal?: AbortSignal) => {
    setIsArtifactLoading(true);
    setArtifactError(null);
    try {
      const content = await fetchArtifact(run.run_id, schemaName, {
        signal,
        context: { run_id: run.run_id, correlation_id: run.correlation_id }
      });
      const related: Record<string, JsonObject> = {};
      if (schemaName === "DocumentPreparationResult" && run.artifacts.IngestionResult) {
        try {
          const source = await fetchArtifact(run.run_id, "IngestionResult", {
            signal,
            context: { run_id: run.run_id, correlation_id: run.correlation_id }
          });
          related.IngestionResult = source.payload;
        } catch {
          related.IngestionResult = {};
        }
      }
      setArtifactContent(content);
      setRelatedPayloads(related);
      setArtifactDraft(prettyJson(content.payload));
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      setArtifactContent(null);
      setRelatedPayloads({});
      setArtifactDraft("");
      setArtifactError(err instanceof Error ? err.message : "Falha ao carregar artefato");
    } finally {
      setIsArtifactLoading(false);
    }
  }, []);

  useEffect(() => {
    refreshRuns().catch((err) => {
      setFatalError(err instanceof Error ? err.message : "Falha ao carregar runs");
    });
  }, [refreshRuns]);

  useEffect(() => {
    const schemaExistsInRun =
      artifactRefs.some((artifact) => artifact.schema_name === selectedSchema) ||
      Boolean(activeRun?.stages.some((stage) => stage.output_artifacts.some((artifact) => artifact.schema_name === selectedSchema)));

    if (selectedSchema && !schemaExistsInRun) {
      setSelectedSchema(null);
      setArtifactContent(null);
      setRelatedPayloads({});
      setArtifactDraft("");
    }
  }, [activeRun?.stages, artifactRefs, selectedSchema]);

  useEffect(() => {
    if (!activeRun || !selectedSchema) return;
    const controller = new AbortController();
    void loadSelectedArtifact(activeRun, selectedSchema, controller.signal);
    return () => controller.abort();
  }, [activeRun, loadSelectedArtifact, selectedArtifactSha, selectedSchema]);

  const submit = async () => {
    const trimmed = text.trim();
    if (!trimmed) return;
    setIsSubmitting(true);
    setFatalError(null);
    try {
      const run = await startWorkflowRun(trimmed, sessionId.trim() || "next-workflow");
      setSelectedSchema(null);
      setRelatedPayloads({});
      updateRun(run);
      await refreshRuns();
    } catch (err) {
      setFatalError(err instanceof Error ? err.message : "Falha ao iniciar execução");
    } finally {
      setIsSubmitting(false);
    }
  };

  const selectRun = async (runId: string) => {
    setFatalError(null);
    setSelectedSchema(null);
    setRelatedPayloads({});
    try {
      const run = await fetchWorkflowRun(runId, { context: { run_id: runId } });
      updateRun(run);
    } catch (err) {
      setFatalError(err instanceof Error ? err.message : "Falha ao carregar execução");
    }
  };

  const deleteRun = async (runId: string) => {
    if (deletingRunId) return;
    const shouldDelete = window.confirm("Excluir esta thread? A run sai da lista, mas os arquivos de artefato permanecem no disco.");
    if (!shouldDelete) return;

    setDeletingRunId(runId);
    setFatalError(null);
    try {
      await deleteWorkflowRun(runId, { context: { run_id: runId } });
      setRuns((current) => current.filter((run) => run.run_id !== runId));
      if (activeRun?.run_id === runId) {
        clearThreadSelection();
        setIsThreadChatOpen(true);
      }
    } catch (err) {
      setFatalError(err instanceof Error ? err.message : "Falha ao excluir thread");
    } finally {
      setDeletingRunId(null);
    }
  };

  const formatDraft = () => {
    try {
      const parsed = JSON.parse(artifactDraft) as JsonObject;
      applyArtifactPayload(parsed);
      setArtifactError(null);
    } catch (err) {
      setArtifactError(err instanceof Error ? err.message : "JSON inválido");
    }
  };

  const saveCorrection = async (resume: boolean) => {
    if (!activeRun?.run_id || !selectedSchema) return;
    setIsSavingArtifact(true);
    setArtifactError(null);
    setFatalError(null);
    try {
      const parsed = JSON.parse(artifactDraft) as JsonObject;
      const run = await saveArtifactCorrection(activeRun.run_id, selectedSchema, parsed, resume, {
        context: { run_id: activeRun.run_id, correlation_id: activeRun.correlation_id }
      });
      updateRun(run);
      await loadSelectedArtifact(run, selectedSchema);
    } catch (err) {
      const message = err instanceof Error ? err.message : "Falha ao salvar correção";
      setArtifactError(message);
      setFatalError(message);
    } finally {
      setIsSavingArtifact(false);
    }
  };

  return (
    <main className={`shell operational-shell ${isSidebarOpen ? "" : "sidebar-collapsed"}`}>
      <aside className={`sidebar ${isSidebarOpen ? "" : "collapsed"}`}>
        <div className="brand">
          <div className="brand-mark" title="Ebers Workflow">
            <Workflow size={18} />
          </div>
          <div>
            <h1 className="brand-title">Ebers Workflow</h1>
            <div className="brand-subtitle">Human review console</div>
          </div>
        </div>

        <div className="sidebar-thread-actions">
          <button
            className="button primary sidebar-new-thread"
            onClick={() => {
              clearThreadSelection();
              setIsThreadChatOpen(true);
            }}
            type="button"
          >
            <MessageSquare size={14} />
            Nova thread
          </button>
        </div>

        <WorkflowComposer
          isSubmitting={isSubmitting}
          onRefresh={() => refreshRuns().catch((err) => setFatalError(err instanceof Error ? err.message : "Falha ao atualizar runs"))}
          onSessionIdChange={setSessionId}
          onSubmit={submit}
          onTextChange={setText}
          sessionId={sessionId}
          submitError={isSubmitting ? "Criando execução em background..." : null}
          text={text}
        />

        <RecentRunsList
          activeRunId={activeRun?.run_id}
          deletingRunId={deletingRunId}
          onDeleteRun={deleteRun}
          onSelectRun={selectRun}
          runs={runs}
        />
      </aside>

      <section className="main">
        <div className="top-app-bar">
          <button
            aria-label={isSidebarOpen ? "Fechar sidebar" : "Abrir sidebar"}
            className="icon-button sidebar-toggle"
            onClick={() => setIsSidebarOpen((current) => !current)}
            title={isSidebarOpen ? "Fechar sidebar" : "Abrir sidebar"}
            type="button"
          >
            <LuAlignLeft size={16} />
          </button>
        </div>

        <RunHeader
          isLive={liveRun}
          onRefresh={() => refreshActiveRun().catch((err) => setFatalError(err instanceof Error ? err.message : "Falha ao atualizar run"))}
          pollingWarning={pollingWarning}
          run={activeRun}
        />

        <FatalErrorBanner
          error={fatalError}
          onRetry={activeRun ? () => refreshActiveRun().catch((err) => setFatalError(err instanceof Error ? err.message : "Falha ao tentar novamente")) : undefined}
          run={activeRun}
        />

        <div className="mode-tabs" role="tablist" aria-label="Modo de visualização">
          <button className={viewMode === "pipeline" ? "active" : ""} onClick={() => setViewMode("pipeline")} role="tab" aria-selected={viewMode === "pipeline"}>
            Pipeline
          </button>
          <button className={viewMode === "dashboard" ? "active" : ""} onClick={() => setViewMode("dashboard")} role="tab" aria-selected={viewMode === "dashboard"}>
            Dashboard
          </button>
        </div>

        {viewMode === "pipeline" ? (
          <>
            <RunMetrics run={activeRun} />

            <div className="pipeline-workspace">
              <StageTimeline
                content={artifactContent}
                draft={artifactDraft}
                error={artifactError}
                isLoading={isArtifactLoading}
                isSaving={isSavingArtifact}
                onDraftChange={setArtifactDraft}
                onFormatDraft={formatDraft}
                onPayloadChange={applyArtifactPayload}
                onSave={saveCorrection}
                onSelectSchema={setSelectedSchema}
                relatedPayloads={relatedPayloads}
                run={activeRun}
                selectedSchema={selectedSchema}
              />
            </div>
          </>
        ) : (
          <WorkflowDashboard artifacts={artifactRefs} run={activeRun} />
        )}

        {!activeRun ? (
          <section className={`thread-chat-dock ${isThreadChatOpen ? "open" : "collapsed"}`}>
            <button className="thread-chat-tab" onClick={() => setIsThreadChatOpen((current) => !current)} type="button">
              <MessageSquare size={15} />
              <span>Nova thread</span>
            </button>
            {isThreadChatOpen ? (
              <div className="thread-chat-body">
                <textarea
                  aria-label="Texto clínico para nova thread"
                  onChange={(event) => setText(event.target.value)}
                  onKeyDown={(event) => {
                    if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
                      event.preventDefault();
                      void submit();
                    }
                  }}
                  placeholder="Cole ou digite o texto clínico para iniciar uma nova thread..."
                  value={text}
                />
                <button className="button primary" disabled={isSubmitting || !text.trim()} onClick={submit} type="button">
                  {isSubmitting ? <RefreshCw className="spin-icon" size={14} /> : <Send size={14} />}
                  {isSubmitting ? "Criando" : "Enviar"}
                </button>
              </div>
            ) : null}
          </section>
        ) : null}
      </section>
    </main>
  );
}
