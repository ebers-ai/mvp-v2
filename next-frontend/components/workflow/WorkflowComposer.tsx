import { Play, RefreshCw } from "lucide-react";

export function WorkflowComposer({
  text,
  sessionId,
  isSubmitting,
  submitError,
  onTextChange,
  onSessionIdChange,
  onSubmit,
  onRefresh
}: {
  text: string;
  sessionId: string;
  isSubmitting: boolean;
  submitError: string | null;
  onTextChange: (value: string) => void;
  onSessionIdChange: (value: string) => void;
  onSubmit: () => void;
  onRefresh: () => void;
}) {
  return (
    <section className="composer">
      <div className="mono-label">Texto clínico</div>
      <textarea value={text} onChange={(event) => onTextChange(event.target.value)} />
      <details className="composer-options">
        <summary>Opções da execução</summary>
        <label>
          <span className="mono-label">Session ID</span>
          <input value={sessionId} onChange={(event) => onSessionIdChange(event.target.value)} />
        </label>
      </details>
      <div className="toolbar">
        <button className="button primary" disabled={isSubmitting || !text.trim()} onClick={onSubmit}>
          {isSubmitting ? <RefreshCw className="spin-icon" size={14} /> : <Play size={14} />}
          {isSubmitting ? "Criando run" : "Executar"}
        </button>
        <button className="button" onClick={onRefresh} disabled={isSubmitting}>
          <RefreshCw size={14} />
          Atualizar
        </button>
      </div>
      {submitError ? <div className="error">{submitError}</div> : null}
    </section>
  );
}

