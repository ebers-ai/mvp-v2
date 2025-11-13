import type { Metadata } from "next";
import { Inter, Bebas_Neue, Roboto_Condensed } from "next/font/google";
import { Suspense } from "react";
import "./globals.css";
import "@copilotkit/react-ui/styles.css";
import { ClerkProvider } from "@clerk/nextjs";
import React from "react";
import { HeaderAuth } from "@/components/HeaderAuth";

const inter = Inter({ subsets: ["latin"], variable: "--font-sans" });
const bebas = Bebas_Neue({ subsets: ["latin"], weight: "400", variable: "--font-display" });
const robotoCondensed = Roboto_Condensed({ subsets: ["latin"], weight: ["300", "400", "700"], variable: "--font-condensed" });

export const metadata: Metadata = {
  title: "Papiro de Ebers",
  description: "Agente IA TopHawks com CopilotKit",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  // Preconnect origins
  const backendUrl = process.env.NEXT_PUBLIC_BACKEND_URL || process.env.LANGGRAPH_API_BASE || "";
  let backendOrigin: string | null = null;
  try {
    if (backendUrl && /^https?:\/\//i.test(backendUrl)) {
      const u = new URL(backendUrl);
      backendOrigin = `${u.protocol}//${u.host}`;
    }
  } catch {}
  return (
    <ClerkProvider>
      <html lang="pt-BR" className="bg-slate-950">
        <head>
          {/* Preconnect para acelerar carregamento de avatares/imagens do Clerk */}
          <link rel="preconnect" href="https://img.clerk.com" crossOrigin="" />
          {backendOrigin ? (
            <>
              <link rel="dns-prefetch" href={backendOrigin} />
              <link rel="preconnect" href={backendOrigin} crossOrigin="" />
            </>
          ) : null}
        </head>
        <body
          className={`${inter.variable} ${bebas.variable} ${robotoCondensed.variable} antialiased text-slate-100`}
          suppressHydrationWarning
        >
          <Suspense fallback={<div>Carregando...</div>}>
            <div className="relative min-h-screen overflow-hidden">
              <div className="hawk-grid absolute inset-0" aria-hidden="true" />
              <div className="relative flex min-h-screen flex-col">
                <header className="flex items-center justify-end gap-3 border-b border-slate-800 bg-slate-950/70 px-6 py-4 backdrop-blur">
                  <HeaderAuth />
                </header>
                <div className="relative flex flex-1 min-h-0">
                  {children}
                </div>
              </div>
            </div>
          </Suspense>
        </body>
      </html>
    </ClerkProvider>
  );
}
