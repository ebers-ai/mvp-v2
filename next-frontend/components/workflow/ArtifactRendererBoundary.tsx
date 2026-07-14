"use client";

import React from "react";

import { shortId } from "../../lib/workflow";

type Props = {
  runId?: string;
  correlationId?: string;
  resetKey: string;
  children: React.ReactNode;
};

type State = {
  error: Error | null;
};

export class ArtifactRendererBoundary extends React.Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  componentDidCatch(error: Error, info: React.ErrorInfo) {
    console.error("workflow.artifact_renderer_error", {
      run_id: this.props.runId,
      correlation_id: this.props.correlationId,
      error: { name: error.name, message: error.message },
      stack: info.componentStack
    });
  }

  componentDidUpdate(previous: Props) {
    if (previous.resetKey !== this.props.resetKey && this.state.error) {
      this.setState({ error: null });
    }
  }

  render() {
    if (!this.state.error) return this.props.children;

    return (
      <div className="renderer-fallback" role="alert">
        <strong>Não foi possível renderizar este artefato.</strong>
        <p>O restante da run continua disponível. Revise os detalhes técnicos ou tente selecionar o artefato novamente.</p>
        <details>
          <summary>Detalhes do erro</summary>
          <code>
            {this.state.error.name}: {this.state.error.message}
            {this.props.correlationId ? ` · correlation ${shortId(this.props.correlationId, 10, 6)}` : ""}
          </code>
        </details>
      </div>
    );
  }
}

