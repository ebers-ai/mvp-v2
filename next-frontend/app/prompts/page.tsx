"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowLeft, Check, CircleAlert, RefreshCw, Save, Search, ShieldCheck } from "lucide-react";

import { getCurrentUser, subscribeAuth, type AppUser } from "../../lib/auth";
import { fetchPrompt, listPrompts, PromptApiError, updatePrompt } from "../../lib/prompts";
import type { PromptTemplate } from "../../lib/types";

type ThemePreference = "system" | "dark" | "light";

const THEME_KEY = "ebers.next.theme.v1";

const serviceLabel = (service: string) => {
  if (service === "document_preparation") return "Document preparation";
  if (service === "ai_extraction") return "AI extraction";
  return service;
};

const applyStoredTheme = () => {
  if (typeof window === "undefined") return;
  const storedTheme = (window.localStorage.getItem(THEME_KEY) as ThemePreference | null) || "dark";
  const resolvedTheme =
    storedTheme === "system"
      ? window.matchMedia("(prefers-color-scheme: light)").matches
        ? "light"
        : "dark"
      : storedTheme;
  document.documentElement.dataset.theme = resolvedTheme;
  document.documentElement.dataset.themePreference = storedTheme;
};

const errorMessage = (error: unknown) => {
  if (error instanceof PromptApiError && error.details?.length) {
    return `${error.message}: ${error.details.join(" · ")}`;
  }
  if (error instanceof Error) return error.message;
  return "Falha ao carregar prompts.";
};

const ensureRequiredPlaceholders = (content: string, placeholders: string[]) => {
  const missing = placeholders.filter((placeholder) => !content.includes(placeholder));
  if (!missing.length) return { content, added: [] as string[] };
  const nextContent = `${content.trimEnd()}\n\n${missing.join("\n")}`.trimStart();
  return { content: nextContent, added: missing };
};

export default function PromptsPage() {
  const [authReady, setAuthReady] = useState(false);
  const [user, setUser] = useState<AppUser | null>(null);
  const [prompts, setPrompts] = useState<PromptTemplate[]>([]);
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  const [selectedPrompt, setSelectedPrompt] = useState<PromptTemplate | null>(null);
  const [canEdit, setCanEdit] = useState(false);
  const [draft, setDraft] = useState("");
  const [note, setNote] = useState("");
  const [isLoadingList, setIsLoadingList] = useState(true);
  const [isLoadingDetail, setIsLoadingDetail] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    applyStoredTheme();
    const syncAuth = () => {
      setUser(getCurrentUser());
      setAuthReady(true);
    };
    syncAuth();
    return subscribeAuth(syncAuth);
  }, []);

  const loadPromptList = useCallback(async () => {
    setIsLoadingList(true);
    setError(null);
    setStatusMessage(null);
    try {
      const payload = await listPrompts();
      setPrompts(payload.prompts);
      setCanEdit(payload.canEdit);
      setSelectedKey((current) => {
        if (current && payload.prompts.some((prompt) => prompt.key === current)) return current;
        return payload.prompts[0]?.key || null;
      });
    } catch (err) {
      setPrompts([]);
      setError(errorMessage(err));
    } finally {
      setIsLoadingList(false);
    }
  }, []);

  const loadPromptDetail = useCallback(async (key: string) => {
    setIsLoadingDetail(true);
    setError(null);
    setStatusMessage(null);
    try {
      const payload = await fetchPrompt(key);
      setSelectedPrompt(payload.prompt);
      setCanEdit(payload.canEdit);
      setDraft(payload.prompt.active_content);
      setNote("");
    } catch (err) {
      setSelectedPrompt(null);
      setError(errorMessage(err));
    } finally {
      setIsLoadingDetail(false);
    }
  }, []);

  useEffect(() => {
    if (!authReady || !user) {
      setIsLoadingList(false);
      return;
    }
    void loadPromptList();
  }, [authReady, loadPromptList, user]);

  useEffect(() => {
    if (selectedKey) void loadPromptDetail(selectedKey);
  }, [loadPromptDetail, selectedKey]);

  const groupedPrompts = useMemo(() => {
    return prompts.reduce<Record<string, PromptTemplate[]>>((groups, prompt) => {
      const service = prompt.service || "service";
      groups[service] = [...(groups[service] || []), prompt];
      return groups;
    }, {});
  }, [prompts]);

  const missingPlaceholders = useMemo(() => {
    if (!selectedPrompt) return [];
    return (selectedPrompt.required_placeholders || []).filter((placeholder) => !draft.includes(placeholder));
  }, [draft, selectedPrompt]);

  const isDirty = Boolean(selectedPrompt && draft !== selectedPrompt.active_content);
  const canConfirm = canEdit && isDirty && !isSaving && Boolean(draft.trim() || selectedPrompt?.required_placeholders?.length);

  useEffect(() => {
    setStatusMessage(null);
  }, [draft, selectedKey]);

  const updateLocalPrompt = (updated: PromptTemplate, addedPlaceholders: string[] = []) => {
    setSelectedPrompt(updated);
    setDraft(updated.active_content);
    setNote("");
    setPrompts((current) => current.map((prompt) => (prompt.key === updated.key ? { ...prompt, ...updated } : prompt)));
    const suffix = addedPlaceholders.length ? ` Placeholders preservados: ${addedPlaceholders.join(", ")}.` : "";
    setStatusMessage(`Prompt confirmado. A próxima execução da pipeline usará esta versão em ${serviceLabel(updated.service)}.${suffix}`);
  };

  const handleSave = async () => {
    if (!selectedPrompt || !canConfirm) return;
    setIsSaving(true);
    setError(null);
    try {
      const safeDraft = ensureRequiredPlaceholders(draft, selectedPrompt.required_placeholders || []);
      const updated = await updatePrompt(selectedPrompt.key, safeDraft.content, note);
      updateLocalPrompt(updated, safeDraft.added);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setIsSaving(false);
    }
  };

  if (!authReady || isLoadingList) {
    return (
      <main className="prompt-page">
        <section className="dashboard-page-empty">
          <img src="/img/icon.png" alt="Ebers" />
          <strong>Carregando prompts</strong>
        </section>
      </main>
    );
  }

  if (!user) {
    return (
      <main className="prompt-page">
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
    <main className="prompt-page">
      <header className="dashboard-page-header prompt-page-header">
        <Link className="button small" href="/">
          <ArrowLeft size={14} />
          Conversas
        </Link>
        <div>
          <span className="mono-label">Ebers</span>
          <h1>Prompts</h1>
          <p>{canEdit ? "Editor dos prompts ativos." : "Visualização dos prompts ativos."}</p>
        </div>
        <button className="button small" onClick={() => void loadPromptList()} type="button">
          <RefreshCw size={14} />
          Atualizar
        </button>
      </header>

      {error ? <div className="error dashboard-page-error">{error}</div> : null}
      {statusMessage ? <div className="prompt-status-notice">{statusMessage}</div> : null}

      <section className="prompt-workspace">
        <aside className="prompt-catalog" aria-label="Catalogo de prompts">
          <div className="prompt-catalog-search">
            <Search size={14} />
            <span>{prompts.length} prompts</span>
          </div>
          {Object.entries(groupedPrompts).map(([service, items]) => (
            <div className="prompt-group" key={service}>
              <div className="prompt-group-label">{serviceLabel(service)}</div>
              <div className="prompt-list">
                {items.map((prompt) => (
                  <button
                    className={`prompt-list-item ${selectedKey === prompt.key ? "active" : ""}`}
                    key={prompt.key}
                    onClick={() => setSelectedKey(prompt.key)}
                    type="button"
                  >
                    <span>{prompt.label}</span>
                    <small>{prompt.key}</small>
                  </button>
                ))}
              </div>
            </div>
          ))}
        </aside>

        <div className="prompt-editor-area single">
          {isLoadingDetail ? (
            <section className="prompt-panel prompt-center-panel">
              <RefreshCw size={18} />
              <strong>Carregando versão ativa</strong>
            </section>
          ) : selectedPrompt ? (
            <section className="prompt-panel prompt-editor-panel">
              <div className="prompt-editor-heading">
                <div>
                  <span className="mono-label">{selectedPrompt.key}</span>
                  <h2>{selectedPrompt.label}</h2>
                  <p>{selectedPrompt.description}</p>
                </div>
                <span className={`prompt-role-pill ${canEdit ? "editor" : ""}`}>
                  <ShieldCheck size={14} />
                  {canEdit ? "staff editor" : "somente leitura"}
                </span>
              </div>

              <div className="prompt-placeholder-row">
                {(selectedPrompt.required_placeholders || []).length ? (
                  selectedPrompt.required_placeholders.map((placeholder) => {
                    const isPresent = !missingPlaceholders.includes(placeholder);
                    return (
                      <span className={`prompt-placeholder ${isPresent ? "ok" : "missing"}`} key={placeholder}>
                        {isPresent ? <Check size={13} /> : <CircleAlert size={13} />}
                        {placeholder}
                      </span>
                    );
                  })
                ) : (
                  <span className="prompt-placeholder ok">
                    <Check size={13} />
                    sem placeholders
                  </span>
                )}
              </div>

              <textarea
                className="prompt-editor-textarea"
                onChange={(event) => setDraft(event.target.value)}
                readOnly={!canEdit}
                spellCheck={false}
                value={draft}
              />

              {canEdit ? (
                <div className="prompt-save-row">
                  <input
                    onChange={(event) => setNote(event.target.value)}
                    placeholder="Nota da versão"
                    value={note}
                  />
                  <button className="button primary" disabled={!canConfirm} onClick={() => void handleSave()} type="button">
                    <Save size={14} />
                    {isSaving ? "Confirmando..." : "Confirmar prompt"}
                  </button>
                </div>
              ) : null}
            </section>
          ) : (
            <section className="prompt-panel prompt-center-panel">
              <img src="/img/icon.png" alt="Ebers" />
              <strong>Nenhum prompt disponível</strong>
            </section>
          )}
        </div>
      </section>
    </main>
  );
}
