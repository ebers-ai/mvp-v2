"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import type { InputProps } from "@copilotkit/react-ui";
import { ChevronRight } from "lucide-react";

export function ChatInput({ inProgress, onSend, isVisible = true, onStop, onUpload, hideStopButton }: InputProps) {
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const [useTavily, setUseTavily] = useState<boolean>(true);
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [isDesktop, setIsDesktop] = useState(true);
  const [mounted, setMounted] = useState(false);
  const taRef = useRef<HTMLTextAreaElement | null>(null);

  useEffect(() => {
    setMounted(true);
  }, []);

  // Detecta se é desktop (md breakpoint = 768px)
  useEffect(() => {
    const checkIsDesktop = () => {
      setIsDesktop(window.innerWidth >= 768);
    };
    
    checkIsDesktop();
    window.addEventListener('resize', checkIsDesktop);
    return () => window.removeEventListener('resize', checkIsDesktop);
  }, []);

  const canSend = value.trim().length > 0 && !busy && !inProgress;

  useEffect(() => {
    const ta = taRef.current;
    if (!ta) return;
    ta.style.height = "0px";
    ta.style.height = Math.min(140, ta.scrollHeight) + "px";
  }, [value]);

  const handleSend = useCallback(async () => {
    if (!canSend) return;
    setBusy(true);
    const text = value.trim();
    // Limpa imediatamente o campo para não permanecer durante o processamento
    setValue("");
    try {
      await onSend(text);
    } finally {
      setBusy(false);
    }
  }, [canSend, onSend, value]);

  // Carrega e persiste configurações (useTavily) no localStorage
  useEffect(() => {
    try {
      const raw = localStorage.getItem("th_settings");
      if (raw) {
        const parsed = JSON.parse(raw);
        if (typeof parsed?.useTavily === "boolean") setUseTavily(parsed.useTavily);
      }
    } catch {}
  }, []);

  // Sincroniza estado da sidebar
  useEffect(() => {
    const updateSidebarState = () => {
      const saved = localStorage.getItem("sidebar-open");
      if (saved !== null) {
        setSidebarOpen(saved === "true");
      }
    };

    updateSidebarState();

    const onStorage = (e: StorageEvent) => {
      if (e.key === "sidebar-open" && e.newValue !== null) {
        setSidebarOpen(e.newValue === "true");
      }
    };

    window.addEventListener("storage", onStorage);
    window.addEventListener("sidebar-state-changed", updateSidebarState);
    return () => {
      window.removeEventListener("storage", onStorage);
      window.removeEventListener("sidebar-state-changed", updateSidebarState);
    };
  }, []);

  const persistSettings = useCallback((next: { useTavily?: boolean }) => {
    try {
      const raw = localStorage.getItem("th_settings");
      const prev = raw ? JSON.parse(raw) : {};
      const merged = { model: prev.model || "google/gemini-2.5-flash", useTavily: next.useTavily ?? prev.useTavily ?? true };
      localStorage.setItem("th_settings", JSON.stringify(merged));
      // Notifica outras abas/partes da UI (Sidebar/Chat page)
      setTimeout(() => window.dispatchEvent(new Event("th_settings_updated")), 0);
    } catch {}
  }, []);

  if (!isVisible || !mounted) return null;

  const inputContent = (
    <div 
      className="cockpit fixed bottom-0 right-0 z-50 border-t border-white/15 bg-slate-950/90 backdrop-blur supports-[backdrop-filter]:bg-slate-950/80 transition-all duration-300"
      style={{ left: isDesktop && sidebarOpen ? '256px' : '0' }}
    >
      <div className="mx-auto flex w-full max-w-3xl items-end gap-2 px-4 py-4">
        <div className="flex-1">
          <div className={`relative overflow-hidden rounded-lg border ${inProgress || busy ? "border-cyan-400/40" : "border-white/20"} bg-slate-900/70 shadow-sm transition-all focus-within:border-cyan-400/50 focus-within:shadow-md focus-within:shadow-cyan-500/10`}>
            <textarea
              ref={taRef}
              value={value}
              onChange={(e) => setValue(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  handleSend();
                }
              }}
              rows={1}
              placeholder="Digite sua mensagem…"
              disabled={busy || inProgress}
              className="w-full resize-none bg-transparent px-4 py-3.5 text-sm leading-relaxed outline-none placeholder:text-slate-300/70 disabled:opacity-70"
            />
            <div className="flex items-center justify-between gap-2 border-t border-white/10 bg-white/5 px-3 py-2">
              <div className="flex items-center gap-2">
                {onUpload && (
                  <button
                    className="rounded-md p-1.5 text-slate-400 transition-all hover:bg-cyan-500/10 hover:text-slate-100"
                    onClick={onUpload}
                    title="Anexar imagem"
                  >
                    {/* Placeholder para upload */}
                    <span className="text-xs">IMG</span>
                  </button>
                )}
                {/* Toggle Tavily (Busca Web) */}
                <div className="flex items-center gap-2">
                  <span className="text-[11px] uppercase tracking-wider text-slate-300/80">Busca Web</span>
                  <button
                    onClick={() => {
                      const next = !useTavily;
                      setUseTavily(next);
                      persistSettings({ useTavily: next });
                    }}
                    className={`relative inline-flex h-5 w-10 items-center rounded-full transition-colors ${
                      useTavily ? "bg-cyan-500" : "bg-slate-600"
                    }`}
                    aria-pressed={useTavily}
                    aria-label="Alternar busca web"
                  >
                    <span
                      className={`inline-block h-4 w-4 transform rounded-full bg-white transition-transform ${
                        useTavily ? "translate-x-5" : "translate-x-1"
                      }`}
                    />
                  </button>
                </div>
              </div>
              <div className="flex items-center gap-2">
                {!hideStopButton && inProgress && (
                  <button
                    onClick={onStop}
                    className="inline-flex items-center gap-1.5 rounded-md border border-white/12 bg-white/5 px-3 py-1.5 text-xs font-medium text-slate-300 transition-all hover:border-red-400/40 hover:bg-red-500/5 hover:text-red-300"
                    title="Parar geração"
                  >
                    ■ Parar
                  </button>
                )}
                <button
                  onClick={handleSend}
                  disabled={!canSend}
                  className={
                    "flex h-8 w-9 items-center justify-center rounded-md border transition-all " +
                    (canSend
                      ? "border-cyan-600 bg-cyan-600 text-white shadow-sm hover:bg-cyan-500 hover:shadow-md hover:shadow-cyan-500/20"
                      : "border-white/10 bg-white/5 text-slate-500 cursor-not-allowed")
                  }
                  title="Enviar (Enter)"
                >
                  <ChevronRight className="h-4 w-4" />
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );

  return createPortal(inputContent, document.body);
}
