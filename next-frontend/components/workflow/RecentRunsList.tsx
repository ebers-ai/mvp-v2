import { Trash2 } from "lucide-react";

import type { WorkflowRun } from "../../lib/types";
import { completedStageCount, relativeTime, reviewStageCount, shortId } from "../../lib/workflow";
import { Badge } from "./StatusBadge";

export function RecentRunsList({
  runs,
  activeRunId,
  deletingRunId,
  onSelectRun,
  onDeleteRun
}: {
  runs: WorkflowRun[];
  activeRunId?: string;
  deletingRunId?: string | null;
  onSelectRun: (runId: string) => void;
  onDeleteRun: (runId: string) => void;
}) {
  return (
    <section className="history">
      <div className="mono-label history-title">Runs recentes</div>
      {runs.length ? (
        runs.map((run) => {
          const reviewCount = reviewStageCount(run);
          return (
            <div
              className={`history-item ${activeRunId === run.run_id ? "active" : ""}`}
              key={run.run_id}
            >
              <button className="history-select" onClick={() => onSelectRun(run.run_id)} type="button">
                <div className="history-row-main">
                  <span title={run.run_id}>{shortId(run.run_id)}</span>
                  <Badge status={run.status} />
                </div>
                <div className="history-row-meta">
                  <span>{relativeTime(run.updated_at || run.created_at)}</span>
                  <span>{completedStageCount(run)}/{run.stages.length} stages</span>
                  {reviewCount ? <span className="review-pill">{reviewCount} revisão</span> : null}
                </div>
              </button>
              <button
                aria-label={`Excluir thread ${shortId(run.run_id)}`}
                className="history-delete-button"
                disabled={deletingRunId === run.run_id}
                onClick={() => onDeleteRun(run.run_id)}
                title="Excluir thread"
                type="button"
              >
                <Trash2 size={14} />
              </button>
            </div>
          );
        })
      ) : (
        <div className="empty compact-empty">Sem runs ainda.</div>
      )}
    </section>
  );
}
