"use client";

import { CopilotChat } from "@copilotkit/react-ui";
import { CopilotKitProvider } from "@/components/CopilotKitProvider";

export default function TestChatPage() {
  return (
    <CopilotKitProvider>
      <div className="flex h-screen w-full bg-slate-950 text-slate-100 p-8">
        <div className="flex-1 border border-cyan-500 rounded-lg overflow-hidden">
          <CopilotChat
            instructions="Você é um assistente de teste."
            labels={{
              title: "Teste",
              initial: "Olá, teste!",
              placeholder: "Digite...",
            }}
            className="h-full"
          />
        </div>
      </div>
    </CopilotKitProvider>
  );
}
