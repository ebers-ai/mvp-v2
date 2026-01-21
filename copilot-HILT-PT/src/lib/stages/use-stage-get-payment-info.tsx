import { PaymentCards } from "@/components/generative-ui/payment-cards";
import { CardInfo } from "@/lib/types";
import { useGlobalState } from "@/lib/stages";
import { useCopilotAction, useCopilotAdditionalInstructions } from "@copilotkit/react-core";

export interface UseGetPaymentInfoStateOptions {
  enabled: boolean;
  onNextState: () => void;
}

/**
  useStateGetPaymentInfo is a hook that will add this stage to the state machine. It is responsible for:
  - Getting the payment information of the user.
  - Storing the payment information in the global state.
  - Moving to the next stage, confirmOrder.
*/
export function useStageGetPaymentInfo() {
  const { setCardInfo, stage, setStage } = useGlobalState();

  // Conditionally add additional instructions for the agent's prompt.
  useCopilotAdditionalInstructions(
    {
      instructions:
        "ESTADO ATUAL: Você está coletando as informações de pagamento do usuário. Diga: 'Ótimo! Agora preciso das suas informações de pagamento.' e GARANTA que, em seguida, você chame a ação 'getPaymentInformation'.",
      available: stage === "getPaymentInfo" ? "enabled" : "disabled",
    },
    [stage],
  );

  // Render the PaymentCards component and wait for the user's response.
  useCopilotAction(
    {
      name: "getPaymentInformation",
      description: "Obter as informações de pagamento do usuário",
      available: stage === "getPaymentInfo" ? "enabled" : "disabled",
      renderAndWaitForResponse: ({ respond }) => {
        return (
          <PaymentCards
            onSubmit={(cardInfo: CardInfo) => {
              // Store the payment information in the global state.
              setCardInfo(cardInfo);

              // Let the agent know that the user has submitted their payment information.
              respond?.(
                "O usuário enviou as informações de pagamento. Agora você avançará para o próximo estado.",
              );

              // Move to the next stage, confirmOrder.
              setStage("confirmOrder");
            }}
          />
        );
      },
    },
    [stage],
  );
}
