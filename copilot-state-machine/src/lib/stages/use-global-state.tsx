// src/lib/stages/use-global-state.tsx
"use client";

import {
  createContext,
  useContext,
  ReactNode,
  useState,
  Dispatch,
  SetStateAction,
} from "react";
import { useCopilotReadable } from "@copilotkit/react-core";

/**
 * Stages da pipeline clínica na UI.
 * Não precisa bater 1:1 com o LangGraph, é só para visualização.
 */
export type Stage =
  | "idle"
  | "pre_process"
  | "review_pre_process"
  | "ingest_segment"
  | "review_segment"
  | "normalize"
  | "review_normalization"
  | "concept"
  | "review_concept"
  | "snomed"
  | "review_snomed"
  | "done";

export interface GlobalState {
  // Stage / máquina de estados (apenas para UI)
  stage: Stage;
  setStage: Dispatch<SetStateAction<Stage>>;

  // Texto clínico bruto vindo do textarea
  clinicalTextRaw: string;
  setClinicalTextRaw: Dispatch<SetStateAction<string>>;

  // Snapshot do ClinicalState do backend (LangGraph / FastAPI)
  backendState: any | null;
  setBackendState: Dispatch<SetStateAction<any | null>>;

  // Status de loading / erro para ações da pipeline
  loading: boolean;
  setLoading: Dispatch<SetStateAction<boolean>>;
  error: string | undefined;
  setError: Dispatch<SetStateAction<string | undefined>>;
}

export const GlobalStateContext = createContext<GlobalState | null>(null);

export function useGlobalState() {
  const ctx = useContext(GlobalStateContext);
  if (!ctx) {
    throw new Error("useGlobalState must be used within a GlobalStateProvider");
  }
  return ctx;
}

export function GlobalStateProvider({ children }: { children: ReactNode }) {
  const [stage, setStage] = useState<Stage>("idle");
  const [clinicalTextRaw, setClinicalTextRaw] = useState<string>("");
  const [backendState, setBackendState] = useState<any | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | undefined>(undefined);

  // Expor para o CopilotKit (opcional mas útil)
  useCopilotReadable({
    description: "Estado atual da pipeline clínica (HITL)",
    value: {
      stage,
      clinicalTextRaw,
      backendState,
      loading,
      error,
      hitl_stage: backendState?.hitl_stage ?? null,
      chunks_count: Array.isArray(backendState?.chunks)
        ? backendState.chunks.length
        : 0,
    },
  });

  return (
    <GlobalStateContext.Provider
      value={{
        stage,
        setStage,
        clinicalTextRaw,
        setClinicalTextRaw,
        backendState,
        setBackendState,
        loading,
        setLoading,
        error,
        setError,
      }}
    >
      {children}
    </GlobalStateContext.Provider>
  );
}
