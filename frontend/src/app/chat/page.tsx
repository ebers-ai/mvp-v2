"use client";

import { useState, useEffect, Suspense, useRef } from "react";
import { useSearchParams } from "next/navigation";
import { useRenderToolCall, useCoAgent, useCopilotReadable } from "@copilotkit/react-core";
import { CopilotChat } from "@copilotkit/react-ui";
import { Sidebar } from "@/components/Sidebar";
import { RemoteThreadBridge } from "@/components/ai/RemoteThreadBridge";
import { ChatInput } from "@/components/ai/ChatInput";
import { ScrollToBottomButton } from "@/components/ai/ScrollToBottomButton";
import { langgraphBaseUrl } from "@/lib/config";
import { CopilotKitProvider } from "@/components/CopilotKitProvider";
import { ClerkLoaded, SignedIn, SignedOut, useUser } from "@clerk/nextjs";

interface Model {
  id: string;
  label: string;
  input_cost: number | null;
  output_cost: number | null;
}

type UserSettings = {
  model: string;
  useTavily: boolean;
};

type AgentState = {
  selected_model?: string;
  tavily_enabled?: boolean;
  user_id?: string;
};

interface TavilyResultItem {
  url?: string;
  title?: string;
  name?: string;
  content?: string;
}

const DEFAULT_SETTINGS: UserSettings = {
  model: "google/gemini-2.5-flash",
  useTavily: true,
};

const parseSettingsFromStorage = (raw: string | null): Partial<UserSettings> | null => {
  if (!raw) return null;
  try {
    const parsed = JSON.parse(raw) as Partial<UserSettings>;
    const result: Partial<UserSettings> = {};
    if (typeof parsed.model === "string") {
      result.model = parsed.model;
    }
    if (typeof parsed.useTavily === "boolean") {
      result.useTavily = parsed.useTavily;
    }
    return result;
  } catch {
    return null;
  }
};

const parseTavilyResults = (raw: unknown): TavilyResultItem[] => {
  const normalize = (item: unknown): TavilyResultItem | null => {
    if (typeof item !== "object" || item === null) {
      return null;
    }
    const value = item as Record<string, unknown>;
    const url = typeof value.url === "string" ? value.url : undefined;
    const title = typeof value.title === "string" ? value.title : undefined;
    const name = typeof value.name === "string" ? value.name : undefined;
    const content = typeof value.content === "string" ? value.content : undefined;
    if (!url && !title && !name && !content) {
      return null;
    }
    return { url, title, name, content };
  };

  if (typeof raw === "string") {
    try {
      return parseTavilyResults(JSON.parse(raw));
    } catch {
      return [];
    }
  }

  if (Array.isArray(raw)) {
    return raw.map(normalize).filter((item): item is TavilyResultItem => item !== null);
  }

  if (typeof raw === "object" && raw !== null) {
    const value = raw as { results?: unknown };
    if (Array.isArray(value.results)) {
      return value.results.map(normalize).filter((item): item is TavilyResultItem => item !== null);
    }
  }

  return [];
};

function ChatContent() {
  const searchParams = useSearchParams();
  const threadId = searchParams.get("thread");
  const { user } = useUser();
  const userId = user?.id;
  const safeUserId = userId ?? "__pending__";
  
  const [currentSettings, setCurrentSettings] = useState<UserSettings>(DEFAULT_SETTINGS);

  // Load settings from localStorage and subscribe to changes (from Sidebar)
  useEffect(() => {
    const applyStoredSettings = (raw: string | null) => {
      const parsed = parseSettingsFromStorage(raw);
      if (parsed) {
        setCurrentSettings((prev) => ({ ...prev, ...parsed }));
      }
    };

    try {
      applyStoredSettings(localStorage.getItem("th_settings"));
    } catch {
      // noop
    }

    const onStorage = (event: StorageEvent) => {
      if (event.key === "th_settings") {
        applyStoredSettings(event.newValue);
      }
    };

    const onLocal: EventListener = () => {
      try {
        applyStoredSettings(localStorage.getItem("th_settings"));
      } catch {
        // noop
      }
    };

    window.addEventListener("storage", onStorage);
    window.addEventListener("th_settings_updated", onLocal);
    return () => {
      window.removeEventListener("storage", onStorage);
      window.removeEventListener("th_settings_updated", onLocal);
    };
  }, []);

  // Configura estado inicial do agente com as settings atuais e mantém em sincronia
  const coagent = useCoAgent({
    name: "tophawks-agent",
    initialState: {
      selected_model: currentSettings.model,
      tavily_enabled: currentSettings.useTavily,
      user_id: safeUserId,
    },
    config: {
      configurable: {
        model_name: currentSettings.model,
        use_tavily: currentSettings.useTavily,
        user_id: safeUserId,
      },
    },
  });

  // Sempre que usuário trocar modelo/toggle, sincroniza no shared state do coagent
  const lastAppliedAgentState = useRef<{ model: string; tavily: boolean; userId?: string } | null>(null);
  useEffect(() => {
    if (!userId) return;
    const prev = lastAppliedAgentState.current;
    const next = { model: currentSettings.model, tavily: currentSettings.useTavily, userId };
    if (prev && prev.model === next.model && prev.tavily === next.tavily && prev.userId === next.userId) {
      return;
    }
    try {
      coagent.setState((prevState?: AgentState) => ({
        ...(prevState ?? {}),
        selected_model: next.model,
        tavily_enabled: next.tavily,
        user_id: next.userId,
      }));
      lastAppliedAgentState.current = next;
    } catch {}
  }, [currentSettings.model, currentSettings.useTavily, userId]);

  // Publica o modelo/toggle atuais no contexto CopilotKit para o backend
  // O backend lê `copilotkit.context` ou `ag-ui.context` para decidir o modelo/ferramentas
  useCopilotReadable(
    {
      description: "Current model and tool settings",
      value: JSON.stringify({ model: currentSettings.model, use_tavily: currentSettings.useTavily, user_id: userId }),
    },
    [currentSettings.model, currentSettings.useTavily, userId]
  );

  // Load models for displaying label and cost in the header
  const [models, setModels] = useState<Model[]>([]);
  useEffect(() => {
    let active = true;

    (async () => {
      try {
        const response = await fetch("/api/models");
        if (!response.ok) {
          return;
        }
        const data = (await response.json()) as { models?: Model[] };
        if (!active) return;
        setModels(Array.isArray(data.models) ? data.models : []);
      } catch {
        // noop
      }
    })();

    return () => {
      active = false;
    };
  }, []);

  // Persist settings utility (model/tavily)
  const persistSettings = (next: Partial<UserSettings>) => {
    try {
      const stored = parseSettingsFromStorage(localStorage.getItem("th_settings")) ?? {};
      const merged: UserSettings = {
        model: typeof next.model === "string" ? next.model : stored.model ?? currentSettings.model,
        useTavily:
          typeof next.useTavily === "boolean"
            ? next.useTavily
            : stored.useTavily ?? currentSettings.useTavily,
      };
      localStorage.setItem("th_settings", JSON.stringify(merged));
      // Atualiza imediatamente o estado local para refletir no header
      setCurrentSettings(merged);
      // Notifica outras partes (Sidebar/ChatInput)
      setTimeout(() => window.dispatchEvent(new Event("th_settings_updated")), 0);
    } catch {}
  };

  // Popover de seleção de modelo
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [isDesktop, setIsDesktop] = useState(true);
  const scrollContainerRef = useRef<HTMLDivElement | null>(null);
  const modelBtnRef = useRef<HTMLButtonElement | null>(null);
  const modelPopRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const readSidebarState = (): boolean => {
      try {
        const raw = localStorage.getItem("sidebar-open");
        if (raw === null) return true;
        return raw === "true";
      } catch {
        return true;
      }
    };

    const updateSidebar = () => {
      setSidebarOpen(readSidebarState());
    };

    updateSidebar();

    const onSidebarEvent: EventListener = () => {
      updateSidebar();
    };

    const onSidebarStorage = (event: StorageEvent) => {
      if (event.key === "sidebar-open") {
        updateSidebar();
      }
    };

    window.addEventListener("sidebar-state-changed", onSidebarEvent);
    window.addEventListener("storage", onSidebarStorage);

    return () => {
      window.removeEventListener("sidebar-state-changed", onSidebarEvent);
      window.removeEventListener("storage", onSidebarStorage);
    };
  }, []);

  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
      return;
    }

    const query = window.matchMedia("(min-width: 1024px)");
    const updateDesktopFlag = () => setIsDesktop(query.matches);

    updateDesktopFlag();
    query.addEventListener("change", updateDesktopFlag);

    return () => {
      query.removeEventListener("change", updateDesktopFlag);
    };
  }, []);
  useEffect(() => {
    const onDocClick = (e: MouseEvent) => {
      const target = e.target as Node | null;
      if (!target) return;
      if (modelBtnRef.current?.contains(target)) return;
      if (modelPopRef.current?.contains(target)) return;
      setShowModelPicker(false);
    };
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, []);

  const [showModelPicker, setShowModelPicker] = useState(false);

  // Backend health check to show a friendly banner if offline
  const [backendError, setBackendError] = useState<string | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    const url = `${langgraphBaseUrl.replace(/\/$/, "")}/health`;
    fetch(url, { signal: controller.signal })
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then(() => setBackendError(null))
      .catch(() => setBackendError(`Backend offline ou inacessível em ${url}`));
    return () => controller.abort();
  }, []);
  // FRD-03: Renderiza chamada de ferramenta Tavily no frontend (sem duplicar mensagens padrão)
  useRenderToolCall({
    name: "tavily_search",
    render: ({ result, status }) => {
      if (status === "executing") {
        return (
          <div className="p-4 bg-blue-50 rounded-lg border border-blue-200">
            <div className="flex items-center gap-2">
              <div className="animate-spin h-4 w-4 border-2 border-blue-600 border-t-transparent rounded-full" />
              <p className="text-sm text-blue-700 font-medium">Buscando na web...</p>
            </div>
          </div>
        );
      }

      if (status === "complete" && result) {
        try {
          const items = parseTavilyResults(result);

          if (items.length === 0) {
            return (
              <div className="p-4 bg-gray-50 rounded-lg border border-gray-200">
                <p className="text-sm text-gray-600">Nenhum resultado encontrado.</p>
              </div>
            );
          }

          return (
            <div className="space-y-3 my-4">
              <div className="flex items-center gap-2 text-sm font-semibold text-gray-700 mb-3">
                <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />
                </svg>
                Resultados da Busca ({items.length})
              </div>
              {items.map((item, index) => (
                <div key={index} className="p-4 bg-white border border-gray-200 rounded-lg shadow-sm hover:shadow-md transition-shadow">
                  <a 
                    href={item.url} 
                    target="_blank" 
                    rel="noopener noreferrer"
                    className="font-medium text-blue-600 hover:text-blue-800 hover:underline line-clamp-2"
                  >
                    {item.title || item.name || "Sem título"}
                  </a>
                  {item.content && (
                    <p className="mt-2 text-sm text-gray-600 line-clamp-3">
                      {item.content}
                    </p>
                  )}
                  {item.url && (
                    <p className="mt-2 text-xs text-gray-400 truncate">
                      {item.url}
                    </p>
                  )}
                </div>
              ))}
            </div>
          );
        } catch (error) {
          console.error("Error parsing Tavily results:", error);
          return (
            <div className="p-4 bg-red-50 rounded-lg border border-red-200">
              <p className="text-sm text-red-600">Erro ao processar resultados da busca.</p>
            </div>
          );
        }
      }

      return <></>;
    },
  });

  if (!userId) {
    return (
      <div className="flex-1 flex min-h-screen items-center justify-center bg-gradient-to-br from-[#0d1426] via-[#0d1b2a] to-[#09111e] text-slate-300">
        Carregando dados do usuário...
      </div>
    );
  }

  return (
    <>
      <Sidebar userId={userId} />
      <div className="flex-1 flex flex-col backdrop-blur-sm min-h-0">
        {/* Top status bar (modelo, web, custo) */}
        <div className="sticky top-0 z-30 w-full border-b border-slate-800 bg-gradient-to-r from-[#0b1424] via-[#0c1b2b] to-[#09111e] px-4 py-2 flex items-center gap-3 relative">
          <div className="text-[10px] uppercase tracking-[0.35em] text-cyan-200/70">Modelo:</div>
          <button
            ref={modelBtnRef}
            onClick={() => setShowModelPicker((v) => !v)}
            className="px-2 py-1 rounded-md bg-white/5 text-xs text-slate-200 border border-white/10 hover:border-cyan-400/40 hover:bg-white/10 transition-colors inline-flex items-center gap-1"
            aria-expanded={showModelPicker}
            aria-haspopup="listbox"
          >
            <span className="truncate max-w-[200px]">
              {models.find((m) => m.id === currentSettings.model)?.label || currentSettings.model}
            </span>
            <svg className={`w-3 h-3 transition-transform ${showModelPicker ? "rotate-180" : "rotate-0"}`} viewBox="0 0 20 20" fill="currentColor" aria-hidden>
              <path fillRule="evenodd" d="M5.23 7.21a.75.75 0 011.06.02L10 10.94l3.71-3.71a.75.75 0 111.06 1.06l-4.24 4.24a.75.75 0 01-1.06 0L5.21 8.29a.75.75 0 01.02-1.08z" clipRule="evenodd" />
            </svg>
          </button>
          {showModelPicker && (
            <div
              ref={modelPopRef}
              className="absolute left-4 top-full mt-2 w-[540px] max-w-[90vw] rounded-lg border border-white/10 bg-slate-900/95 shadow-xl backdrop-blur p-3"
              role="listbox"
            >
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 max-h-[60vh] overflow-y-auto">
                {models.map((m) => {
                  const active = m.id === currentSettings.model;
                  return (
                    <button
                      key={m.id}
                      onClick={() => {
                        persistSettings({ model: m.id });
                        setShowModelPicker(false);
                      }}
                      className={`text-left rounded-md border px-3 py-2 transition-colors ${
                        active
                          ? "border-cyan-400/50 bg-cyan-600/15 text-cyan-100"
                          : "border-white/10 bg-white/5 text-slate-200 hover:border-cyan-400/40 hover:bg-white/10"
                      }`}
                      role="option"
                      aria-selected={active}
                    >
                      <div className="text-xs font-semibold uppercase tracking-wide">{m.label}</div>
                      {m.input_cost != null && m.output_cost != null && (
                        <div className="mt-0.5 text-[10px] text-slate-400">custo in/out ${m.input_cost.toFixed(2)} / ${m.output_cost.toFixed(2)}</div>
                      )}
                      <div className="mt-1 text-[10px] text-slate-500">id: {m.id}</div>
                    </button>
                  );
                })}
              </div>
            </div>
          )}
          <div className="ml-4 text-[10px] uppercase tracking-[0.35em] text-cyan-200/70">Busca Web:</div>
          <div className={`px-2 py-1 rounded-md text-xs ${currentSettings.useTavily ? "bg-cyan-600/30 text-cyan-200" : "bg-slate-700/50 text-slate-300"}`}>
            {currentSettings.useTavily ? "Ativa" : "Inativa"}
          </div>
          <div className="ml-auto text-xs text-slate-300">
            {(() => {
              const m = models.find((x) => x.id === currentSettings.model);
              if (!m || m.input_cost == null || m.output_cost == null) return null;
              return `Custo: $${m.input_cost.toFixed(2)} / $${m.output_cost.toFixed(2)} (in/out por 1M tokens)`;
            })()}
          </div>
        </div>
        {backendError && (
          <div className="sticky top-[40px] z-20 w-full bg-red-600/15 border-b border-red-600/30 text-red-200 text-xs px-4 py-2">
            {backendError}. Verifique se o servidor FastAPI está rodando.
          </div>
        )}
        <div className="relative flex-1 min-h-0 flex flex-col">
          <main ref={scrollContainerRef} className="flex-1 overflow-y-auto pb-44">
            <CopilotChat
              key={threadId || "default"}
              instructions="Você é um assistente IA da TopHawks. Responda sempre em português de forma clara e útil. Quando solicitado, use a ferramenta de busca web para encontrar informações atualizadas."
              labels={{
                title: "Agente TopHawks",
                initial: "Olá! Sou o Agente TopHawks. Como posso ajudar você hoje?",
                placeholder: "Digite sua mensagem...",
              }}
              className="h-full"
              Input={ChatInput}
            />
            <RemoteThreadBridge userId={userId} />
          </main>
          <ScrollToBottomButton 
            scrollContainerRef={scrollContainerRef}
            sidebarOpen={sidebarOpen}
            isDesktop={isDesktop}
          />
        </div>
      </div>
    </>
  );
}

export default function ChatPage() {
  return (
    <>
      <ClerkLoaded>
        <SignedIn>
          <CopilotKitProvider>
            <Suspense
              fallback={
                <div className="flex h-screen items-center justify-center">
                  <div className="text-slate-400">Carregando chat...</div>
                </div>
              }
            >
              <ChatContent />
            </Suspense>
          </CopilotKitProvider>
        </SignedIn>
        <SignedOut>
          <div className="flex h-screen items-center justify-center text-slate-300">
            Sessão expirada. Faça login novamente.
          </div>
        </SignedOut>
      </ClerkLoaded>
    </>
  );
}
