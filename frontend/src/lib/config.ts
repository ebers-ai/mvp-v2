const DEFAULT_LANGGRAPH_BASE = "http://127.0.0.1:8000";
const DEFAULT_ASSISTANT_ID = "agent";

// Prioriza variável pública NEXT_PUBLIC_BACKEND_URL (frontend) e cai para LANGGRAPH_API_BASE, depois default
export const langgraphBaseUrl =
  process.env.NEXT_PUBLIC_BACKEND_URL ||
  process.env.LANGGRAPH_API_BASE ||
  DEFAULT_LANGGRAPH_BASE;

export const langgraphAssistantId = process.env.LANGGRAPH_ASSISTANT_ID ?? DEFAULT_ASSISTANT_ID;
