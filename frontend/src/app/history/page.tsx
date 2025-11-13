"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { ClerkLoaded, ClerkLoading, SignedIn, SignedOut, useUser } from "@clerk/nextjs";

interface Thread {
  thread_id: string;
  metadata: { step?: number };
  message_count?: number;
  last_preview?: string | null;
  values?: {
    messages: Array<{ type: string; role: string; content: string }>;
  };
}

export default function HistoryPage() {
  const router = useRouter();
  const { user } = useUser();
  const userId = user?.id;
  const [threads, setThreads] = useState<Thread[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!userId) return;

    const controller = new AbortController();

    const load = async () => {
      try {
        const res = await fetch(`/api/threads?limit=12`, {
          credentials: "include",
          signal: controller.signal,
        });
        if (res.ok) {
          const data = (await res.json()) as { threads?: Thread[] };
          const list = Array.isArray(data.threads) ? data.threads : [];
          setThreads(list);
          try {
            sessionStorage.setItem(
              "th_threads_summary",
              JSON.stringify({ ts: Date.now(), threads: list })
            );
          } catch {
            // noop
          }
        }
      } catch (error) {
        if (!controller.signal.aborted) {
          console.error(error);
        }
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      }
    };

    load();
    return () => {
      controller.abort();
    };
  }, [userId]);

  return (
    <>
      <ClerkLoading>
        <div className="flex min-h-screen items-center justify-center text-slate-400">
          Carregando usuário...
        </div>
      </ClerkLoading>
      <ClerkLoaded>
        <SignedIn>
          <div className="flex min-h-screen flex-1 flex-col bg-gradient-to-br from-[#0d1426] via-[#0d1b2a] to-[#09111e] px-10 py-12 text-slate-100">
            <header className="mb-8 flex items-center justify-between">
              <div>
                <div className="text-[11px] uppercase tracking-[0.4em] text-cyan-200/70">Registro de Operações</div>
          <h1 className="text-3xl font-bold uppercase text-white" style={{ fontFamily: "var(--font-condensed)" }}>
            Histórico de Threads
          </h1>
          <p className="mt-2 max-w-xl text-sm text-slate-400">
            Veja todas as conversas anteriores. Clique em uma thread para retomá-la no console de operações.
          </p>
        </div>
        <Link
          href="/chat"
          className="px-4 py-2 rounded-lg bg-cyan-600 hover:bg-cyan-700 text-white text-sm"
        >
          Voltar ao Chat
        </Link>
      </header>

      <div className="grid gap-5 md:grid-cols-2 xl:grid-cols-3">
        {loading ? (
          <Card className="border border-white/12 bg-white/5 text-slate-300">
            <CardHeader>Carregando histórico…</CardHeader>
            <CardContent>Aguarde enquanto carregamos os registros.</CardContent>
          </Card>
        ) : threads.length === 0 ? (
          <Card className="border border-dashed border-white/12 bg-white/5 text-slate-300">
            <CardHeader>Nenhuma thread encontrada</CardHeader>
            <CardContent>Inicie uma nova conversa no console de operações.</CardContent>
          </Card>
        ) : (
          threads.map((t) => {
            const preview =
              t.last_preview ||
              t.values?.messages?.[t.values.messages.length - 1]?.content ||
              "Sem mensagens ainda.";
            return (
              <Card
                key={t.thread_id}
                className="group cursor-pointer border border-white/10 bg-white/5 transition-all hover:border-cyan-300/40 hover:bg-white/10 hover:shadow-[0_0_25px_rgba(32,51,109,0.35)]"
                onClick={async () => {
                  try {
                    const res = await fetch(`/api/threads/${t.thread_id}`, { credentials: "include" });
                    if (res.ok) {
                      const data = await res.json();
                      try {
                        sessionStorage.setItem(`th_thread_${t.thread_id}`, JSON.stringify({ thread: data?.thread }));
                      } catch {}
                    }
                  } catch {}
                  router.push(`/chat?thread=${t.thread_id}`);
                }}
              >
                <CardHeader>
                  <div className="text-xs uppercase tracking-[0.35em] text-slate-400">thread</div>
                  <div className="text-lg font-semibold uppercase text-white truncate" style={{ fontFamily: "var(--font-condensed)" }}>
                    {t.thread_id}
                  </div>
                </CardHeader>
                <CardContent className="space-y-4 text-sm text-slate-300">
                  <div className="line-clamp-4 text-slate-100/90">{preview}</div>
                  <div className="space-y-1 text-[10px] uppercase tracking-[0.35em] text-slate-500">
                    <div>{t.message_count ?? t.values?.messages?.length ?? 0} mensagens</div>
                    <div>passo: {t.metadata.step ?? 0}</div>
                  </div>
                </CardContent>
              </Card>
            );
          })
        )}
      </div>
          </div>
        </SignedIn>
        <SignedOut>
          <div className="flex min-h-screen items-center justify-center text-slate-300">
            Sessão expirada. Faça login novamente.
          </div>
        </SignedOut>
      </ClerkLoaded>
    </>
  );
}
