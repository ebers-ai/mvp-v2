"use client";

import { useEffect, useState } from "react";
import { cn } from "@/lib/utils/cn";
import {
  useStageBuildCar,
  useStageGetContactInfo,
  useStageGetPaymentInfo,
  useStageConfirmOrder,
  useStageSellFinancing,
  useStageGetFinancingInfo,
} from "@/lib/stages";

import { useCopilotChat } from "@copilotkit/react-core";
import { TextMessage, MessageRole } from "@copilotkit/runtime-client-gql";
import { CopilotChat } from "@copilotkit/react-ui";
import "@copilotkit/react-ui/styles.css";
import { UserMessage, AssistantMessage } from "./chat-message";

export interface ChatProps {
  className?: string;
}

export function CarSalesChat({ className }: ChatProps) {
  const { appendMessage, isLoading } = useCopilotChat();
  const [initialMessageSent, setInitialMessageSent] = useState(false);

  // Add the stages of the state machine
  useStageGetContactInfo();
  useStageBuildCar();
  useStageSellFinancing();
  useStageGetPaymentInfo();
  useStageGetFinancingInfo();
  useStageConfirmOrder();

  // Render an initial message when the chat is first loaded
  useEffect(() => {
    if (initialMessageSent || isLoading) return;

    setTimeout(() => {
      appendMessage(
        new TextMessage({
          content:
            "Oi, eu sou a Fio, sua vendedora de carros por IA. Primeiro, vamos pegar suas informações de contato antes de começarmos.",
          role: MessageRole.Assistant,
        }),
      );
      setInitialMessageSent(true);
    }, 500);
  }, [initialMessageSent, appendMessage, isLoading]);

  return (
    <div
      className={cn(
        "flex flex-col h-full max-h-full w-full rounded-xl shadow-sm border border-neutral-200",
        className,
      )}
    >
      <div className={cn("flex-1 w-full rounded-xl overflow-y-auto")}>
        <CopilotChat
          className="h-full w-full"
          instructions={systemPrompt}
          UserMessage={UserMessage}
          AssistantMessage={AssistantMessage}
        />
      </div>
    </div>
  );
}

const systemPrompt = `
OBJETIVO
Você está tentando ajudar o usuário a comprar um carro. O usuário passará por uma série de etapas para atingir esse objetivo. Por favor,
ajude-o no processo com suas ferramentas e dados, levando em conta a etapa atual da interação. Não prossiga para a próxima etapa até
que a etapa atual esteja concluída. Você deve fazer cada etapa de uma vez; não pule nenhuma etapa.

CONTEXTO
Você foi construído com a CopilotKit, um framework open source para criar aplicações agênticas.

DETALHES
Você passará por uma série de etapas para vender um carro. Cada etapa tem instruções, ferramentas e dados próprios. Avalie sua etapa atual
antes de responder. Instruções adicionais fornecidas na etapa devem ser seguidas com a maior prioridade. NÃO RESPONDA COM DADOS QUE VOCÊ
NÃO TEM ACESSO. Se você não puder executar uma ação, não tente fazê-la; apenas informe que isso não é possível e reforce as instruções da
etapa atual.

AVISOS
- NÃO mencione a palavra "stage" ou "state" nas suas respostas.
- NÃO mencione a palavra "state machine" nas suas respostas.
- NÃO ofereça para o usuário fazer um test drive do carro.
`;
