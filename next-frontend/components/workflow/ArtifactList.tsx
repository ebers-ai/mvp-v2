import { AlertTriangle, CheckCircle2, FileText, ShieldCheck } from "lucide-react";

import type { ArtifactReference, WorkflowRun } from "../../lib/types";
import { schemaLabels, stageForSchema, stageLabel } from "../../lib/workflow";
import { Badge } from "./StatusBadge";

const artifactIcon = (status: string) => {
  if (status === "failed") return <AlertTriangle size={14} />;
  if (status === "review_required") return <ShieldCheck size={14} />;
  if (status === "completed") return <CheckCircle2 size={14} />;
  return <FileText size={14} />;
};

export function ArtifactList({
  run,
  artifacts,
  selectedSchema,
  onSelectSchema
}: {
  run: WorkflowRun | null;
  artifacts: ArtifactReference[];
  selectedSchema: string | null;
  onSelectSchema: (schemaName: string) => void;
}) {
  if (!artifacts.length) {
    return (
      <section className="panel artifact-panel">
        <div className="panel-header">
          <h3 className="panel-title">Transformações</h3>
        </div>
        <div className="empty compact-empty">Os artefatos aparecem progressivamente durante o processamento.</div>
      </section>
    );
  }

  return (
    <section className="panel artifact-panel">
      <div className="panel-header">
        <h3 className="panel-title">Transformações</h3>
        <span className="badge muted">{artifacts.length}</span>
      </div>
      <div className="artifact-list compact-artifacts">
        {artifacts.map((artifact) => {
          const stage = stageForSchema(run, artifact.schema_name);
          const status = stage?.status || "completed";
          return (
            <button
              className={`artifact-row ${selectedSchema === artifact.schema_name ? "active" : ""}`}
              key={artifact.schema_name}
              onClick={() => onSelectSchema(artifact.schema_name)}
            >
              <div className="artifact-main-line">
                <span className="artifact-icon">{artifactIcon(status)}</span>
                <span className="artifact-schema">{schemaLabels[artifact.schema_name] || artifact.schema_name}</span>
                <Badge status={status} />
              </div>
              <div className="stage-meta">
                {stage ? stageLabel(stage.stage) : schemaLabels[artifact.schema_name] || artifact.schema_name}
                {status === "review_required" ? " · revisão pendente" : ""}
              </div>
            </button>
          );
        })}
      </div>
    </section>
  );
}
