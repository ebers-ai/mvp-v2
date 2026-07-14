import { AlertTriangle, RefreshCw } from "lucide-react";

import type { WorkflowRun } from "../../lib/types";
import { currentStage, shortId, stageLabel } from "../../lib/workflow";

export function FatalErrorBanner({
  error,
  run,
  onRetry
}: {
  error: string | null;
  run: WorkflowRun | null;
  onRetry?: () => void;
}) {
  const failedStage = run?.stages.find((stage) => stage.status === "failed") || currentStage(run);
  if (!error && run?.status !== "failed") return null;

  return (
    <div className="fatal-banner" role="alert">
      <AlertTriangle size={17} />
      <div className="fatal-content">
        <div className="fatal-title">Falha que exige atenção</div>
        <div className="fatal-message">{error || run?.error_message || failedStage?.error_message || "A execução entrou em estado de falha."}</div>
        <div className="fatal-meta">
          {run?.correlation_id ? <span>correlation {shortId(run.correlation_id, 10, 6)}</span> : null}
          {failedStage ? <span>etapa {stageLabel(failedStage.stage)}</span> : null}
        </div>
      </div>
      {onRetry ? (
        <button className="button small" onClick={onRetry}>
          <RefreshCw size={13} />
          Tentar novamente
        </button>
      ) : null}
    </div>
  );
}
