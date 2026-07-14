"use client";

import { useEffect, useState } from "react";

import { fetchWorkflowRun } from "../lib/api";
import type { WorkflowRun } from "../lib/types";
import { isLiveRun } from "../lib/workflow";

export function useWorkflowPolling({
  run,
  onRun,
  intervalMs = 900
}: {
  run: WorkflowRun | null;
  onRun: (run: WorkflowRun) => void;
  intervalMs?: number;
}) {
  const [pollingWarning, setPollingWarning] = useState<string | null>(null);

  useEffect(() => {
    if (!run?.run_id || !isLiveRun(run)) {
      setPollingWarning(null);
      return;
    }

    let cancelled = false;
    let inFlight = false;
    let controller: AbortController | null = null;

    const poll = async () => {
      if (inFlight) return;
      inFlight = true;
      controller = new AbortController();
      try {
        const nextRun = await fetchWorkflowRun(run.run_id, {
          signal: controller.signal,
          context: { run_id: run.run_id, correlation_id: run.correlation_id }
        });
        if (cancelled) return;
        onRun(nextRun);
        setPollingWarning(null);
      } catch (error) {
        if (cancelled || (error instanceof DOMException && error.name === "AbortError")) return;
        setPollingWarning("Atualização temporariamente indisponível");
      } finally {
        inFlight = false;
      }
    };

    void poll();
    const timer = window.setInterval(poll, intervalMs);

    return () => {
      cancelled = true;
      controller?.abort();
      window.clearInterval(timer);
    };
  }, [intervalMs, onRun, run?.correlation_id, run?.run_id, run?.status]);

  return { pollingWarning };
}

