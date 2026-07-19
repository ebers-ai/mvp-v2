"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowLeft, RefreshCw } from "lucide-react";

import { WorkflowDashboard } from "../../components/workflow/WorkflowDashboard";
import { fetchWorkflowRun, listWorkflowRuns } from "../../lib/api";
import { getCurrentUser, subscribeAuth, type AppUser } from "../../lib/auth";
import type { WorkflowRun } from "../../lib/types";
import { artifactRefsForRun } from "../../lib/workflow";

const SELECTED_THREAD_KEY = "ebers.next.selected.thread.v1";

const getThreadId = (run: WorkflowRun) => run.session_id || run.run_id;

const runActivityTime = (run: WorkflowRun) => new Date(run.updated_at || run.created_at || 0).getTime() || 0;

export default function DashboardPage() {
  const [authReady, setAuthReady] = useState(false);
  const [user, setUser] = useState<AppUser | null>(null);
  const [run, setRun] = useState<WorkflowRun | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const syncAuth = () => {
      setUser(getCurrentUser());
      setAuthReady(true);
    };
    syncAuth();
    return subscribeAuth(syncAuth);
  }, []);

  const loadDashboardRun = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const runs = await listWorkflowRuns();
      const selectedThreadId = typeof window !== "undefined" ? window.localStorage.getItem(SELECTED_THREAD_KEY) : null;
      const candidates = selectedThreadId ? runs.filter((item) => getThreadId(item) === selectedThreadId) : runs;
      const latest = [...(candidates.length ? candidates : runs)].sort((left, right) => runActivityTime(right) - runActivityTime(left))[0];
      if (!latest) {
        setRun(null);
        return;
      }
      const selectedRun = await fetchWorkflowRun(latest.run_id, { context: { run_id: latest.run_id } });
      setRun(selectedRun);
    } catch (err) {
      setRun(null);
      setError(err instanceof Error ? err.message : "Falha ao carregar dashboard");
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!authReady || !user) {
      setIsLoading(false);
      return;
    }
    void loadDashboardRun();
  }, [authReady, loadDashboardRun, user]);

  const artifacts = useMemo(() => artifactRefsForRun(run), [run]);

  if (!authReady || isLoading) {
    return (
      <main className="dashboard-page">
        <section className="dashboard-page-empty">
          <img src="/img/icon.png" alt="Ebers" />
          <strong>Carregando dashboard</strong>
        </section>
      </main>
    );
  }

  if (!user) {
    return (
      <main className="dashboard-page">
        <section className="dashboard-page-empty">
          <img src="/img/icon.png" alt="Ebers" />
          <strong>Sessão necessária</strong>
          <Link className="button primary" href="/login">
            Entrar
          </Link>
        </section>
      </main>
    );
  }

  return (
    <main className="dashboard-page">
      <header className="dashboard-page-header">
        <Link className="button small" href="/">
          <ArrowLeft size={14} />
          Conversas
        </Link>
        <div>
          <span className="mono-label">Ebers</span>
          <h1>Dashboard</h1>
          <p>Métricas calculadas a partir da conversa selecionada.</p>
        </div>
        <button className="button small" onClick={() => void loadDashboardRun()} type="button">
          <RefreshCw size={14} />
          Atualizar
        </button>
      </header>

      {error ? <div className="error dashboard-page-error">{error}</div> : null}
      {!run && !error ? (
        <section className="dashboard-page-empty">
          <img src="/img/icon.png" alt="Ebers" />
          <strong>Nenhuma conversa com execução disponível</strong>
          <p>Inicie uma conversa para gerar dados reais de dashboard.</p>
        </section>
      ) : (
        <WorkflowDashboard artifacts={artifacts} run={run} />
      )}
    </main>
  );
}
