"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState, type FormEvent, type KeyboardEvent } from "react";
import {
  AlignLeft as LuAlignLeft,
  AlertTriangle,
  ExternalLink,
  LayoutDashboard,
  LogOut,
  MessageSquare,
  Monitor,
  Moon,
  MoreHorizontal,
  Pencil,
  Pin,
  PinOff,
  Plus,
  RefreshCw,
  Send,
  Sun,
  Trash2,
  UserRound
} from "lucide-react";

import { FatalErrorBanner } from "../components/workflow/FatalErrorBanner";
import { StageTimeline } from "../components/workflow/StageTimeline";
import { useGlobalErrorLogging } from "../hooks/useGlobalErrorLogging";
import { useWorkflowPolling } from "../hooks/useWorkflowPolling";
import { deleteWorkflowRun, fetchArtifact, fetchWorkflowRun, listWorkflowRuns, saveArtifactCorrection, startWorkflowRun } from "../lib/api";
import { getCurrentUser, logout, subscribeAuth, type AppUser } from "../lib/auth";
import type { ArtifactContent, WorkflowRun } from "../lib/types";
import { completedStageCount, currentStage, isLiveRun, prettyJson, reviewStageCount, stageLabel, statusLabel, type JsonObject } from "../lib/workflow";

type ThemePreference = "system" | "dark" | "light";

type ThreadMeta = {
  title?: string;
  pinned?: boolean;
};

type ThreadItem = {
  id: string;
  title: string;
  pinned: boolean;
  runs: WorkflowRun[];
  latestRun: WorkflowRun;
  latestActivity: number;
};

const THREAD_META_KEY = "ebers.next.thread.meta.v1";
const SELECTED_THREAD_KEY = "ebers.next.selected.thread.v1";
const DRAFT_KEY = "ebers.next.composer.draft.v1";
const THEME_KEY = "ebers.next.theme.v1";

const createSessionId = () => {
  const randomId =
    typeof crypto !== "undefined" && "randomUUID" in crypto
      ? crypto.randomUUID()
      : `${Date.now()}-${Math.random().toString(36).slice(2, 9)}`;
  return `ebers-${randomId}`;
};

const getThreadId = (run: WorkflowRun) => run.session_id || run.run_id;

const normalizeTitle = (value: string) =>
  value
    .replace(/[`*_#>\[\](){}]/g, " ")
    .replace(/\s+/g, " ")
    .trim();

const titleCaseStart = (value: string) => {
  if (!value) return value;
  return value.charAt(0).toLocaleUpperCase("pt-BR") + value.slice(1);
};

const provisionalTitleFromRun = (run: WorkflowRun) => {
  const preview = normalizeTitle(run.input_preview || "");
  const withoutLead = preview.replace(
    /^paciente\s+(?:refere|relata|apresenta|informa|evolui\s+com|com|nega|traz|descreve)\s+/i,
    ""
  );
  const firstSentence = normalizeTitle(withoutLead.split(/[.!?\n]/)[0] || withoutLead);
  const candidate = firstSentence || "Conversa clínica";
  const words = candidate.split(" ").filter(Boolean);
  const short = words.length > 9 ? `${words.slice(0, 9).join(" ")}...` : candidate;
  return titleCaseStart(short.slice(0, 72));
};

const runActivityTime = (run: WorkflowRun) => new Date(run.updated_at || run.created_at || 0).getTime() || 0;

const sortRunsChronologically = (runs: WorkflowRun[]) =>
  [...runs].sort((left, right) => new Date(left.created_at).getTime() - new Date(right.created_at).getTime());

const readStoredJson = <T,>(key: string, fallback: T): T => {
  if (typeof window === "undefined") return fallback;
  const raw = window.localStorage.getItem(key);
  if (!raw) return fallback;
  try {
    return JSON.parse(raw) as T;
  } catch {
    return fallback;
  }
};

const themeLabel = (theme: ThemePreference) => {
  if (theme === "dark") return "Escuro";
  if (theme === "light") return "Claro";
  return "Sistema";
};

const runConversationTitle = (run: WorkflowRun) => {
  if (run.status === "failed") return "Falha na execução";
  if (run.status === "review_required" || run.stages.some((stage) => stage.status === "review_required")) {
    return "Revisão humana necessária";
  }
  if (isLiveRun(run)) return "Executando pipeline";
  if (run.status === "completed") return "Pipeline concluído";
  return "Preparando execução";
};

const runConversationSubtitle = (run: WorkflowRun) => {
  const activeStage = currentStage(run);
  if (run.status === "failed") return run.error_message || activeStage?.error_message || "A execução parou antes de concluir.";
  if (activeStage && isLiveRun(run)) return `Etapa atual: ${stageLabel(activeStage.stage)}`;
  if (run.status === "review_required" || run.stages.some((stage) => stage.status === "review_required")) {
    return "Há decisões clínicas ou terminológicas aguardando validação.";
  }
  return activeStage ? `${stageLabel(activeStage.stage)} · ${statusLabel(activeStage.status)}` : "Artefatos disponíveis para auditoria.";
};

function ReviewReasonCallout({ run }: { run: WorkflowRun }) {
  const reasons = (run.review_reasons || []).flatMap((item) =>
    item.reasons.map((reason) => ({
      stage: stageLabel(item.stage),
      reason
    }))
  );

  if (!reasons.length) return null;

  return (
    <div className="review-callout">
      <div className="review-callout-heading">
        <AlertTriangle size={16} />
        <strong>Revisão humana necessária</strong>
      </div>
      <ul>
        {reasons.map((item, index) => (
          <li key={`${item.stage}-${index}`}>
            <span>{item.stage}</span>
            {item.reason}
          </li>
        ))}
      </ul>
    </div>
  );
}

function PipelineCompactSummary({ run }: { run: WorkflowRun }) {
  const activeStage = currentStage(run);
  const reviews = reviewStageCount(run);
  const completed = completedStageCount(run);

  return (
    <div className="pipeline-summary">
      <div>
        <span>Status</span>
        <strong>{statusLabel(run.status)}</strong>
      </div>
      <div>
        <span>Stage</span>
        <strong>{activeStage ? stageLabel(activeStage.stage) : "Aguardando"}</strong>
      </div>
      <div>
        <span>Progresso</span>
        <strong>
          {completed}/{run.stages.length || 0}
        </strong>
      </div>
      <div>
        <span>Revisões</span>
        <strong>{reviews || "Nenhuma"}</strong>
      </div>
    </div>
  );
}

function ThemeIcon({ theme }: { theme: ThemePreference }) {
  if (theme === "dark") return <Moon size={15} />;
  if (theme === "light") return <Sun size={15} />;
  return <Monitor size={15} />;
}

export default function Home() {
  const router = useRouter();
  const [authReady, setAuthReady] = useState(false);
  const [uiPrefsReady, setUiPrefsReady] = useState(false);
  const [user, setUser] = useState<AppUser | null>(null);
  const [text, setText] = useState("");
  const [sessionId, setSessionId] = useState(createSessionId);
  const [runs, setRuns] = useState<WorkflowRun[]>([]);
  const [activeRun, setActiveRun] = useState<WorkflowRun | null>(null);
  const [pendingThreadId, setPendingThreadId] = useState<string | null>(null);
  const [pendingUserMessage, setPendingUserMessage] = useState<string | null>(null);
  const [threadMeta, setThreadMeta] = useState<Record<string, ThreadMeta>>({});
  const [openThreadMenu, setOpenThreadMenu] = useState<string | null>(null);
  const [selectedSchema, setSelectedSchema] = useState<string | null>(null);
  const [artifactContent, setArtifactContent] = useState<ArtifactContent | null>(null);
  const [relatedPayloads, setRelatedPayloads] = useState<Record<string, JsonObject>>({});
  const [artifactDraft, setArtifactDraft] = useState("");
  const [isSidebarOpen, setIsSidebarOpen] = useState(true);
  const [isMobileSidebarOpen, setIsMobileSidebarOpen] = useState(false);
  const [theme, setTheme] = useState<ThemePreference>("system");
  const [isArtifactLoading, setIsArtifactLoading] = useState(false);
  const [isSavingArtifact, setIsSavingArtifact] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [deletingThreadId, setDeletingThreadId] = useState<string | null>(null);
  const [fatalError, setFatalError] = useState<string | null>(null);
  const [artifactError, setArtifactError] = useState<string | null>(null);

  const selectedArtifactSha = selectedSchema ? activeRun?.artifacts[selectedSchema]?.sha256 : "";

  useEffect(() => {
    const syncAuth = () => {
      const current = getCurrentUser();
      setUser(current);
      setAuthReady(true);
    };

    syncAuth();
    return subscribeAuth(syncAuth);
  }, []);

  useEffect(() => {
    if (typeof window === "undefined") return;
    setThreadMeta(readStoredJson<Record<string, ThreadMeta>>(THREAD_META_KEY, {}));
    setPendingThreadId(window.localStorage.getItem(SELECTED_THREAD_KEY));
    setText(window.localStorage.getItem(DRAFT_KEY) || "");

    const storedTheme = window.localStorage.getItem(THEME_KEY);
    if (storedTheme === "dark" || storedTheme === "light" || storedTheme === "system") {
      setTheme(storedTheme);
    }
    setUiPrefsReady(true);
  }, []);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const media = window.matchMedia("(prefers-color-scheme: light)");
    const applyTheme = () => {
      const resolvedTheme = theme === "system" ? (media.matches ? "light" : "dark") : theme;
      document.documentElement.dataset.theme = resolvedTheme;
      document.documentElement.dataset.themePreference = theme;
    };

    applyTheme();
    window.localStorage.setItem(THEME_KEY, theme);
    if (theme !== "system") return undefined;
    media.addEventListener("change", applyTheme);
    return () => media.removeEventListener("change", applyTheme);
  }, [theme]);

  useEffect(() => {
    if (!uiPrefsReady || typeof window === "undefined") return;
    window.localStorage.setItem(THREAD_META_KEY, JSON.stringify(threadMeta));
  }, [threadMeta, uiPrefsReady]);

  useEffect(() => {
    if (!uiPrefsReady || typeof window === "undefined") return;
    window.localStorage.setItem(DRAFT_KEY, text);
  }, [text, uiPrefsReady]);

  useEffect(() => {
    if (!uiPrefsReady || typeof window === "undefined" || !activeRun) return;
    window.localStorage.setItem(SELECTED_THREAD_KEY, getThreadId(activeRun));
  }, [activeRun, uiPrefsReady]);

  const updateRun = useCallback((run: WorkflowRun) => {
    setActiveRun(run);
    setRuns((current) => {
      const exists = current.some((item) => item.run_id === run.run_id);
      if (!exists) return [run, ...current];
      return current.map((item) => (item.run_id === run.run_id ? run : item));
    });
  }, []);

  const { pollingWarning } = useWorkflowPolling({ run: activeRun, onRun: updateRun });
  useGlobalErrorLogging(activeRun);

  const clearThreadSelection = useCallback(() => {
    setActiveRun(null);
    setPendingUserMessage(null);
    setSelectedSchema(null);
    setArtifactContent(null);
    setRelatedPayloads({});
    setArtifactDraft("");
    setArtifactError(null);
    setSessionId(createSessionId());
    if (typeof window !== "undefined") window.localStorage.removeItem(SELECTED_THREAD_KEY);
  }, []);

  const refreshRuns = useCallback(async () => {
    const items = await listWorkflowRuns();
    setRuns(items);
  }, []);

  const refreshActiveRun = useCallback(async () => {
    if (!activeRun?.run_id) {
      await refreshRuns();
      return;
    }
    const run = await fetchWorkflowRun(activeRun.run_id, {
      context: { run_id: activeRun.run_id, correlation_id: activeRun.correlation_id }
    });
    updateRun(run);
  }, [activeRun?.correlation_id, activeRun?.run_id, refreshRuns, updateRun]);

  const applyArtifactPayload = (payload: JsonObject) => {
    setArtifactContent((current) => (current ? { ...current, payload } : current));
    setArtifactDraft(prettyJson(payload));
  };

  const loadSelectedArtifact = useCallback(async (run: WorkflowRun, schemaName: string, signal?: AbortSignal) => {
    setIsArtifactLoading(true);
    setArtifactError(null);
    try {
      const content = await fetchArtifact(run.run_id, schemaName, {
        signal,
        context: { run_id: run.run_id, correlation_id: run.correlation_id }
      });
      const related: Record<string, JsonObject> = {};
      if (schemaName === "DocumentPreparationResult" && run.artifacts.IngestionResult) {
        try {
          const source = await fetchArtifact(run.run_id, "IngestionResult", {
            signal,
            context: { run_id: run.run_id, correlation_id: run.correlation_id }
          });
          related.IngestionResult = source.payload;
        } catch {
          related.IngestionResult = {};
        }
      }
      setArtifactContent(content);
      setRelatedPayloads(related);
      setArtifactDraft(prettyJson(content.payload));
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      setArtifactContent(null);
      setRelatedPayloads({});
      setArtifactDraft("");
      setArtifactError(err instanceof Error ? err.message : "Falha ao carregar artefato");
    } finally {
      setIsArtifactLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!authReady || !user) return;
    refreshRuns().catch((err) => {
      setFatalError(err instanceof Error ? err.message : "Falha ao carregar conversas");
    });
  }, [authReady, refreshRuns, user]);

  const threads = useMemo<ThreadItem[]>(() => {
    const grouped = new Map<string, WorkflowRun[]>();
    runs.forEach((run) => {
      const threadId = getThreadId(run);
      grouped.set(threadId, [...(grouped.get(threadId) || []), run]);
    });

    return Array.from(grouped.entries())
      .map(([id, items]) => {
        const orderedRuns = sortRunsChronologically(items);
        const latestRun = orderedRuns.reduce((latest, run) => (runActivityTime(run) > runActivityTime(latest) ? run : latest), orderedRuns[0]);
        const meta = threadMeta[id] || {};
        return {
          id,
          title: normalizeTitle(meta.title || "") || provisionalTitleFromRun(orderedRuns[0]),
          pinned: Boolean(meta.pinned),
          runs: orderedRuns,
          latestRun,
          latestActivity: runActivityTime(latestRun)
        };
      })
      .sort((left, right) => {
        if (left.pinned !== right.pinned) return left.pinned ? -1 : 1;
        return right.latestActivity - left.latestActivity;
      });
  }, [runs, threadMeta]);

  const pinnedThreads = threads.filter((thread) => thread.pinned);
  const recentThreads = threads.filter((thread) => !thread.pinned);
  const activeThreadId = activeRun ? getThreadId(activeRun) : null;
  const activeThread = activeThreadId ? threads.find((thread) => thread.id === activeThreadId) : null;
  const activeThreadTitle = activeThread?.title || (activeRun ? provisionalTitleFromRun(activeRun) : "Nova conversa");
  const activeThreadRuns = useMemo(() => {
    if (!activeRun) return [];
    const threadId = getThreadId(activeRun);
    const byRunId = new Map<string, WorkflowRun>();
    runs.filter((run) => getThreadId(run) === threadId).forEach((run) => byRunId.set(run.run_id, run));
    byRunId.set(activeRun.run_id, activeRun);
    return sortRunsChronologically(Array.from(byRunId.values()));
  }, [activeRun, runs]);

  useEffect(() => {
    if (!pendingThreadId || activeRun || !threads.length) return;
    const thread = threads.find((item) => item.id === pendingThreadId);
    if (!thread) {
      setPendingThreadId(null);
      if (typeof window !== "undefined") window.localStorage.removeItem(SELECTED_THREAD_KEY);
      return;
    }

    setPendingThreadId(null);
    setSessionId(thread.id);
    fetchWorkflowRun(thread.latestRun.run_id, { context: { run_id: thread.latestRun.run_id } })
      .then(updateRun)
      .catch((err) => setFatalError(err instanceof Error ? err.message : "Falha ao restaurar conversa"));
  }, [activeRun, pendingThreadId, threads, updateRun]);

  useEffect(() => {
    const schemaExistsInRun =
      activeRun &&
      (Object.values(activeRun.artifacts).some((artifact) => artifact.schema_name === selectedSchema) ||
        activeRun.stages.some((stage) => stage.output_artifacts.some((artifact) => artifact.schema_name === selectedSchema)));

    if (selectedSchema && !schemaExistsInRun) {
      setSelectedSchema(null);
      setArtifactContent(null);
      setRelatedPayloads({});
      setArtifactDraft("");
    }
  }, [activeRun, selectedSchema]);

  useEffect(() => {
    if (!activeRun || !selectedSchema) return;
    const controller = new AbortController();
    void loadSelectedArtifact(activeRun, selectedSchema, controller.signal);
    return () => controller.abort();
  }, [activeRun, loadSelectedArtifact, selectedArtifactSha, selectedSchema]);

  const selectRunById = useCallback(
    async (runId: string) => {
      setFatalError(null);
      setPendingUserMessage(null);
      setSelectedSchema(null);
      setRelatedPayloads({});
      try {
        const run = await fetchWorkflowRun(runId, { context: { run_id: runId } });
        setSessionId(getThreadId(run));
        updateRun(run);
        return run;
      } catch (err) {
        setFatalError(err instanceof Error ? err.message : "Falha ao carregar conversa");
        return null;
      }
    },
    [updateRun]
  );

  const selectThread = async (thread: ThreadItem) => {
    setSessionId(thread.id);
    setOpenThreadMenu(null);
    setIsMobileSidebarOpen(false);
    await selectRunById(thread.latestRun.run_id);
  };

  const handleNewChat = () => {
    clearThreadSelection();
    setText("");
    setOpenThreadMenu(null);
    setIsMobileSidebarOpen(false);
  };

  const submit = async () => {
    const trimmed = text.trim();
    if (!trimmed || isSubmitting) return;

    const submittedText = trimmed;
    setPendingUserMessage(submittedText);
    setIsSubmitting(true);
    setFatalError(null);

    try {
      const run = await startWorkflowRun(submittedText, sessionId);
      setText("");
      setSessionId(getThreadId(run));
      setSelectedSchema(null);
      setRelatedPayloads({});
      updateRun(run);
      await refreshRuns();
      setPendingUserMessage(null);
    } catch (err) {
      setFatalError(err instanceof Error ? err.message : "Falha ao iniciar execução");
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleComposerSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    void submit();
  };

  const handleComposerKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key !== "Enter" || event.shiftKey) return;
    event.preventDefault();
    void submit();
  };

  const resizeComposer = (element: HTMLTextAreaElement) => {
    element.style.height = "auto";
    element.style.height = `${Math.min(element.scrollHeight, 180)}px`;
  };

  const deleteThread = async (thread: ThreadItem) => {
    if (deletingThreadId) return;
    const shouldDelete = window.confirm("Excluir esta thread? A run e os artefatos em disco serão removidos definitivamente.");
    if (!shouldDelete) return;

    setDeletingThreadId(thread.id);
    setFatalError(null);
    setOpenThreadMenu(null);
    try {
      for (const run of thread.runs) {
        await deleteWorkflowRun(run.run_id, { context: { run_id: run.run_id } });
      }
      setRuns((current) => current.filter((run) => getThreadId(run) !== thread.id));
      setThreadMeta((current) => {
        const next = { ...current };
        delete next[thread.id];
        return next;
      });
      if (activeThreadId === thread.id) {
        clearThreadSelection();
      }
    } catch (err) {
      setFatalError(err instanceof Error ? err.message : "Falha ao excluir thread");
    } finally {
      setDeletingThreadId(null);
    }
  };

  const renameThread = (thread: ThreadItem) => {
    const value = window.prompt("Renomear thread", thread.title);
    if (value === null) return;
    const title = normalizeTitle(value);
    setThreadMeta((current) => ({
      ...current,
      [thread.id]: {
        ...current[thread.id],
        title: title || undefined
      }
    }));
    setOpenThreadMenu(null);
  };

  const togglePinThread = (thread: ThreadItem) => {
    setThreadMeta((current) => ({
      ...current,
      [thread.id]: {
        ...current[thread.id],
        pinned: !thread.pinned
      }
    }));
    setOpenThreadMenu(null);
  };

  const cycleTheme = () => {
    setTheme((current) => (current === "system" ? "dark" : current === "dark" ? "light" : "system"));
  };

  const formatDraft = () => {
    try {
      const parsed = JSON.parse(artifactDraft) as JsonObject;
      applyArtifactPayload(parsed);
      setArtifactError(null);
    } catch (err) {
      setArtifactError(err instanceof Error ? err.message : "JSON inválido");
    }
  };

  const saveCorrection = async (resume: boolean) => {
    if (!activeRun?.run_id || !selectedSchema) return;
    setIsSavingArtifact(true);
    setArtifactError(null);
    setFatalError(null);
    try {
      const parsed = JSON.parse(artifactDraft) as JsonObject;
      const run = await saveArtifactCorrection(activeRun.run_id, selectedSchema, parsed, resume, {
        context: { run_id: activeRun.run_id, correlation_id: activeRun.correlation_id }
      });
      updateRun(run);
      await loadSelectedArtifact(run, selectedSchema);
    } catch (err) {
      const message = err instanceof Error ? err.message : "Falha ao salvar correção";
      setArtifactError(message);
      setFatalError(message);
    } finally {
      setIsSavingArtifact(false);
    }
  };

  const handleLogout = () => {
    logout();
    router.replace("/login");
  };

  const renderThreadSection = (label: string, items: ThreadItem[]) => {
    if (!items.length) return null;
    return (
      <section className="thread-section" key={label}>
        <div className="thread-section-title">{label}</div>
        <div className="thread-items">
          {items.map((thread) => (
            <div className={`thread-row ${activeThreadId === thread.id ? "active" : ""}`} key={thread.id}>
              <button className="thread-select" onClick={() => void selectThread(thread)} title={thread.title} type="button">
                <span>{thread.title}</span>
              </button>
              <div className="thread-menu-slot">
                <button
                  aria-label={`Opções da thread ${thread.title}`}
                  className="thread-menu-trigger"
                  disabled={deletingThreadId === thread.id}
                  onClick={() => setOpenThreadMenu((current) => (current === thread.id ? null : thread.id))}
                  type="button"
                >
                  <MoreHorizontal size={16} />
                </button>
                {openThreadMenu === thread.id ? (
                  <div className="thread-menu" role="menu">
                    <button onClick={() => renameThread(thread)} role="menuitem" type="button">
                      <Pencil size={14} />
                      Renomear
                    </button>
                    <button onClick={() => togglePinThread(thread)} role="menuitem" type="button">
                      {thread.pinned ? <PinOff size={14} /> : <Pin size={14} />}
                      {thread.pinned ? "Desafixar" : "Fixar"}
                    </button>
                    <button onClick={() => void deleteThread(thread)} role="menuitem" type="button">
                      <Trash2 size={14} />
                      Excluir
                    </button>
                  </div>
                ) : null}
              </div>
            </div>
          ))}
        </div>
      </section>
    );
  };

  if (!authReady) {
    return (
      <main className="auth-loading">
        <div className="auth-loading-card">
          <img src="/img/icon.png" alt="Ebers" />
          <strong>Ebers</strong>
          <span className="mono-label">Validando sessão Django JWT</span>
        </div>
      </main>
    );
  }

  if (!user) {
    return (
      <main className="auth-loading">
        <div className="auth-loading-card">
          <img src="/img/icon.png" alt="Ebers" />
          <strong>Ebers</strong>
          <span className="mono-label">Sessão Django JWT necessária</span>
          <div className="auth-loading-actions">
            <button className="button primary" onClick={() => router.replace("/login")} type="button">
              Entrar
            </button>
            <button className="button" onClick={() => router.replace("/register")} type="button">
              Criar conta
            </button>
          </div>
        </div>
      </main>
    );
  }

  return (
    <main className={`chat-shell ${isSidebarOpen ? "" : "sidebar-collapsed"} ${isMobileSidebarOpen ? "mobile-sidebar-open" : ""}`}>
      {isMobileSidebarOpen ? <button className="sidebar-backdrop" aria-label="Fechar sidebar" onClick={() => setIsMobileSidebarOpen(false)} type="button" /> : null}

      <aside className="chat-sidebar" aria-label="Navegação de conversas">
        <div className="chat-sidebar-header">
          <div className="brand-mark image-mark" title="Ebers">
            <img src="/img/icon.png" alt="Ebers" />
          </div>
          <div className="chat-brand-copy">
            <h1>Ebers</h1>
            <span>Pipeline clínica</span>
          </div>
          <button
            aria-label="Recolher sidebar"
            className="icon-button chat-sidebar-close"
            onClick={() => {
              setIsSidebarOpen(false);
              setIsMobileSidebarOpen(false);
            }}
            title="Recolher sidebar"
            type="button"
          >
            <LuAlignLeft size={16} />
          </button>
        </div>

        <nav className="chat-nav" aria-label="Ações da conversa">
          <button className="chat-nav-item" onClick={handleNewChat} type="button">
            <Plus size={16} />
            Novo chat
          </button>
          <Link className="chat-nav-item" href="/prompts" onClick={() => setIsMobileSidebarOpen(false)}>
            <MessageSquare size={15} />
            Prompts
          </Link>
          <Link className="chat-nav-item" href="/dashboard" onClick={() => setIsMobileSidebarOpen(false)}>
            <LayoutDashboard size={15} />
            Dashboard
          </Link>
          <a
            className="chat-nav-item"
            href="https://papiro-de-ebers.vercel.app/ig/core/"
            target="_blank"
            rel="noopener noreferrer"
          >
            <ExternalLink size={15} />
            Implementation guide
          </a>
        </nav>

        <div className="thread-list" onMouseLeave={() => setOpenThreadMenu(null)}>
          {threads.length ? (
            <>
              {renderThreadSection("Fixadas", pinnedThreads)}
              {renderThreadSection("Recentes", recentThreads)}
            </>
          ) : (
            <p className="thread-empty">Nenhuma conversa ainda.</p>
          )}
        </div>

        <footer className="sidebar-user-footer">
          <div className="sidebar-user-main">
            <span className="user-avatar">
              {user.photoDataUrl ? <img src={user.photoDataUrl} alt={user.name || user.email} /> : <UserRound size={15} />}
            </span>
            <span>{user.name || user.email}</span>
          </div>
          <button className="icon-button" onClick={cycleTheme} title={`Tema: ${themeLabel(theme)}`} type="button" aria-label={`Tema: ${themeLabel(theme)}`}>
            <ThemeIcon theme={theme} />
          </button>
          <button className="icon-button" onClick={handleLogout} title="Sair" type="button" aria-label="Sair">
            <LogOut size={15} />
          </button>
        </footer>
      </aside>

      <section className="chat-main" aria-label="Conversa Ebers">
        <div className="chat-topbar">
          <button
            aria-label="Abrir sidebar"
            className="icon-button main-sidebar-button"
            onClick={() => {
              setIsSidebarOpen(true);
              setIsMobileSidebarOpen(true);
            }}
            title="Abrir sidebar"
            type="button"
          >
            <LuAlignLeft size={16} />
          </button>
          <div className="chat-topbar-title">
            <strong>{activeThreadTitle}</strong>
            <span>{activeRun ? "Conversa clínica" : "Pronto para um novo texto clínico"}</span>
          </div>
        </div>

        <div className="conversation-scroll">
          <div className="conversation-inner">
            {!activeRun && !pendingUserMessage ? (
              <section className="empty-conversation" aria-label="Nova conversa">
                <img src="/img/icon.png" alt="Ebers" />
                <h2>Ebers</h2>
                <p>Envie um texto clínico para iniciar o pipeline e revisar os artefatos no fluxo da conversa.</p>
              </section>
            ) : null}

            {activeThreadRuns.map((run) => {
              const isSelectedRun = activeRun?.run_id === run.run_id;
              return (
                <div className="run-message-group" key={run.run_id}>
                  <article className="message user-message">
                    <div className="message-bubble user-bubble">{run.input_preview || "Texto clínico enviado."}</div>
                  </article>

                  <article className="message assistant-message">
                    <div className="assistant-avatar">
                      <img src="/img/icon.png" alt="" />
                    </div>
                    <div className="assistant-content">
                      <div className="assistant-heading">
                        <strong>{runConversationTitle(run)}</strong>
                        <span>{runConversationSubtitle(run)}</span>
                      </div>

                      <ReviewReasonCallout run={run} />

                      {isSelectedRun ? (
                        <>
                          <FatalErrorBanner
                            error={fatalError}
                            onRetry={() =>
                              refreshActiveRun().catch((err) => setFatalError(err instanceof Error ? err.message : "Falha ao tentar novamente"))
                            }
                            run={activeRun}
                          />
                          {pollingWarning ? <div className="soft-warning">{pollingWarning}</div> : null}
                          <div className="conversation-pipeline-card pipeline-response-card">
                            <PipelineCompactSummary run={activeRun} />
                            <details className="pipeline-details">
                              <summary>Ver detalhes do pipeline</summary>
                              <StageTimeline
                                content={artifactContent}
                                draft={artifactDraft}
                                error={artifactError}
                                isLoading={isArtifactLoading}
                                isSaving={isSavingArtifact}
                                onDraftChange={setArtifactDraft}
                                onFormatDraft={formatDraft}
                                onPayloadChange={applyArtifactPayload}
                                onSave={saveCorrection}
                                onSelectSchema={setSelectedSchema}
                                relatedPayloads={relatedPayloads}
                                run={activeRun}
                                selectedSchema={selectedSchema}
                              />
                            </details>
                          </div>
                        </>
                      ) : (
                        <button className="button small" onClick={() => void selectRunById(run.run_id)} type="button">
                          Ver resultado desta execução
                        </button>
                      )}
                    </div>
                  </article>
                </div>
              );
            })}

            {pendingUserMessage ? (
              <>
                <article className="message user-message">
                  <div className="message-bubble user-bubble">{pendingUserMessage}</div>
                </article>
                <article className="message assistant-message">
                  <div className="assistant-avatar">
                    <img src="/img/icon.png" alt="" />
                  </div>
                  <div className="assistant-content pending-assistant">
                    <RefreshCw className="spin-icon" size={16} />
                    <span>Iniciando execução no pipeline...</span>
                  </div>
                </article>
              </>
            ) : null}

            {fatalError && !activeRun ? (
              <article className="message assistant-message">
                <div className="assistant-avatar">
                  <img src="/img/icon.png" alt="" />
                </div>
                <div className="assistant-content">
                  <FatalErrorBanner error={fatalError} run={activeRun} onRetry={() => refreshRuns().catch(() => undefined)} />
                </div>
              </article>
            ) : null}
          </div>
        </div>

        <div className="conversation-composer-wrap">
          <div className="safety-note">O Ebers pode cometer erros. Por isso, lembre-se de conferir as informações.</div>
          <form className="conversation-composer" onSubmit={handleComposerSubmit}>
            <textarea
              aria-label="Texto clínico para o Ebers"
              onChange={(event) => {
                setText(event.target.value);
                resizeComposer(event.target);
              }}
              onInput={(event) => resizeComposer(event.currentTarget)}
              onKeyDown={handleComposerKeyDown}
              placeholder="Envie um texto clínico para o Ebers..."
              rows={1}
              value={text}
            />
            <button aria-label="Enviar" className="composer-send" disabled={isSubmitting || !text.trim()} type="submit">
              {isSubmitting ? <RefreshCw className="spin-icon" size={17} /> : <Send size={17} />}
            </button>
          </form>
        </div>
      </section>
    </main>
  );
}
