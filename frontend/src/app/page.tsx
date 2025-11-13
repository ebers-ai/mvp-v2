"use client";

import { SignIn } from "@clerk/nextjs";

export default function HomePage() {
  return (
    <div className="flex min-h-screen flex-1 flex-col items-center justify-center bg-gradient-to-br from-[#0d1426] via-[#0d1b2a] to-[#09111e] px-4 py-16 text-slate-100">
      <div className="mx-auto w-full max-w-5xl text-center">
        <span className="text-xs uppercase tracking-[0.4em] text-cyan-200/70">
          Snomed · Estruturacao de Prontuários
        </span>
        <h1
          className="mt-4 text-4xl font-bold uppercase text-white md:text-5xl"
          style={{ fontFamily: "var(--font-condensed)" }}
        >
          Sistema Ebers IA
        </h1>
        <p className="mx-auto mt-4 max-w-2xl text-sm text-slate-300 md:text-base">
          Faça login com sua conta para estruturar qualquer texto clínico e operar o agente IA.
        </p>
      </div>
      <div className="mt-12 w-full max-w-md rounded-2xl border border-white/10 bg-slate-900/70 p-6 shadow-xl shadow-cyan-900/30 backdrop-blur">
        <SignIn
          routing="hash"
          signUpUrl="/"
          forceRedirectUrl="/chat"
          appearance={{
            elements: {
              formButtonPrimary: "bg-cyan-600 hover:bg-cyan-500 text-white",
              formFieldInput:
                "bg-slate-900/60 border border-white/20 text-slate-100 placeholder:text-slate-500 focus:border-cyan-500 focus:ring-cyan-500",
              headerTitle: "text-white",
              headerSubtitle: "text-slate-300",
              socialButtonsBlockButton:
                "bg-slate-900/70 border border-white/15 text-slate-200 hover:border-cyan-500/60 hover:text-cyan-100",
            },
          }}
        />
      </div>
    </div>
  );
}
