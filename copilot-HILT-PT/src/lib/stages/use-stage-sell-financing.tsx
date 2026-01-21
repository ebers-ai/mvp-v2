import { useGlobalState } from "@/lib/stages";
import {
  useCopilotAction,
  useCopilotAdditionalInstructions,
  useCopilotReadable,
} from "@copilotkit/react-core";

export interface UseStagePaymentMethodOptions {
  enabled: boolean;
  onNextState: () => void;
}

/**
  useStateSellFinancing is a hook that will add this stage to the state machine. It is responsible for:
  - Selling the financing option to the user.
  - Choosing the next stage, getFinancingInfo or getPaymentInfo, based on the user's response.
*/
export function useStageSellFinancing() {
  const { stage, setStage } = useGlobalState();

  // Conditionally add additional instructions for the agent's prompt.
  useCopilotAdditionalInstructions(
    {
      instructions:
        "ESTADO ATUAL: Você agora está tentando vender uma opção de financiamento ao usuário. Para começar, pergunte se ele tem interesse em opções de financiamento e mostre a promoção atual em um formato agradável. O usuário não é obrigado a aceitar o financiamento, mas você deve tentar vendê-lo. Responda às perguntas do usuário e chame 'selectFinancing' ou 'selectNoFinancing' dependendo da resposta.",
      available: stage === "sellFinancing" ? "enabled" : "disabled",
    },
    [stage],
  );

  // Conditionally add additional readable information for the agent's prompt.
  useCopilotReadable(
    {
      description: "Informações de financiamento",
      value:
        "Promoção atual: financiamento 0% por 60 meses. Após 60 meses, a taxa de juros será de 10%.",
      available: stage === "sellFinancing" ? "enabled" : "disabled",
    },
    [stage],
  );

  // Conditionally add an action to move to the getFinancingInfo stage.
  useCopilotAction(
    {
      name: "selectFinancing",
      description: "Selecionar a opção de financiamento",
      available: stage === "sellFinancing" ? "enabled" : "disabled",
      handler: () => setStage("getFinancingInfo"),
    },
    [stage],
  );

  // Conditionally add an action to move to the getPaymentInfo stage.
  useCopilotAction(
    {
      name: "selectNoFinancing",
      description: "Selecionar a opção sem financiamento",
      available: stage === "sellFinancing" ? "enabled" : "disabled",
      handler: () => setStage("getPaymentInfo"),
    },
    [stage],
  );
}
