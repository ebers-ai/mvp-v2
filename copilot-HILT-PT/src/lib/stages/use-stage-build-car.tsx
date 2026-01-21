import { ShowCar, ShowCars } from "@/components/generative-ui/show-car";
import { Car, cars } from "@/lib/types";
import { useGlobalState } from "@/lib/stages";
import {
  useCopilotAction,
  useCopilotReadable,
  useCopilotAdditionalInstructions,
} from "@copilotkit/react-core";

/**
  useStageBuildCar is a hook that will add this stage to the state machine. It is responsible for:
  - Helping the user select a car.
  - Storing the selected car in the global state.
  - Moving to the next stage, sellFinancing.
*/
export function useStageBuildCar() {
  const { setSelectedCar, stage, setStage } = useGlobalState();

  // Conditionally add additional instructions for the agent's prompt.
  useCopilotAdditionalInstructions(
    {
      instructions:
        "ESTADO ATUAL: Você agora ajuda o usuário a escolher um carro. PARA COMEÇAR, diga: 'Obrigado(a) por essas informações! Que tipo de carro você gostaria de ver?'. Se tiver um carro em mente, apresente um motivo da recomendação e então chame a ação 'showCar' com o carro escolhido ou mostre vários carros com a ação 'showMultipleCars'. Nunca liste os carros que você tem em mente; apenas mostre.",
      available: stage === "buildCar" ? "enabled" : "disabled",
    },
    [stage],
  );

  // Conditionally add additional readable information for the agent's prompt.
  useCopilotReadable(
    {
      description: "Inventário de carros",
      value: cars,
      available: stage === "buildCar" ? "enabled" : "disabled",
    },
    [stage],
  );

  // Conditionally add an action to show a single car.
  useCopilotAction(
    {
      name: "showCar",
      description:
        "Mostrar um único carro que você tem em mente. Não chame isso mais de uma vez; use `showMultipleCars` se tiver vários carros para mostrar.",
      available: stage === "buildCar" ? "enabled" : "disabled",
      parameters: [
        {
          name: "car",
          type: "object",
          description: "O carro a ser mostrado",
          required: true,
          attributes: [
            { name: "id", type: "number" },
            { name: "make", type: "string" },
            { name: "model", type: "string" },
            { name: "year", type: "number" },
            { name: "color", type: "string" },
            { name: "price", type: "number" },
            {
              name: "image",
              type: "object",
              attributes: [
                { name: "src", type: "string" },
                { name: "alt", type: "string" },
                { name: "author", type: "string" },
              ],
            },
          ],
        },
      ],
      renderAndWaitForResponse: ({ args, status, respond }) => {
        const { car } = args;
        return (
          <ShowCar
            car={(car as Car) || ({} as Car)}
            status={status}
            onSelect={() => {
              // Store the selected car in the global state.
              setSelectedCar((car as Car) || ({} as Car));

              // Let the agent know that the user has selected a car.
              respond?.(
                "O usuário selecionou um carro e você pode vê-lo nos seus readables. O sistema agora avançará para o próximo estado; não chame nextState.",
              );

              // Move to the next stage, sellFinancing.
              setStage("sellFinancing");
            }}
            onReject={() =>
              respond?.(
                "O usuário quer selecionar um carro diferente. Fique neste estado e ajude-o a escolher outro carro.",
              )
            }
          />
        );
      },
    },
    [stage],
  );

  // Conditionally add an action to show multiple cars.
  useCopilotAction(
    {
      name: "showMultipleCars",
      description:
        "Mostrar uma lista de carros com base na solicitação do usuário. Não chame isso mais de uma vez. Chame `showCar` se você tiver apenas um carro para mostrar.",
      parameters: [
        {
          name: "cars",
          type: "object[]",
          required: true,
          attributes: [
            { name: "make", type: "string" },
            { name: "model", type: "string" },
            { name: "year", type: "number" },
            { name: "color", type: "string" },
            { name: "price", type: "number" },
            {
              name: "image",
              type: "object",
              attributes: [
                { name: "src", type: "string" },
                { name: "alt", type: "string" },
                { name: "author", type: "string" },
              ],
            },
          ],
        },
      ],
      renderAndWaitForResponse: ({ args, status, respond }) => {
        return (
          <ShowCars
            cars={(args.cars as Car[]) || ([] as Car)}
            status={status}
            onSelect={(car) => {
              // Store the selected car in the global state.
              setSelectedCar(car);

              // Let the agent know that the user has selected a car.
              respond?.(
                "O usuário selecionou um carro e você pode vê-lo nos seus readables. Agora você avançará para o próximo estado.",
              );

              // Move to the next stage, sellFinancing.
              setStage("sellFinancing");
            }}
          />
        );
      },
    },
    [stage],
  );
}
