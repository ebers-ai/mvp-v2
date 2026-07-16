import { useEffect, useMemo, useState } from "react";
import { AlertTriangle, Bell, CheckCircle2, Menu, MoreHorizontal, Search, Star, Trash2, UserRound, X } from "lucide-react";
import { Outlet, useLocation, useNavigate } from "react-router-dom";
import { getCurrentUser, subscribeAuth } from "@/lib/auth";
import { deleteThread, fetchUserThreads, setThreadFavorite, ThreadListItem } from "@/lib/api";
import { getPipelineRuntimeState, subscribePipelineRuntime } from "@/lib/pipelineRuntime";

const formatDateTime = (value: string): string => {
  const date = new Date(value);
  return Intl.DateTimeFormat("pt-BR", {
    day: "2-digit",
    month: "2-digit",
    year: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
};

const formatDuration = (durationMs: number): string => {
  if (durationMs < 1000) return `${durationMs}ms`;
  if (durationMs < 60_000) return `${(durationMs / 1000).toFixed(1)}s`;
  const minutes = Math.floor(durationMs / 60_000);
  const seconds = Math.round((durationMs % 60_000) / 1000);
  return `${minutes}m ${seconds}s`;
};

const AppLayout = () => {
  const [notifications, setNotifications] = useState<
    Array<{
      id: string;
      kind: "success" | "error";
      title: string;
      description: string;
      createdAt: string;
      threadId: string;
    }>
  >([]);
  const [threads, setThreads] = useState<ThreadListItem[]>([]);
  const [isHistoryOpen, setIsHistoryOpen] = useState(false);
  const [isNotificationsOpen, setIsNotificationsOpen] = useState(false);
  const [photo, setPhoto] = useState<string | null>(null);
  const [hasRunningPipeline, setHasRunningPipeline] = useState(getPipelineRuntimeState().isRunning);
  const [activeThreadView, setActiveThreadView] = useState<"all" | "favorites">("all");
  const [actionsOpenThreadId, setActionsOpenThreadId] = useState<string | null>(null);
  const navigate = useNavigate();
  const location = useLocation();

  useEffect(() => {
    let isCancelled = false;
    const syncThreads = async () => {
      const user = getCurrentUser();
      if (!user?.id) {
        if (!isCancelled) setThreads([]);
        return;
      }
      try {
        const payload = await fetchUserThreads(user.id, 50, 0);
        if (!isCancelled) setThreads(payload.threads);
      } catch {
        if (!isCancelled) setThreads([]);
      }
    };
    void syncThreads();
    const unsubscribe = subscribeAuth(() => {
      void syncThreads();
    });
    return () => {
      isCancelled = true;
      unsubscribe();
    };
  }, []);

  useEffect(() => {
    const syncUser = () => setPhoto(getCurrentUser()?.photoDataUrl || null);
    syncUser();
    return subscribeAuth(syncUser);
  }, []);

  useEffect(() => {
    setIsHistoryOpen(false);
    setIsNotificationsOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    const addNotification = (item: {
      kind: "success" | "error";
      title: string;
      description: string;
      threadId: string;
    }) => {
      setNotifications((prev) => [
        {
          id: crypto.randomUUID(),
          createdAt: new Date().toISOString(),
          ...item,
        },
        ...prev,
      ]);
    };

    return subscribePipelineRuntime((snapshot, event) => {
      setHasRunningPipeline(snapshot.isRunning);

      if (event?.type === "completed") {
        addNotification({
          kind: "success",
          title: "Pipeline concluída",
          description: `Thread ${event.sessionId} finalizada com sucesso.`,
          threadId: event.sessionId,
        });
        const user = getCurrentUser();
        if (user?.id) {
          void fetchUserThreads(user.id, 50, 0)
            .then((payload) => setThreads(payload.threads))
            .catch(() => undefined);
        }
      }

      if (event?.type === "error") {
        addNotification({
          kind: "error",
          title: "Pipeline interrompida",
          description: event.error,
          threadId: event.sessionId,
        });
      }
    });
  }, []);

  const activeThreadId = useMemo(() => {
    const match = location.pathname.match(/^\/threads\/([^/]+)/);
    return match?.[1] || null;
  }, [location.pathname]);

  const visibleThreads = useMemo(() => {
    if (activeThreadView === "favorites") {
      return threads.filter((thread) => thread.isFavorite);
    }
    return threads;
  }, [activeThreadView, threads]);

  const toggleFavorite = async (threadId: string, currentValue: boolean) => {
    const user = getCurrentUser();
    if (!user?.id) return;

    try {
      await setThreadFavorite(user.id, threadId, !currentValue);
      setThreads((prev) =>
        prev.map((thread) =>
          thread.id === threadId ? { ...thread, isFavorite: !currentValue } : thread,
        ),
      );
    } finally {
      setActionsOpenThreadId(null);
    }
  };

  const removeThread = async (threadId: string) => {
    const user = getCurrentUser();
    if (!user?.id) return;

    try {
      await deleteThread(user.id, threadId);
      setThreads((prev) => prev.filter((thread) => thread.id !== threadId));
      if (activeThreadId === threadId) {
        navigate("/");
      }
    } finally {
      setActionsOpenThreadId(null);
    }
  };

  return (
    <div className="h-screen overflow-hidden bg-background text-foreground">
      <header className="fixed inset-x-0 top-0 z-40 flex h-14 items-center border-b border-border bg-background/95 px-3 backdrop-blur sm:px-4">
        <div className="flex w-full items-center justify-between">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setIsHistoryOpen(true)}
              className="inline-flex h-8 w-8 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
              aria-label="Abrir histórico de threads"
            >
              <Menu className="h-4 w-4" />
            </button>
            <button
              type="button"
              onClick={() => navigate("/")}
              className="inline-flex items-center text-sm font-semibold tracking-tight"
            >
              Ebers
            </button>
            <button
              type="button"
              onClick={() => navigate("/reviews")}
              className="hidden items-center gap-1.5 rounded-md px-2 py-1.5 font-mono text-xs text-muted-foreground transition-colors hover:bg-accent hover:text-foreground sm:inline-flex"
            >
              <AlertTriangle className="h-3.5 w-3.5" />
              Revisões
            </button>
          </div>

          <div className="flex items-center gap-1">
            <button
              type="button"
              onClick={() => setIsNotificationsOpen(true)}
              className="inline-flex h-8 w-8 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
              aria-label="Notificações"
            >
              <span className="relative inline-flex">
                <Bell className="h-4 w-4" />
                {hasRunningPipeline ? (
                  <span className="absolute -right-0.5 -top-0.5 h-2 w-2 rounded-full bg-status-warning" />
                ) : null}
              </span>
            </button>
            <button
              type="button"
              onClick={() => navigate("/profile")}
              className="inline-flex h-8 w-8 items-center justify-center overflow-hidden rounded-full border border-border text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
              aria-label="Abrir perfil"
            >
              {photo ? (
                <img src={photo} alt="Foto do médico" className="h-full w-full object-cover" />
              ) : (
                <UserRound className="h-4 w-4" />
              )}
            </button>
          </div>
        </div>
      </header>

      <main className="h-full pt-14">
        <Outlet />
      </main>

      <div
        className={`fixed inset-0 z-50 bg-black/45 backdrop-blur-[2px] transition-opacity duration-300 ${
          isHistoryOpen || isNotificationsOpen
            ? "pointer-events-auto opacity-100"
            : "pointer-events-none opacity-0"
        }`}
        onClick={() => {
          setIsHistoryOpen(false);
          setIsNotificationsOpen(false);
          setActionsOpenThreadId(null);
        }}
      />

      <aside
        className={`fixed left-0 top-0 z-[60] h-full w-[88%] max-w-[380px] border-r border-border bg-card transition-transform duration-300 sm:w-[360px] ${
          isHistoryOpen ? "translate-x-0" : "-translate-x-full"
        }`}
        onClick={() => setActionsOpenThreadId(null)}
      >
        <div className="flex h-14 items-center justify-between border-b border-border px-4">
          <div className="inline-flex items-center gap-2">
            <img src="/img/icon.png" alt="Ebers" className="h-9 w-9 rounded-sm object-cover" />
            <p className="text-sm font-semibold tracking-tight">Ebers</p>
          </div>
          <button
            type="button"
            onClick={() => setIsHistoryOpen(false)}
            className="inline-flex h-8 w-8 items-center justify-center rounded-md text-muted-foreground hover:bg-accent hover:text-foreground"
            aria-label="Fechar histórico"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex h-[calc(100%-56px)] flex-col">
          <button
            type="button"
            onClick={() => {
              navigate("/");
              setIsHistoryOpen(false);
            }}
            className="mx-4 mt-4 inline-flex items-center gap-2 rounded-md border border-border bg-background px-3 py-2 text-left text-xs font-mono text-muted-foreground transition-colors hover:text-foreground"
          >
            <Search className="h-3.5 w-3.5" />
            Nova execução
          </button>

          <div className="mx-4 mt-2 grid grid-cols-2 gap-2">
            <button
              type="button"
              onClick={() => setActiveThreadView("all")}
              className={`rounded-md border px-3 py-2 text-xs font-mono transition-colors ${
                activeThreadView === "all"
                  ? "border-foreground/40 bg-accent text-foreground"
                  : "border-border bg-background text-muted-foreground hover:text-foreground"
              }`}
            >
              Threads
            </button>
            <button
              type="button"
              onClick={() => setActiveThreadView("favorites")}
              className={`inline-flex items-center justify-center gap-1 rounded-md border px-3 py-2 text-xs font-mono transition-colors ${
                activeThreadView === "favorites"
                  ? "border-foreground/40 bg-accent text-foreground"
                  : "border-border bg-background text-muted-foreground hover:text-foreground"
              }`}
            >
              <Star className="h-3.5 w-3.5" />
              Favoritos
            </button>
          </div>

          <div className="mt-3 flex-1 overflow-y-auto px-4 pb-4">
            {visibleThreads.length === 0 ? (
              <p className="rounded-md border border-dashed border-border p-3 text-xs font-mono text-muted-foreground">
                {activeThreadView === "favorites"
                  ? "Nenhuma thread favorita ainda."
                  : "Nenhuma thread executada ainda."}
              </p>
            ) : (
              <div className="space-y-2">
                {visibleThreads.map((thread) => {
                  const isActive = activeThreadId === thread.id;
                  return (
                    <div
                      key={thread.id}
                      className={`relative rounded-md border p-3 transition-colors ${
                        isActive
                          ? "border-foreground/40 bg-accent"
                          : "border-border bg-background hover:border-foreground/25"
                      }`}
                    >
                      <button
                        type="button"
                        onClick={() => {
                          navigate(`/threads/${thread.id}`);
                          setIsHistoryOpen(false);
                        }}
                        className="w-full pr-8 text-left"
                      >
                        <p className="text-[11px] font-mono text-muted-foreground">{formatDateTime(thread.createdAt)}</p>
                        <p className="mt-1 text-xs font-medium text-foreground">{thread.firstLine}</p>
                        <p className="mt-2 text-[11px] font-mono text-muted-foreground">
                          FHIR: {thread.fhirGenerated ? "gerado" : "não"} | SNOMED: {thread.snomedComplete ? "completo" : "incompleto"}
                        </p>
                        <p className="text-[11px] font-mono text-muted-foreground">Duração: {formatDuration(thread.durationMs)}</p>
                      </button>

                      <button
                        type="button"
                        onClick={(event) => {
                          event.stopPropagation();
                          setActionsOpenThreadId((prev) => (prev === thread.id ? null : thread.id));
                        }}
                        className="absolute right-2 top-2 inline-flex h-7 w-7 items-center justify-center rounded-md text-muted-foreground hover:bg-accent hover:text-foreground"
                        aria-label="Ações da thread"
                      >
                        <MoreHorizontal className="h-4 w-4" />
                      </button>

                      {actionsOpenThreadId === thread.id ? (
                        <div
                          className="absolute right-2 top-10 z-20 min-w-[150px] rounded-md border border-border bg-background p-1 shadow-md"
                          onClick={(event) => event.stopPropagation()}
                        >
                          <button
                            type="button"
                            onClick={() => void toggleFavorite(thread.id, thread.isFavorite)}
                            className="flex w-full items-center gap-2 rounded-sm px-2 py-1.5 text-left text-xs text-foreground hover:bg-accent"
                          >
                            <Star className={`h-3.5 w-3.5 ${thread.isFavorite ? "fill-current" : ""}`} />
                            {thread.isFavorite ? "Remover dos favoritos" : "Favoritar"}
                          </button>
                          <button
                            type="button"
                            onClick={() => void removeThread(thread.id)}
                            className="flex w-full items-center gap-2 rounded-sm px-2 py-1.5 text-left text-xs text-status-error hover:bg-accent"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                            Excluir (Lixeira)
                          </button>
                        </div>
                      ) : null}
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      </aside>

      <aside
        className={`fixed right-0 top-0 z-[60] h-full w-[88%] max-w-[380px] border-l border-border bg-card transition-transform duration-300 sm:w-[360px] ${
          isNotificationsOpen ? "translate-x-0" : "translate-x-full"
        }`}
      >
        <div className="flex h-14 items-center justify-between border-b border-border px-4">
          <div className="inline-flex items-center gap-2">
            <Bell className="h-4 w-4 text-muted-foreground" />
            <p className="text-sm font-semibold tracking-tight">Notificações</p>
          </div>
          <button
            type="button"
            onClick={() => setIsNotificationsOpen(false)}
            className="inline-flex h-8 w-8 items-center justify-center rounded-md text-muted-foreground hover:bg-accent hover:text-foreground"
            aria-label="Fechar notificações"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="h-[calc(100%-56px)] overflow-y-auto p-4">
          {notifications.length === 0 ? (
            <p className="rounded-md border border-dashed border-border p-3 text-xs font-mono text-muted-foreground">
              Nenhuma notificação ainda.
            </p>
          ) : (
            <div className="space-y-2">
              {notifications.map((notification) => {
                const hasLocalThread = threads.some((thread) => thread.id === notification.threadId);
                const canNavigate = notification.kind === "success" || hasLocalThread;
                return (
                  <button
                    key={notification.id}
                    type="button"
                    onClick={() => {
                      if (!canNavigate) return;
                      navigate(`/threads/${notification.threadId}`);
                      setIsNotificationsOpen(false);
                    }}
                    disabled={!canNavigate}
                    className={`w-full rounded-md border border-border bg-background p-3 text-left ${
                      canNavigate
                        ? "hover:border-foreground/25"
                        : "cursor-not-allowed opacity-70"
                    }`}
                  >
                    <div className="flex items-start gap-2">
                      {notification.kind === "success" ? (
                        <CheckCircle2 className="mt-0.5 h-4 w-4 text-status-success" />
                      ) : (
                        <AlertTriangle className="mt-0.5 h-4 w-4 text-status-error" />
                      )}
                      <div className="min-w-0">
                        <p className="text-xs font-medium text-foreground">{notification.title}</p>
                        <p className="mt-1 text-[11px] font-mono text-muted-foreground">
                          {notification.description}
                        </p>
                        {!canNavigate ? (
                          <p className="mt-1 text-[10px] font-mono text-muted-foreground">
                            Thread indisponível no histórico local.
                          </p>
                        ) : null}
                        <p className="mt-2 text-[10px] font-mono text-muted-foreground">
                          {formatDateTime(notification.createdAt)}
                        </p>
                      </div>
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </div>
      </aside>
    </div>
  );
};

export default AppLayout;
