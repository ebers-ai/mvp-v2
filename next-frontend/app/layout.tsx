import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Ebers Workflow",
  description: "Orquestração Django dos microsserviços clínicos Ebers"
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="pt-BR">
      <body>{children}</body>
    </html>
  );
}

