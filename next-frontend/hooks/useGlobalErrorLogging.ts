"use client";

import { useEffect } from "react";

import type { WorkflowRun } from "../lib/types";

export function useGlobalErrorLogging(run: WorkflowRun | null) {
  useEffect(() => {
    const base = {
      run_id: run?.run_id,
      correlation_id: run?.correlation_id
    };

    const onError = (event: ErrorEvent) => {
      console.error("workflow.client_error", {
        ...base,
        origin: "window.error",
        message: event.message,
        stack: event.error instanceof Error ? event.error.stack : undefined
      });
    };

    const onUnhandledRejection = (event: PromiseRejectionEvent) => {
      const reason = event.reason;
      console.error("workflow.client_error", {
        ...base,
        origin: "window.unhandledrejection",
        message: reason instanceof Error ? reason.message : String(reason),
        stack: reason instanceof Error ? reason.stack : undefined
      });
    };

    window.addEventListener("error", onError);
    window.addEventListener("unhandledrejection", onUnhandledRejection);

    return () => {
      window.removeEventListener("error", onError);
      window.removeEventListener("unhandledrejection", onUnhandledRejection);
    };
  }, [run?.correlation_id, run?.run_id]);
}

