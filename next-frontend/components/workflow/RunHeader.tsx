"use client";

import { Check, Copy, RefreshCw } from "lucide-react";
import { useState } from "react";

import type { WorkflowRun } from "../../lib/types";
import { runHeading, shortId } from "../../lib/workflow";
import { API_DISPLAY_LABEL } from "../../lib/api";
import { PollingIndicator } from "./PollingIndicator";
import { Badge } from "./StatusBadge";

export function RunHeader({
  run,
  isLive,
  pollingWarning,
  onRefresh
}: {
  run: WorkflowRun | null;
  isLive: boolean;
  pollingWarning: string | null;
  onRefresh: () => void;
}) {
  const [copied, setCopied] = useState(false);
  const heading = runHeading(run);

  const copyCorrelation = async () => {
    if (!run?.correlation_id) return;
    await navigator.clipboard.writeText(run.correlation_id);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1400);
  };

  return (
    <div className="run-header">
      <div className="run-header-main">
        <div className="mono-label">Execução selecionada</div>
        <h2>{heading.title}</h2>
        <p>{heading.subtitle}</p>
        {run?.correlation_id ? (
          <button className="correlation-button" title={run.correlation_id} onClick={copyCorrelation}>
            {copied ? <Check size={13} /> : <Copy size={13} />}
            correlation {shortId(run.correlation_id, 10, 6)}
            <span>{copied ? "Copiado" : "Copiar"}</span>
          </button>
        ) : null}
      </div>
      <div className="run-header-actions">
        <span className="badge muted">{API_DISPLAY_LABEL}</span>
        <PollingIndicator isLive={isLive} warning={pollingWarning} updatedAt={run?.updated_at} />
        {run ? <Badge status={run.status} /> : <Badge status="pending" />}
        <button className="icon-button" aria-label="Atualizar run" onClick={onRefresh}>
          <RefreshCw size={15} />
        </button>
      </div>
    </div>
  );
}

