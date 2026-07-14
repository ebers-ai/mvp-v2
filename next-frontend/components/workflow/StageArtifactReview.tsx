"use client";

import { GitBranch, Save } from "lucide-react";

import type { ArtifactContent, ArtifactReference, WorkflowRun, WorkflowStage } from "../../lib/types";
import { schemaLabels, type JsonObject } from "../../lib/workflow";
import { ArtifactRendererBoundary } from "./ArtifactRendererBoundary";
import { ArtifactTechnicalDetails } from "./ArtifactTechnicalDetails";
import { RawJsonEditor } from "./RawJsonEditor";
import { Badge } from "./StatusBadge";
import { ArtifactStructuredView } from "./renderers/ArtifactStructuredView";

export function StageArtifactReview({
  run,
  stage,
  artifacts,
  activeSchema,
  content,
  relatedPayloads,
  draft,
  error,
  isLoading,
  isSaving,
  onSelectSchema,
  onDraftChange,
  onFormatDraft,
  onPayloadChange,
  onSave
}: {
  run: WorkflowRun | null;
  stage: WorkflowStage;
  artifacts: ArtifactReference[];
  activeSchema: string | null;
  content: ArtifactContent | null;
  relatedPayloads?: Record<string, JsonObject>;
  draft: string;
  error: string | null;
  isLoading: boolean;
  isSaving: boolean;
  onSelectSchema: (schemaName: string | null) => void;
  onDraftChange: (value: string) => void;
  onFormatDraft: () => void;
  onPayloadChange: (payload: JsonObject) => void;
  onSave: (resume: boolean) => void;
}) {
  const activeArtifact = artifacts.find((artifact) => artifact.schema_name === activeSchema) || artifacts[0] || null;
  const activeArtifactSchema = activeArtifact?.schema_name || null;
  const visibleContent =
    content && activeArtifactSchema && content.artifact.schema_name === activeArtifactSchema ? content : null;

  if (!activeArtifact) {
    return (
      <div className="stage-artifact-panel">
        <div className="empty compact-empty">
          {stage.status === "pending" || stage.status === "running"
            ? "Esta etapa ainda está processando. A transformação aparece aqui assim que o artefato for produzido."
            : "Esta etapa não produziu um artefato revisável."}
        </div>
      </div>
    );
  }

  return (
    <div className="stage-artifact-panel">
      <div className="node-section-title">
        <div>
          <div className="mono-label">Transformação da etapa</div>
          <h4>{schemaLabels[activeArtifact.schema_name] || activeArtifact.schema_name}</h4>
        </div>
        <Badge status={stage.status || String(visibleContent?.payload.status || "completed")} />
      </div>

      {artifacts.length > 1 ? (
        <div className="stage-output-tabs" role="tablist" aria-label="Artefatos da etapa">
          {artifacts.map((artifact) => (
            <button
              aria-selected={artifact.schema_name === activeArtifact.schema_name}
              className={artifact.schema_name === activeArtifact.schema_name ? "active" : ""}
              key={artifact.schema_name}
              onClick={() => onSelectSchema(artifact.schema_name)}
              role="tab"
              type="button"
            >
              {schemaLabels[artifact.schema_name] || artifact.schema_name}
            </button>
          ))}
        </div>
      ) : null}

      {isLoading ? <div className="empty compact-empty">Carregando transformação...</div> : null}
      {error ? <div className="error inspector-error">{error}</div> : null}
      {!isLoading && !error && !visibleContent ? (
        <div className="empty compact-empty">Artefato ainda não disponível para esta etapa.</div>
      ) : null}

      {visibleContent ? (
        <div className="inspector-body stage-review-body">
          <ArtifactRendererBoundary
            correlationId={run?.correlation_id || visibleContent.artifact.correlation_id}
            resetKey={`${visibleContent.artifact.schema_name}:${visibleContent.artifact.sha256}`}
            runId={run?.run_id || visibleContent.artifact.run_id}
          >
            <ArtifactStructuredView
              relatedPayloads={relatedPayloads}
              schemaName={visibleContent.artifact.schema_name}
              payload={visibleContent.payload}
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

          <ArtifactTechnicalDetails artifact={visibleContent.artifact} payload={visibleContent.payload} />
          <RawJsonEditor disabled={isSaving} draft={draft} onDraftChange={onDraftChange} onFormat={onFormatDraft} />
        </div>
      ) : null}
    </div>
  );
}
