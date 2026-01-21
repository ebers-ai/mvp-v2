import { FinancingForm } from "@/components/generative-ui/financing-form";
import { useGlobalState } from "@/lib/stages";
import { useCopilotAction, useCopilotAdditionalInstructions } from "@copilotkit/react-core";

/**
  useStateGetFinancingInfo is a hook that will add this stage to the state machine. It is responsible for:
  - Getting the financing information of the user.
  - Storing the financing information in the global state.
  - Moving to the next stage, confirmOrder.
*/
export function useStageGetFinancingInfo() {
  const { setFinancingInfo, stage, setStage } = useGlobalState();

  // Conditionally add additional instructions for the agent's prompt.
  useCopilotAdditionalInstructions(
    {
      instructions:
        "ESTADO ATUAL: Você está coletando as informações de financiamento do usuário. Diga: 'Ótimo! Para processar sua solicitação de financiamento, vou precisar de algumas informações financeiras.' e depois chame a ferramenta 'getFinancingInformation'. Nunca pergunte nada ao usuário, apenas chame a ferramenta `getFinancingInformation`.",
      available: stage === "getFinancingInfo" ? "enabled" : "disabled",
    },
    [stage],
  );

  // Render the FinancingForm component and wait for the user's response.
  useCopilotAction(
    {
      name: "getFinancingInformation",
      description: "Obter as informações de financiamento do usuário",
      available: stage === "getFinancingInfo" ? "enabled" : "disabled",
      renderAndWaitForResponse: ({ status, respond }) => {
        return (
          <FinancingForm
            status={status}
            onSubmit={(creditScore, loanTerm) => {
              // Store the financing information in the global state.
              setFinancingInfo({ creditScore, loanTerm });

              // Let the agent know that the user has submitted their financing information.
              respond?.(
                "O usuário enviou as informações de financiamento. Avançando para o próximo estado.",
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
