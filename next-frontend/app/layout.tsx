import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Ebers",
  description: "Pipeline clínica Ebers com revisão humana",
  icons: {
    icon: "/favicon.jpg",
  },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="pt-BR">
      <body>{children}</body>
    </html>
  );
}
