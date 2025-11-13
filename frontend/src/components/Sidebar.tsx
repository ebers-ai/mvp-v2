"use client";

import { useState, useEffect, useCallback } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Menu, X, MessageSquare, Plus, Clock } from "lucide-react";

interface Thread {
  thread_id: string;
  metadata: { step?: number };
  // Campos de resumo (quando summary=1)
  message_count?: number;
  last_preview?: string | null;
  // Compatibilidade com resposta antiga (sem summary)
  values?: {
    messages: Array<{
      type: string;
      role: string;
      content: string;
    }>;
  };
}

export function Sidebar({ userId }: { userId: string }) {
  const router = useRouter();
  const [isOpen, setIsOpen] = useState(true);
  const [threads, setThreads] = useState<Thread[]>([]);
  const [isLoadingThreads, setIsLoadingThreads] = useState(false);

  // Persiste estado da sidebar no localStorage
  useEffect(() => {
    const saved = localStorage.getItem("sidebar-open");
    if (saved !== null) {
      setIsOpen(saved === "true");
    }

    // Listener para sincronizar entre abas
    const onStorage = (e: StorageEvent) => {
      if (e.key === "sidebar-open" && e.newValue !== null) {
        setIsOpen(e.newValue === "true");
      }
    };
    window.addEventListener("storage", onStorage);
    return () => window.removeEventListener("storage", onStorage);
  }, []);

  useEffect(() => {
    localStorage.setItem("sidebar-open", String(isOpen));
    // Notifica outros componentes na mesma aba
    window.dispatchEvent(new Event("sidebar-state-changed"));
  }, [isOpen]);

  // Carrega threads do backend
  const fetchThreads = useCallback(async (): Promise<Thread[] | undefined> => {
    if (!userId) return;
    const res = await fetch(`/api/threads?limit=3`, {
      method: "GET",
      // cache control leve definido pelo Next API
      credentials: "include",
    });
    if (!res.ok) {
      throw new Error(`HTTP ${res.status}`);
    }
    const data = await res.json();
    return Array.isArray(data?.threads) ? data.threads : [];
  }, [userId]);

  useEffect(() => {
    if (!isOpen || !userId) return;

    let active = true;
    setIsLoadingThreads(true);

    // Mostra imediatamente um cache recente da History (se existir)
    try {
      const raw = sessionStorage.getItem("th_threads_summary");
      if (raw) {
        const parsed = JSON.parse(raw) as { ts?: number; threads?: Thread[] };
        if (parsed && Array.isArray(parsed.threads)) {
          const fresh = typeof parsed.ts === "number" ? Date.now() - parsed.ts < 15000 : false;
          if (fresh && active) {
            setThreads(parsed.threads.slice(0, 3));
            setIsLoadingThreads(false);
          }
        }
      }
    } catch {}

    fetchThreads()
      .then((items) => {
        if (active && items) {
          setThreads(items);
        }
      })
      .catch((err) => {
        if (active) {
          console.error("Erro ao carregar threads:", err);
        }
      })
      .finally(() => {
        if (active) {
          setIsLoadingThreads(false);
        }
      });

    return () => {
      active = false;
    };
  }, [isOpen, userId, fetchThreads]);

  // Fecha sidebar ao pressionar ESC
  useEffect(() => {
    const handleEsc = (e: KeyboardEvent) => {
      if (e.key === "Escape" && isOpen) {
        setIsOpen(false);
      }
    };
    window.addEventListener("keydown", handleEsc);
    return () => window.removeEventListener("keydown", handleEsc);
  }, [isOpen]);

  return (
    <>
      {/* Botão hambúrguer mobile */}
      <button
        onClick={() => setIsOpen(!isOpen)}
        className="md:hidden fixed top-4 left-4 z-50 p-2 bg-slate-800 text-slate-200 rounded-lg shadow-lg border border-slate-700 hover:bg-slate-700 transition-colors"
        aria-label={isOpen ? "Fechar sidebar" : "Abrir sidebar"}
      >
        {isOpen ? <X size={20} /> : <Menu size={20} />}
      </button>

      {/* Overlay mobile */}
      {isOpen && (
        <div
          onClick={() => setIsOpen(false)}
          className="md:hidden fixed inset-0 bg-black/50 z-30 backdrop-blur-sm"
          aria-hidden="true"
        />
      )}

      {/* Sidebar */}
      <aside
        className={`
          fixed md:relative inset-y-0 left-0 z-40
          w-64 bg-slate-900/95 border-r border-slate-700/50
          transform transition-transform duration-300 ease-in-out
          ${isOpen ? "translate-x-0" : "-translate-x-full md:-translate-x-0 md:w-0 md:border-0"}
          flex flex-col
        `}
      >
        <div className={`${isOpen ? "p-4" : "hidden"} flex flex-col h-full`}>
          {/* Header */}
          <div className="flex items-center justify-between mb-6">
            <div>
              <h2 
                className="text-xl font-bold text-slate-100 uppercase tracking-wide"
                style={{ fontFamily: "var(--font-condensed)" }}
              >
                TopHawks
              </h2>
              <p className="text-xs text-slate-400 uppercase tracking-wider">Sistema de IA</p>
            </div>
            <button
              onClick={() => setIsOpen(false)}
              className="p-1 hover:bg-slate-800 rounded transition-colors"
              aria-label="Fechar sidebar"
            >
              <X size={18} className="text-slate-400" />
            </button>
          </div>

          {/* Navegação principal */}
          <nav className="mb-4 space-y-1">
            <Link
              href="/chat"
              className="flex items-center gap-2 px-3 py-2 rounded-lg text-slate-300 hover:bg-slate-800 hover:text-slate-100 transition-colors"
            >
              <MessageSquare size={16} />
              <span className="text-sm">Console de Operações</span>
            </Link>
            <Link
              href="/history"
              className="flex items-center gap-2 px-3 py-2 rounded-lg text-slate-300 hover:bg-slate-800 hover:text-slate-100 transition-colors"
            >
              <Clock size={16} />
              <span className="text-sm">Histórico de Threads</span>
            </Link>
          </nav>

          {/* Seleção de Modelo foi movida para o header do chat (popover) */}

          {/* Ferramentas movidas para o input do chat (toggle Tavily) */}

          {/* Nova Conversa */}
          <button
            onClick={async () => {
              try {
                const res = await fetch("/api/threads", {
                  method: "POST",
                  credentials: "include",
                });
                if (!res.ok) throw new Error('Falha ao criar thread');
                const data = await res.json();
                const id = data?.thread?.thread_id;
                if (id) {
                  router.push(`/chat?thread=${id}`);
                  // Atualiza histórico após pequena espera
                  setTimeout(async () => {
                    try {
                      const items = await fetchThreads();
                      if (items) {
                        setThreads(items);
                      }
                    } catch (err) {
                      console.error("Erro ao atualizar threads:", err);
                    }
                  }, 300);
                }
              } catch (e) {
                console.error(e);
              }
            }}
            className="flex items-center gap-2 px-4 py-3 mb-6 bg-cyan-600 hover:bg-cyan-700 text-white rounded-lg transition-colors font-medium w-full text-left"
          >
            <Plus size={18} />
            Nova Conversa
          </button>

          {/* Divisor sutil para respiro visual */}
          <div className="px-3">
            <div className="h-px bg-slate-700/50 mb-4" />
          </div>

          {/* Histórico de Threads */}
          <div className="flex-1 overflow-y-auto">
            <div className="flex items-center justify-between mb-2 px-3">
              <div className="text-[10px] uppercase tracking-[0.3em] text-cyan-200/50">
                Histórico
              </div>
              <Link
                href="/history"
                className="text-[10px] text-cyan-300/80 hover:text-cyan-200 underline underline-offset-2"
              >
                ver tudo
              </Link>
            </div>
            
            {isLoadingThreads ? (
              <div className="px-3 py-2 text-xs text-slate-500">
                Carregando threads...
              </div>
            ) : threads.length === 0 ? (
              <div className="px-3 py-2 text-xs text-slate-500">
                Nenhuma conversa ainda
              </div>
            ) : (
              <div className="space-y-1">
                {threads.slice(0, 3).map((thread) => {
                  const preview =
                    (thread.last_preview && thread.last_preview.slice(0, 50)) ||
                    (thread.values?.messages?.[thread.values.messages.length - 1]?.content?.slice(0, 50)) ||
                    "Sem mensagens";
                  
                  return (
                    <button
                      key={thread.thread_id}
                      onClick={async () => {
                        try {
                          const res = await fetch(`/api/threads/${thread.thread_id}`, { credentials: "include" });
                          if (res.ok) {
                            const data = await res.json();
                            try {
                              sessionStorage.setItem(`th_thread_${thread.thread_id}`, JSON.stringify({ thread: data?.thread }));
                            } catch {}
                          }
                        } catch {}
                        router.push(`/chat?thread=${thread.thread_id}`);
                      }}
                      className="w-full text-left px-3 py-2 rounded-lg hover:bg-slate-800/50 transition-colors group"
                    >
                      <div className="flex items-start gap-2">
                        <Clock size={14} className="text-slate-500 mt-0.5 flex-shrink-0" />
                        <div className="flex-1 min-w-0">
                          <div className="text-xs text-slate-300 truncate">
                            {preview}
                          </div>
                          <div className="text-[10px] text-slate-500 mt-1">
                            {(thread.message_count ?? thread.values?.messages?.length ?? 0)} msgs
                          </div>
                        </div>
                      </div>
                    </button>
                  );
                })}
              </div>
            )}
          </div>

          {/* Footer */}
          <div className="pt-4 border-t border-slate-700/50">
            <p className="text-xs text-slate-500">
              Versão 0.2.0
            </p>
          </div>
        </div>

        {/* Toggle button desktop */}
        {!isOpen && (
          <button
            onClick={() => setIsOpen(true)}
            className="hidden md:block absolute top-4 -right-10 p-2 bg-slate-800 text-slate-300 rounded-r-lg border border-l-0 border-slate-700 hover:bg-slate-700 transition-colors"
            aria-label="Abrir sidebar"
          >
            <Menu size={18} />
          </button>
        )}
      </aside>
    </>
  );
}
