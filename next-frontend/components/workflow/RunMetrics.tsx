import type { WorkflowRun } from "../../lib/types";
import { artifactRefsForRun, completedStageCount, currentStage, failedStageCount, reviewStageCount, stageLabel } from "../../lib/workflow";

export function RunMetrics({ run }: { run: WorkflowRun | null }) {
  const stage = currentStage(run);
  const failures = failedStageCount(run);

  return (
    <div className="summary-grid">
      <div className="metric">
        <div className="mono-label">Stages completos</div>
        <div className="metric-value">{completedStageCount(run)}</div>
      </div>
      <div className="metric">
        <div className="mono-label">Review gates</div>
        <div className="metric-value">{reviewStageCount(run) + failures}</div>
      </div>
      <div className="metric">
        <div className="mono-label">Artefatos</div>
        <div className="metric-value">{artifactRefsForRun(run).length}</div>
      </div>
      <div className="metric">
        <div className="mono-label">Stage atual</div>
        <div className="metric-value text-metric">{stage ? stageLabel(stage.stage) : "-"}</div>
      </div>
    </div>
  );
}
