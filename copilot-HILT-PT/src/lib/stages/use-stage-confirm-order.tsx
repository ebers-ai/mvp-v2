import { useGlobalState } from "@/lib/stages";
import { Order } from "@/lib/types";
import { ConfirmOrder } from "@/components/generative-ui/confirm-order";

import { useCopilotAction, useCopilotAdditionalInstructions } from "@copilotkit/react-core";

/**
  useStageConfirmOrder is a hook that will add this stage to the state machine. It is responsible for:
  - Confirming the order of the user.
  - Storing the order in the global state.
  - Optionally, can decide to move to the next stage, buildCar, based on the user's responses.
*/
export function useStageConfirmOrder() {
  const { setOrders, stage, setStage } = useGlobalState();

  // Conditionally add additional instructions for the agent's prompt.
  useCopilotAdditionalInstructions(
    {
      instructions:
        "ESTADO ATUAL: Você está confirmando o pedido do usuário. Diga: 'Ótimo! Agora vamos confirmar seu pedido. Aqui está o resumo do seu pedido.' e então chame a ação 'confirmOrder'. Sempre chame a ferramenta 'confirmOrder'; nunca pergunte nada ao usuário.",
      available: stage === "confirmOrder" ? "enabled" : "disabled",
    },
    [stage],
  );

  // Conditionally add the nextState action to the state machine. Agent will decide if it should be called.
  useCopilotAction(
    {
      name: "nextState",
      description: "Ir para o próximo estado",
      available: stage === "confirmOrder" ? "enabled" : "disabled",
      handler: async () => setStage("getContactInfo"),
    },
    [stage],
  );

  // Render the ConfirmOrder component and wait for the user's response.
  useCopilotAction(
    {
      name: "confirmOrder",
      description: "Confirmar o pedido do usuário",
      available: stage === "confirmOrder" ? "enabled" : "disabled",
      renderAndWaitForResponse: ({ status, respond }) => {
        return (
          <ConfirmOrder
            status={status}
            onConfirm={(order: Order) => {
              // Commit the order to the global state.
              setOrders((prevOrders) => [...prevOrders, order]);

              // Let the agent know that the user has confirmed their order.
              respond?.(
                "O usuário confirmou o pedido. Pergunte se ele gostaria de fazer outro pedido e, se sim, chame a ação 'nextState'.",
              );
            }}
            onCancel={() => {
              // Let the agent know that the user has cancelled their order.
              respond?.(
                "O usuário cancelou o pedido. Pergunte se ele deseja recomeçar com um novo pedido ou continuar com o pedido atual. Se quiser recomeçar, chame a ação 'nextState'. Se quiser continuar, chame a ação 'confirmOrder'.",
              );
            }}
          />
        );
      },
    },
    [stage],
  );
}
