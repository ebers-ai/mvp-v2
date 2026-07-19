"use client";

import { ChevronRight } from "lucide-react";
import { useEffect, useState } from "react";

import { currentStage, durationLabel, schemaLabels, stageLabel, statusLabel, type JsonObject } from "../../lib/workflow";
import type { ArtifactContent, WorkflowRun, WorkflowStage } from "../../lib/types";
import { StageArtifactReview } from "./StageArtifactReview";
import { Badge, statusIcon } from "./StatusBadge";

type StageSummaryItem = { label: string; value: string | number; tone?: "default" | "warning" | "error" };

function StageSummaryStrip({ items }: { items: StageSummaryItem[] }) {
  return (
    <div className="stage-summary-strip">
      {items.map((item) => (
        <div className={`stage-summary-item ${item.tone || "default"}`} key={item.label}>
          <span className="mono-label">{item.label}</span>
          <strong>{item.value}</strong>
        </div>
      ))}
    </div>
  );
}

function StageDetail({
  run,
  stage,
  index,
  isCurrent,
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
  index: number;
  isCurrent: boolean;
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
  const activeArtifact = stage.output_artifacts.find((artifact) => artifact.schema_name === activeSchema) || stage.output_artifacts[0] || null;
  const visibleContent =
    content && activeArtifact && content.artifact.schema_name === activeArtifact.schema_name ? content : null;
  const hasReview = stage.status === "review_required" || Boolean(visibleContent?.payload.status === "review_required");
  const summary: StageSummaryItem[] = [
    { label: "status", value: statusLabel(stage.status), tone: hasReview ? "warning" : stage.status === "failed" ? "error" : "default" },
    { label: "duração", value: durationLabel(stage) },
    { label: "tentativas", value: stage.attempts },
    { label: "artefato", value: activeArtifact ? schemaLabels[activeArtifact.schema_name] || activeArtifact.schema_name : "pendente" }
  ];

  return (
    <div className="timeline-stage-panel">
      <div className="timeline-stage-header">
        <div className="timeline-stage-title">
          <div>
            <div className="node-eyebrow">Nodo {String(index + 1).padStart(2, "0")}</div>
            <div className="stage-name">{stageLabel(stage.stage)}</div>
            <div className="stage-meta">
              {isCurrent ? "Etapa atual" : stage.status === "running" ? "Em processamento" : statusLabel(stage.result_status || stage.status)} ·{" "}
              {durationLabel(stage)}
            </div>
          </div>
        </div>
        <Badge status={stage.status} />
      </div>

      <StageSummaryStrip items={summary} />

      <StageArtifactReview
        activeSchema={activeArtifact?.schema_name || null}
        artifacts={stage.output_artifacts}
        content={content}
        draft={draft}
        error={error}
        isLoading={isLoading}
        isSaving={isSaving}
        onDraftChange={onDraftChange}
        onFormatDraft={onFormatDraft}
        onPayloadChange={onPayloadChange}
        onSave={onSave}
        onSelectSchema={onSelectSchema}
        relatedPayloads={relatedPayloads}
        run={run}
        stage={stage}
      />

      {stage.error_message ? <div className="error compact">{stage.error_message}</div> : null}

      <details className="stage-technical-details">
        <summary>Execução técnica</summary>
        <div className="diagnostic-grid">
          <div>
            <span className="mono-label">Service</span>
            <strong>{stage.service}</strong>
          </div>
          <div>
            <span className="mono-label">Endpoint</span>
            <strong>{stage.endpoint}</strong>
          </div>
          <div>
            <span className="mono-label">Attempts</span>
            <strong>{stage.attempts}</strong>
          </div>
          <div>
            <span className="mono-label">Duração</span>
            <strong>{durationLabel(stage)}</strong>
          </div>
        </div>
      </details>
    </div>
  );
}

function StageNode({
  stage,
  index,
  isCurrent,
  isSelected,
  onSelect
}: {
  stage: WorkflowStage;
  index: number;
  isCurrent: boolean;
  isSelected: boolean;
  onSelect: () => void;
}) {
  const isDone = stage.status === "completed";

  return (
    <button
      aria-current={isSelected ? "step" : undefined}
      className={`timeline-node ${stage.status} ${isCurrent ? "current" : ""} ${isDone ? "done" : ""} ${
        isSelected ? "selected" : ""
      }`}
      onClick={onSelect}
      type="button"
    >
      <span className="stage-index">{String(index + 1).padStart(2, "0")}</span>
      <span className="timeline-status-icon">{statusIcon(stage.status, 15)}</span>
      <span className="timeline-copy">
        <span className="stage-name">{stageLabel(stage.stage)}</span>
        <span className="stage-meta">
          {stage.status === "running" ? "Em processamento" : statusLabel(stage.result_status || stage.status)} · {durationLabel(stage)}
        </span>
      </span>
      <ChevronRight className="timeline-node-chevron" size={15} />
    </button>
  );
}

export function StageTimeline({
  run,
  selectedSchema,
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
  selectedSchema: string | null;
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
  const [selectionRunId, setSelectionRunId] = useState<string | null>(null);
  const [manualStageName, setManualStageName] = useState<string | null>(null);
  const activeStage = run ? currentStage(run) : null;
  const firstStage = run?.stages[0] || null;
  const preferredStageName = activeStage?.stage || firstStage?.stage || null;
  const currentManualStageName = run && selectionRunId === run.run_id ? manualStageName : null;
  const selectedStageName = currentManualStageName || preferredStageName;
  const selectedStage =
    run?.stages.find((stage) => stage.stage === selectedStageName) || activeStage || firstStage || null;
  const selectedStageIndex = run && selectedStage ? run.stages.findIndex((stage) => stage.stage === selectedStage.stage) : -1;
  const selectedOutputSchema =
    selectedStage?.output_artifacts.find((artifact) => artifact.schema_name === selectedSchema)?.schema_name ||
    selectedStage?.output_artifacts[0]?.schema_name ||
    null;

  useEffect(() => {
    if (!run) {
      setSelectionRunId(null);
      setManualStageName(null);
      onSelectSchema(null);
      return;
    }

    if (selectionRunId !== run.run_id) {
      setSelectionRunId(run.run_id);
      setManualStageName(null);
      return;
    }

    const hasManualStage = manualStageName ? run.stages.some((stage) => stage.stage === manualStageName) : true;

    if (!hasManualStage) {
      setManualStageName(null);
    }
  }, [manualStageName, onSelectSchema, run, selectionRunId]);

  useEffect(() => {
    if (!run) return;
    if (selectedSchema !== selectedOutputSchema) {
      onSelectSchema(selectedOutputSchema);
    }
  }, [onSelectSchema, run, selectedOutputSchema, selectedSchema]);

  if (!run) {
    return (
      <section className="panel pipeline-panel">
        <div className="panel-header">
          <h3 className="panel-title">Pipeline</h3>
        </div>
        <div className="empty compact-empty">Inicie ou selecione uma run para acompanhar os stages.</div>
      </section>
    );
  }

  return (
    <section className="panel pipeline-panel">
      <div className="panel-header">
        <h3 className="panel-title">Timeline do pipeline</h3>
        <span className="badge muted">{run.stages.length} stages</span>
      </div>
      <div className="horizontal-timeline">
        <div className="timeline-rail" aria-label="Etapas do pipeline">
          {run.stages.map((stage, index) => (
            <StageNode
              index={index}
              isCurrent={stage.stage === activeStage?.stage}
              isSelected={stage.stage === selectedStage?.stage}
              key={stage.stage}
              onSelect={() => {
                setSelectionRunId(run.run_id);
                setManualStageName(stage.stage);
                onSelectSchema(stage.output_artifacts[0]?.schema_name || null);
              }}
              stage={stage}
            />
          ))}
        </div>
        {selectedStage ? (
          <StageDetail
            activeSchema={selectedOutputSchema}
            content={content}
            draft={draft}
            error={error}
            index={selectedStageIndex}
            isCurrent={selectedStage.stage === activeStage?.stage}
            isLoading={isLoading}
            isSaving={isSaving}
            onDraftChange={onDraftChange}
            onFormatDraft={onFormatDraft}
            onPayloadChange={onPayloadChange}
            onSave={onSave}
            onSelectSchema={onSelectSchema}
            relatedPayloads={relatedPayloads}
            run={run}
            stage={selectedStage}
          />
        ) : (
          <div className="empty compact-empty">Nenhum stage disponível para esta run.</div>
        )}
      </div>
    </section>
  );
}
