"use client";

import { useEffect } from "react";
import { AlertTriangle, RefreshCw } from "lucide-react";

export default function Error({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  useEffect(() => {
    console.error("workflow.next_boundary_error", {
      message: error.message,
      digest: error.digest,
      stack: error.stack
    });
  }, [error]);

  return (
    <main className="boundary-page">
      <div className="renderer-fallback">
        <AlertTriangle size={20} />
        <strong>Não foi possível renderizar esta área.</strong>
        <p>A execução pode continuar disponível após tentar novamente.</p>
        <button className="button primary" onClick={reset}>
          <RefreshCw size={14} />
          Tentar novamente
        </button>
      </div>
    </main>
  );
}

