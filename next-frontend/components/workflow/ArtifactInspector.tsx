"use client";

import { GitBranch, Save, ShieldCheck, SquarePen } from "lucide-react";

import type { ArtifactContent, ArtifactReference, WorkflowRun } from "../../lib/types";
import { firstReviewSchema, schemaLabels, stageForSchema, stageLabel, type JsonObject } from "../../lib/workflow";
import { ArtifactRendererBoundary } from "./ArtifactRendererBoundary";
import { ArtifactTechnicalDetails } from "./ArtifactTechnicalDetails";
import { RawJsonEditor } from "./RawJsonEditor";
import { Badge } from "./StatusBadge";
import { ArtifactStructuredView } from "./renderers/ArtifactStructuredView";

function EmptyInspector({
  run,
  artifacts,
  onSelectSchema
}: {
  run: WorkflowRun | null;
  artifacts: ArtifactReference[];
  onSelectSchema: (schemaName: string) => void;
}) {
  const pendingSchema = firstReviewSchema(run);
  const stage = run?.stages.find((item) => item.status === "running") || run?.stages.find((item) => item.status === "pending");

  return (
    <div className="empty-inspector">
      <ShieldCheck size={20} />
      <strong>Selecione uma transformação para revisar</strong>
      <p>
        {artifacts.length
          ? `${artifacts.length} artefatos disponíveis. ${pendingSchema ? "Há revisão pendente." : "Nenhum item pendente selecionado."}`
          : stage
            ? `Processando ${stageLabel(stage.stage)}. Os artefatos aparecerão progressivamente.`
            : "Inicie uma execução para gerar artefatos."}
      </p>
      <div className="empty-actions">
        {pendingSchema ? (
          <button className="button primary" onClick={() => onSelectSchema(pendingSchema)}>
            <SquarePen size={14} />
            Revisar pendência
          </button>
        ) : null}
        {!pendingSchema && artifacts[0] ? (
          <button className="button" onClick={() => onSelectSchema(artifacts[0].schema_name)}>
            Abrir primeiro artefato
          </button>
        ) : null}
      </div>
    </div>
  );
}

export function ArtifactInspector({
  run,
  artifacts,
  content,
  relatedPayloads,
  draft,
  error,
  isLoading,
  isSaving,
  selectedSchema,
  onSelectSchema,
  onDraftChange,
  onFormatDraft,
  onPayloadChange,
  onSave
}: {
  run: WorkflowRun | null;
  artifacts: ArtifactReference[];
  content: ArtifactContent | null;
  relatedPayloads?: Record<string, JsonObject>;
  draft: string;
  error: string | null;
  isLoading: boolean;
  isSaving: boolean;
  selectedSchema: string | null;
  onSelectSchema: (schemaName: string) => void;
  onDraftChange: (value: string) => void;
  onFormatDraft: () => void;
  onPayloadChange: (payload: JsonObject) => void;
  onSave: (resume: boolean) => void;
}) {
  const stage = selectedSchema ? stageForSchema(run, selectedSchema) : undefined;

  return (
    <section className={`panel inspector-panel ${selectedSchema ? "has-selection" : ""}`}>
      <div className="panel-header">
        <h3 className="panel-title">
          <ShieldCheck size={15} />
          Transformação
        </h3>
        <span className="badge">
          <SquarePen size={13} />
          {selectedSchema ? schemaLabels[selectedSchema] || selectedSchema : "sem seleção"}
        </span>
      </div>

      {!selectedSchema ? <EmptyInspector artifacts={artifacts} onSelectSchema={onSelectSchema} run={run} /> : null}
      {selectedSchema && isLoading ? <div className="empty compact-empty">Carregando transformação...</div> : null}
      {selectedSchema && error ? <div className="error inspector-error">{error}</div> : null}
      {selectedSchema && !isLoading && !content ? <div className="empty compact-empty">Artefato ainda não disponível.</div> : null}

      {content ? (
        <div className="inspector-body">
          <div className="artifact-heading">
            <div>
              <div className="mono-label">Artefato selecionado</div>
              <h3>{schemaLabels[content.artifact.schema_name] || content.artifact.schema_name}</h3>
            </div>
            <Badge status={stage?.status || String(content.payload.status || "completed")} />
          </div>

          <ArtifactRendererBoundary
            correlationId={run?.correlation_id || content.artifact.correlation_id}
            resetKey={`${content.artifact.schema_name}:${content.artifact.sha256}`}
            runId={run?.run_id || content.artifact.run_id}
          >
            <ArtifactStructuredView
              relatedPayloads={relatedPayloads}
              schemaName={content.artifact.schema_name}
              payload={content.payload}
              onPayloadChange={onPayloadChange}
            />
          </ArtifactRendererBoundary>

          <div className="review-actions">
            <button className="button" disabled={isSaving} onClick={() => onSave(false)}>
              <Save size={14} />
              Salvar
            </button>
            <button className="button primary" disabled={isSaving} onClick={() => onSave(true)}>
              <GitBranch size={14} />
              Salvar e reprocessar
            </button>
          </div>

          <ArtifactTechnicalDetails artifact={content.artifact} payload={content.payload} />
          <RawJsonEditor disabled={isSaving} draft={draft} onDraftChange={onDraftChange} onFormat={onFormatDraft} />
        </div>
      ) : null}
    </section>
  );
}
