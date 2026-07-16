import { useCallback, useEffect, useMemo, useState } from "react";
import { AlertTriangle, CheckCircle2, RefreshCw, Save } from "lucide-react";
import {
  fetchWorkflowArtifact,
  fetchWorkflowRuns,
  patchWorkflowArtifact,
  WorkflowRun,
} from "@/lib/api";
import type { JsonRecord } from "@/types/clinical";

const formatDateTime = (value: string): string => {
  const date = new Date(value);
  return Intl.DateTimeFormat("pt-BR", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
};

const preferredSchemaForRun = (run: WorkflowRun): string => {
  const reviewStage = run.stages.find((stage) => stage.status === "review_required");
  const outputSchema = reviewStage?.output_artifacts?.[0]?.schema_name;
  if (outputSchema) return outputSchema;
  return Object.keys(run.artifacts)[0] || "";
};

const ReviewQueue = () => {
  const [runs, setRuns] = useState<WorkflowRun[]>([]);
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);
  const [selectedSchema, setSelectedSchema] = useState("");
  const [draft, setDraft] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const selectedRun = useMemo(
    () => runs.find((run) => run.run_id === selectedRunId) || null,
    [runs, selectedRunId],
  );

  const loadRuns = useCallback(async (preferredRunId?: string | null) => {
    setLoading(true);
    setError(null);
    try {
      const items = await fetchWorkflowRuns("review_required");
      setRuns(items);
      const nextRun = items.find((run) => run.run_id === preferredRunId) || items[0] || null;
      setSelectedRunId(nextRun?.run_id || null);
      setSelectedSchema(nextRun ? preferredSchemaForRun(nextRun) : "");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Falha ao carregar fila.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadRuns(null);
  }, [loadRuns]);

  useEffect(() => {
    if (!selectedRun || !selectedSchema) {
      setDraft("");
      return;
    }
    let cancelled = false;
    setError(null);
    void fetchWorkflowArtifact(selectedRun.run_id, selectedSchema)
      .then(({ payload }) => {
        if (!cancelled) setDraft(JSON.stringify(payload, null, 2));
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Falha ao carregar artifact.");
      });
    return () => {
      cancelled = true;
    };
  }, [selectedRun, selectedSchema]);

  const saveCorrection = async () => {
    if (!selectedRun || !selectedSchema) return;
    setSaving(true);
    setMessage(null);
    setError(null);
    try {
      const parsed = JSON.parse(draft) as JsonRecord;
      await patchWorkflowArtifact(selectedRun.run_id, selectedSchema, parsed);
      setMessage("Correção salva. O artifact humano foi registrado.");
      await loadRuns(selectedRun.run_id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Correção inválida.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="flex h-full overflow-hidden bg-background">
      <aside className="w-[360px] shrink-0 overflow-y-auto border-r border-border p-4">
        <div className="mb-4 flex items-center justify-between gap-3">
          <div>
            <h1 className="text-sm font-semibold text-foreground">Fila de Revisão</h1>
            <p className="mt-1 font-mono text-xs text-muted-foreground">{runs.length} pendências</p>
          </div>
          <button
            type="button"
            onClick={() => void loadRuns(selectedRunId)}
            className="inline-flex h-8 w-8 items-center justify-center rounded-md text-muted-foreground hover:bg-accent hover:text-foreground"
            aria-label="Atualizar fila"
          >
            <RefreshCw className="h-4 w-4" />
          </button>
        </div>
        {loading ? (
          <p className="font-mono text-xs text-muted-foreground">Carregando...</p>
        ) : runs.length === 0 ? (
          <div className="rounded-md border border-border p-4 text-xs text-muted-foreground">
            Nenhuma pendência de revisão.
          </div>
        ) : (
          <div className="space-y-2">
            {runs.map((run) => (
              <button
                key={run.run_id}
                type="button"
                onClick={() => {
                  setSelectedRunId(run.run_id);
                  setSelectedSchema(preferredSchemaForRun(run));
                }}
                className={`w-full rounded-md border p-3 text-left transition-colors ${
                  selectedRunId === run.run_id
                    ? "border-foreground bg-accent"
                    : "border-border bg-card hover:bg-accent/60"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="truncate font-mono text-xs text-foreground">{run.run_id}</span>
                  <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-status-warning" />
                </div>
                <p className="mt-2 line-clamp-2 text-xs text-muted-foreground">{run.input_preview}</p>
                <p className="mt-2 font-mono text-[10px] text-muted-foreground">{formatDateTime(run.updated_at)}</p>
              </button>
            ))}
          </div>
        )}
      </aside>

      <main className="flex min-w-0 flex-1 flex-col overflow-hidden p-5">
        {selectedRun ? (
          <>
            <div className="mb-4 flex flex-wrap items-start justify-between gap-3 border-b border-border pb-4">
              <div className="min-w-0">
                <div className="font-mono text-[10px] uppercase tracking-wider text-muted-foreground">
                  Run em revisão
                </div>
                <h2 className="mt-1 truncate text-lg font-semibold text-foreground">{selectedRun.run_id}</h2>
                <div className="mt-2 flex flex-wrap gap-2">
                  {selectedRun.review_reasons.flatMap((item) =>
                    item.reasons.map((reason) => (
                      <span
                        key={`${item.stage}-${reason}`}
                        className="rounded bg-status-warning/15 px-2 py-1 font-mono text-[10px] text-status-warning"
                      >
                        {item.stage}: {reason}
                      </span>
                    )),
                  )}
                </div>
              </div>
              <div className="flex items-center gap-2">
                <select
                  value={selectedSchema}
                  onChange={(event) => setSelectedSchema(event.target.value)}
                  className="h-9 rounded-md border border-border bg-card px-3 font-mono text-xs text-foreground"
                >
                  {Object.keys(selectedRun.artifacts).map((schema) => (
                    <option key={schema} value={schema}>
                      {schema}
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  onClick={() => void saveCorrection()}
                  disabled={saving || !draft.trim()}
                  className="inline-flex h-9 items-center gap-2 rounded-md bg-foreground px-3 font-mono text-xs text-background disabled:cursor-not-allowed disabled:opacity-40"
                >
                  <Save className="h-3.5 w-3.5" />
                  Salvar PATCH
                </button>
              </div>
            </div>
            {message ? (
              <div className="mb-3 flex items-center gap-2 rounded-md border border-status-success/40 bg-status-success/10 p-3 text-xs text-status-success">
                <CheckCircle2 className="h-4 w-4" />
                {message}
              </div>
            ) : null}
            {error ? (
              <div className="mb-3 rounded-md border border-status-error/40 bg-status-error/10 p-3 text-xs text-status-error">
                {error}
              </div>
            ) : null}
            <textarea
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              spellCheck={false}
              className="min-h-0 flex-1 resize-none rounded-md border border-border bg-card p-4 font-mono text-xs leading-relaxed text-foreground outline-none focus:ring-1 focus:ring-ring"
            />
          </>
        ) : (
          <div className="flex flex-1 items-center justify-center text-sm text-muted-foreground">
            Selecione uma pendência para revisar.
          </div>
        )}
      </main>
    </div>
  );
};

export default ReviewQueue;
