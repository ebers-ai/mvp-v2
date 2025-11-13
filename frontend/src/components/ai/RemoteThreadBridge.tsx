"use client";

import { useCallback, useEffect, useRef } from "react";
import { useSearchParams } from "next/navigation";
import { useCopilotChatInternal as useCopilotChat } from "@copilotkit/react-core";

type CopilotRole = "user" | "assistant" | "system";

interface CopilotMessage {
  id: string;
  role: CopilotRole;
  content: string;
}

interface LangGraphMessage {
  role?: string | null;
  type?: string | null;
  content?: unknown;
}

// Carrega mensagens de uma thread remota (backend FastAPI) e injeta no CopilotChat
export function RemoteThreadBridge({ userId }: { userId: string | null }) {
  const searchParams = useSearchParams();
  const threadId = searchParams.get("thread");
  const { setMessages } = useCopilotChat();
  const loadedForRef = useRef<string | null>(null);

  type SetMessagesPayload = Parameters<typeof setMessages>[0];
  const castMessages = useCallback(
    (messages: CopilotMessage[]): SetMessagesPayload => messages as SetMessagesPayload,
    []
  );

  const mapToCopilotMessages = (raw: LangGraphMessage[] | undefined): CopilotMessage[] => {
    if (!Array.isArray(raw)) {
      return [];
    }

    return raw
      .map((message) => {
        const roleSource = message.role ?? message.type ?? "";
        const roleLc = String(roleSource).toLowerCase();
        let role: CopilotRole | null = null;
        if (roleLc === "human" || roleLc === "user") role = "user";
        else if (roleLc === "ai" || roleLc === "assistant") role = "assistant";
        else if (roleLc === "system") role = "system";
        if (!role) return null;
        const content =
          typeof message.content === "string"
            ? message.content
            : JSON.stringify(message.content ?? "");
        return { id: crypto.randomUUID(), role, content } satisfies CopilotMessage;
      })
      .filter((item): item is CopilotMessage => item !== null);
  };

  useEffect(() => {
    if (!userId) return;

    // Sem thread: limpa mensagens e estado local
    if (!threadId) {
      setMessages(castMessages([]));
      loadedForRef.current = null;
      return;
    }

    // Evita rodar duas vezes em StrictMode quando já carregado para a mesma thread
    if (loadedForRef.current === threadId) return;

    // Limpa mensagens ao trocar de thread
    setMessages(castMessages([]));

    const abort = new AbortController();

    (async () => {
      // 1) Seed imediato via sessionStorage, se disponível
      try {
        const rawCache = sessionStorage.getItem(`th_thread_${threadId}`);
        if (rawCache) {
          const cached = JSON.parse(rawCache) as {
            thread?: { values?: { messages?: LangGraphMessage[] } };
            messages?: LangGraphMessage[];
          };
          const rawMessages = Array.isArray(cached?.thread?.values?.messages)
            ? cached.thread.values.messages
            : Array.isArray(cached?.messages)
            ? cached.messages
            : [];
          const mapped = mapToCopilotMessages(rawMessages);
          if (mapped.length) {
            setMessages(castMessages(mapped));
            loadedForRef.current = threadId;
          }
        }
      } catch {}

      try {
        const res = await fetch(`/api/threads/${threadId}`, {
          method: "GET",
          cache: "no-store",
          credentials: "include",
          signal: abort.signal,
        });
        if (!res.ok) return;
        const data = (await res.json()) as {
          thread?: { values?: { messages?: LangGraphMessage[] } };
        };
        const raw = Array.isArray(data?.thread?.values?.messages)
          ? data.thread.values.messages
          : [];

        // Mapear papéis do LangChain para CopilotKit
        const mapped = mapToCopilotMessages(raw);

        setMessages(castMessages(mapped));
        loadedForRef.current = threadId;

        // Atualiza cache de sessão para navegações seguintes
        try {
          sessionStorage.setItem(`th_thread_${threadId}`, JSON.stringify({ thread: data?.thread }));
        } catch {}
      } catch {
        // silencioso
      }
    })();

    return () => abort.abort();
  }, [castMessages, threadId, setMessages, userId]);

  return null;
}
