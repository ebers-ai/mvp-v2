import { useEffect, useState } from "react";
import { ClinicalData } from "@/types/clinical";
import PipelineView from "./PipelineView";
import TreeView from "./TreeView";
import { FolderTree, Send, Workflow } from "lucide-react";
import { useIsMobile } from "@/hooks/use-mobile";
import {
  fetchPipelineStatus,
  PipelineRuntimeStatus,
  processPipelineInput,
  waitLatestPipelineState,
} from "@/lib/api";
import {
  createThreadHistoryEntry,
  getThreadHistoryEntry,
  upsertThreadHistoryEntry,
} from "@/lib/threadHistory";

type ViewMode = "pipeline" | "tree";

type ClinicalAppProps = {
  initialThreadId?: string | null;
};

const ClinicalApp = ({ initialThreadId = null }: ClinicalAppProps) => {
  const [inputText, setInputText] = useState("");
  const [viewMode, setViewMode] = useState<ViewMode>("pipeline");
  const [data, setData] = useState<ClinicalData | null>(null);
  const [processed, setProcessed] = useState(false);
  const [submittedTexts, setSubmittedTexts] = useState<string[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [pipelineStatus, setPipelineStatus] = useState<PipelineRuntimeStatus | null>(null);
  const isMobile = useIsMobile();

  useEffect(() => {
    if (!initialThreadId) return;

    const entry = getThreadHistoryEntry(initialThreadId);
    if (!entry) {
      setData(null);
      setProcessed(false);
      setSubmittedTexts([]);
      setPipelineStatus(null);
      setErrorMessage("Thread não encontrada no histórico local.");
      return;
    }

    setData(entry.data);
    setProcessed(true);
    setSubmittedTexts([entry.inputPreview]);
    setErrorMessage(null);
    setPipelineStatus({
      session_id: entry.id,
      status: "completed",
      stage: "history",
      action: "Resultado carregado do histórico",
      progress: 100,
      error: null,
      updated_at: entry.createdAt,
    });
  }, [initialThreadId]);

  const handleProcess = async () => {
    const trimmedInput = inputText.trim();
    if (!trimmedInput) return;

    const executionId = `web:${crypto.randomUUID()}`;
    const startedAt = Date.now();

    setIsLoading(true);
    setErrorMessage(null);
    setPipelineStatus({
      session_id: executionId,
      status: "running",
      stage: "preprocess",
      action: "Iniciando pipeline",
      progress: 0,
      error: null,
      updated_at: new Date().toISOString(),
    });
    setSubmittedTexts((prev) => [...prev, trimmedInput]);

    let stopPolling = false;
    const statusPolling = (async () => {
      while (!stopPolling) {
        try {
          const status = await fetchPipelineStatus(executionId);
          setPipelineStatus(status);
          if (status.status === "completed" || status.status === "error") {
            break;
          }
        } catch {
          // mantém polling até o processamento terminar
        }
        await new Promise((resolve) => setTimeout(resolve, 350));
      }
    })();

    try {
      await processPipelineInput(trimmedInput, executionId);
      const finalStatus = await fetchPipelineStatus(executionId);
      setPipelineStatus(finalStatus);
      const latestData = await waitLatestPipelineState(executionId);
      if (!latestData) {
        throw new Error("A pipeline foi executada, mas não retornou estado persistido para esta sessão.");
      }

      const durationMs = Date.now() - startedAt;
      const historyEntry = createThreadHistoryEntry({
        id: executionId,
        input: trimmedInput,
        durationMs,
        data: latestData,
      });

      upsertThreadHistoryEntry(historyEntry);
      setData(latestData);
      setProcessed(true);
      setInputText("");
    } catch (error) {
      const message = error instanceof Error ? error.message : "Erro desconhecido ao processar texto clínico.";
      setErrorMessage(message);
      setPipelineStatus((prev) => ({
        session_id: executionId,
        status: "error",
        stage: prev?.stage || "unknown",
        action: prev?.action || "Falha durante execução",
        progress: prev?.progress || 0,
        error: message,
        updated_at: new Date().toISOString(),
      }));
    } finally {
      stopPolling = true;
      await statusPolling;
      setIsLoading(false);
    }
  };

  const showProgress = !!pipelineStatus && (isLoading || pipelineStatus.status !== "idle");
  const progressValue = Math.min(100, Math.max(0, pipelineStatus?.progress || 0));

  if (isMobile) {
    return (
      <div className="flex h-full flex-col overflow-hidden bg-background">
        <div className="flex-1 overflow-y-auto p-4 pb-36">
          {showProgress ? (
            <div className="mb-3 rounded-md border border-border bg-card p-3">
              <div className="mb-2 h-2 w-full overflow-hidden rounded-full bg-secondary">
                <div
                  className={`h-full transition-all duration-300 ${
                    pipelineStatus?.status === "error"
                      ? "bg-status-error"
                      : pipelineStatus?.status === "completed"
                        ? "bg-status-success"
                        : "bg-foreground animate-pulse"
                  }`}
                  style={{ width: `${progressValue}%` }}
                />
              </div>
              <div className="flex items-center justify-between text-[10px] font-mono text-muted-foreground">
                <span>{pipelineStatus?.action || "Processando..."}</span>
                <span>{progressValue}%</span>
              </div>
            </div>
          ) : null}
          {errorMessage ? (
            <div className="mb-3 rounded-md border border-status-error/40 bg-status-error/10 p-3 text-xs font-mono text-status-error">
              {errorMessage}
            </div>
          ) : null}
          {data && processed ? (
            viewMode === "pipeline" ? (
              <PipelineView data={data} />
            ) : (
              <TreeView data={data} />
            )
          ) : (
            <div className="flex h-full flex-1 items-center justify-center" />
          )}
        </div>

        <div className="fixed inset-x-0 bottom-0 z-30 border-t border-border bg-background">
          <div className="border-b border-border px-4 py-3">
            <label className="text-[10px] font-mono uppercase tracking-wider text-muted-foreground">
              Input Clínico
            </label>
            <div className="mt-2 flex items-center gap-2">
              <input
                value={inputText}
                onChange={(e) => setInputText(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") handleProcess();
                }}
                placeholder="Cole o texto clínico..."
                className="h-9 w-full rounded-md border border-border bg-card px-3 font-mono text-sm text-foreground placeholder:text-muted-foreground/50 focus:outline-none focus:ring-1 focus:ring-ring"
              />
              <button
                onClick={handleProcess}
                disabled={!inputText.trim() || isLoading}
                className="flex h-9 w-9 shrink-0 items-center justify-center rounded-md bg-foreground text-background transition-colors hover:bg-foreground/90 disabled:cursor-not-allowed disabled:opacity-30"
                aria-label="Enviar texto clínico"
              >
                <Send className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>

          <div className="flex">
            <button
              onClick={() => setViewMode("pipeline")}
              className={`flex-1 py-3 text-xs font-mono transition-colors duration-150 ${
                viewMode === "pipeline"
                  ? "bg-accent text-foreground"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              <span className="inline-flex items-center gap-1.5">
                <Workflow className="h-3.5 w-3.5" />
                Pipeline
              </span>
            </button>
            <button
              onClick={() => setViewMode("tree")}
              className={`flex-1 border-l border-border py-3 text-xs font-mono transition-colors duration-150 ${
                viewMode === "tree"
                  ? "bg-accent text-foreground"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              <span className="inline-flex items-center gap-1.5">
                <FolderTree className="h-3.5 w-3.5" />
                Tree
              </span>
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="flex h-full overflow-hidden">
      <div className="flex w-[30%] min-w-[320px] flex-col border-r border-border bg-background">
        <div className="flex flex-1 flex-col gap-4 overflow-y-auto p-5">
          {showProgress ? (
            <div className="rounded-md border border-border bg-card p-3">
              <div className="mb-2 h-2 w-full overflow-hidden rounded-full bg-secondary">
                <div
                  className={`h-full transition-all duration-300 ${
                    pipelineStatus?.status === "error"
                      ? "bg-status-error"
                      : pipelineStatus?.status === "completed"
                        ? "bg-status-success"
                        : "bg-foreground animate-pulse"
                  }`}
                  style={{ width: `${progressValue}%` }}
                />
              </div>
              <div className="flex items-center justify-between text-xs font-mono text-muted-foreground">
                <span>{pipelineStatus?.action || "Processando..."}</span>
                <span>{progressValue}%</span>
              </div>
            </div>
          ) : null}
          {errorMessage ? (
            <div className="rounded-md border border-status-error/40 bg-status-error/10 p-3 text-xs font-mono text-status-error">
              {errorMessage}
            </div>
          ) : null}
          <div className="flex min-h-[260px] flex-1 flex-col rounded-lg border border-border bg-card">
            <label className="text-xs font-mono uppercase tracking-wider text-muted-foreground">
              Entrada Clínica
            </label>
            <div className="mt-2 min-h-0 flex-1 overflow-y-auto rounded-md border border-border bg-background p-3">
              {submittedTexts.length > 0 ? (
                <div className="space-y-2">
                  {submittedTexts.map((message, index) => (
                    <div key={`${message}-${index}`} className="flex justify-end">
                      <div className="max-w-[92%] whitespace-pre-wrap break-words rounded-md bg-accent px-3 py-2 text-xs font-mono text-foreground">
                        {message}
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-xs font-mono text-muted-foreground">Envie o texto clínico para processar.</p>
              )}
            </div>
            <div className="mt-2 flex items-center gap-2">
              <input
                value={inputText}
                onChange={(e) => setInputText(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") handleProcess();
                }}
                placeholder="Digite ou cole o texto clínico..."
                className="h-9 w-full rounded-md border border-border bg-background px-3 font-mono text-sm text-foreground placeholder:text-muted-foreground/50 focus:outline-none focus:ring-1 focus:ring-ring"
              />
              <button
                onClick={handleProcess}
                disabled={!inputText.trim() || isLoading}
                className="flex h-9 w-9 shrink-0 items-center justify-center rounded-md bg-foreground text-background transition-colors hover:bg-foreground/90 disabled:cursor-not-allowed disabled:opacity-30"
                aria-label="Enviar texto clínico"
              >
                <Send className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>

          <div className="flex overflow-hidden rounded-lg border border-border bg-card">
            <button
              onClick={() => setViewMode("pipeline")}
              className={`flex-1 py-2 text-xs font-mono transition-colors duration-150 ${
                viewMode === "pipeline"
                  ? "bg-accent text-foreground"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              <span className="inline-flex items-center gap-1.5">
                <Workflow className="h-3.5 w-3.5" />
                Pipeline
              </span>
            </button>
            <button
              onClick={() => setViewMode("tree")}
              className={`flex-1 border-l border-border py-2 text-xs font-mono transition-colors duration-150 ${
                viewMode === "tree"
                  ? "bg-accent text-foreground"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              <span className="inline-flex items-center gap-1.5">
                <FolderTree className="h-3.5 w-3.5" />
                Tree
              </span>
            </button>
          </div>
        </div>
      </div>

      <div className="flex flex-1 flex-col overflow-hidden bg-background">
        {data && processed ? (
          <div className="flex-1 overflow-y-auto p-5">
            {viewMode === "pipeline" ? <PipelineView data={data} /> : <TreeView data={data} />}
          </div>
        ) : (
          <div className="flex flex-1 items-center justify-center">
            <div className="space-y-2 text-center">
              <img
                src="/img/icon.jpg"
                alt="Ícone do Ebers"
                className="mx-auto h-20 w-20 rounded-md object-cover opacity-30"
              />
              <p className="font-mono text-sm text-muted-foreground">Cole o texto clínico</p>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};

export default ClinicalApp;
