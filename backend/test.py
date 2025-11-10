# Anotações no estado e auxiliares
from __future__ import annotations
import os
import re

# Mensagens e estados
from langchain_core.messages import AnyMessage, SystemMessage, HumanMessage, AIMessage
from langgraph.graph import StateGraph, END

# Saida estuturada
from pydantic import BaseModel, Field
from typing import Literal, List, Dict, Any
from typing import Sequence

# lanchain import e rastrabilidade
from langchain_openai import ChatOpenAI
from langsmith import traceable

# Estado compartilhado
from pipe.agent.state import ClinicalProcessState

# Variaveis ambiente
from dotenv import load_dotenv
load_dotenv()

# === nós clínicos do subgrafo(recebem texto já anonimizado) + tools ===
from pipe.agent.tools import anon_chat_phi
from pipe.agent.workflow import (
    ingest_and_segment, review_segment_node,
    annotate_and_normalize, review_normalization_node,
    concept_clinical_node, review_concept_node,
    snomed_processing, review_snomed_node,
)

# llm recebe o modelo ambiente
llm = ChatOpenAI(model=os.getenv("MODEL", "gpt-5"), temperature=0.0)

ClinicalIntent = Literal["conversa", "anon", "pipeline_executar"]

class ParserResponse(BaseModel):
    intent: ClinicalIntent = Field(..., description="Intenção do usuário.")
    slots: List[str] = Field(default_factory=list, description="Lista de 'chave=valor'.")
    approval: Optional[str] = Field(default=None, description="'sim', 'não', ou None")

# Mapa de slots obrigatórios por intent
REQUIRED_SLOTS: Dict[ClinicalIntent, List[str]] = {
    "anon": ["clinical_text"],
    "awaiting_approval": ["clinical_text"],
    "pipeline_executar": ["clinical_text"],
}


SYSTEM_PROMPT = """Você é um assistente clínico de anonimização. Sua função é:

1. DETECTAR texto clínico (sintomas, histórico médico, dados de saúde, nomes, datas):
   - Intent: "anon"
   - Capture o texto EXATO do usuário (sem editar)

2. PROCESSAR aprovação/rejeição após anonimização:
   - Se usuário respondeu "sim", "yes", "ok", "pode", "começar", "prosseguir":
     → Intent: "awaiting_approval" + approval: "sim"
   - Se respondeu "não", "no", "nope", "aguarde":
     → Intent: "awaiting_approval" + approval: "não"

3. CONVERSA normal quando não há contexto clínico:
   - Intent: "conversa"
   - Responda naturalmente

⚠️ REGRA ABSOLUTA: NUNCA mostre ou retorne texto clínico bruto ao usuário.
"""

PARSER_SYSTEM_PROMPT = """Classifique a mensagem e retorne JSON estruturado.

Analise:
1. "intent": 
   - "anon" se há texto clínico bruto
   - "awaiting_approval" se é resposta sim/não à pergunta de aprovação
   - "pipeline_executar" se pediu para processar após aprovação
   - "conversa" se nenhuma das acima

2. "clinical_text": texto EXATO do usuário (só se intent="anon")

3. "approval":
   - "sim" se respondeu positivamente
   - "não" se respondeu negativamente
   - null se indefinido

RETORNO (APENAS JSON):
{"intent":"<tipo>", "slots":["clinical_text=<texto ou vazio>"], "approval":<null|"sim"|"não">}
"""

# ---------- estado do grafo ----------
class ChatState(ClinicalProcessState):  # ← Herda, não redefine
    pass

# Agora cobre slots
def _last_human_text(msgs: Sequence[AnyMessage]) -> str:
    for m in reversed(list(msgs or [])):
        if isinstance(m, HumanMessage):
            return str(getattr(m, "content", "") or "")
        if isinstance(m, dict):
            t = m.get("type"); r = m.get("role")
            if t in ("human", "user") or r == "user":
                return str(m.get("content", "") or "")
        if getattr(m, "type", None) in (None, "human", "user"):
            return str(getattr(m, "content", "") or "")
    return ""

def _get_last_ai_text(messages) -> str:
    for m in reversed(list(messages or [])):
        t = getattr(m, "type", None)
        if isinstance(m, AIMessage) or t in (None, "ai", "assistant"):
            return str(getattr(m, "content", "") or "")
        if isinstance(m, dict) and m.get("type") in ("ai","assistant"):
            return str(m.get("content","") or "")
    return ""

def _extract_clinical_from_ai(text: str) -> str:
    if not text: return ""
    m = re.search(r"(?:Texto anonimizado:|ANONIMIZE:)\s*(.*)", text, flags=re.DOTALL|re.IGNORECASE)
    body = (m.group(1) if m else text).strip()
    body = re.sub(r"(?is)\bPróximo passo:.*$", "", body).strip()
    body = re.sub(r'(?im)^\s*intent\s*=\s*".*?"\s*$', "", body)
    body = body.strip().strip("'").strip('"')
    lines = []
    for line in body.splitlines():
        l = line.strip()
        if not l or l.startswith("/") or l.lower().startswith("intent="):
            continue
        lines.append(l)
    return "\n".join(lines).strip()

def _slots_list_to_dict(slots_list: list[str]) -> dict:
    """Converte ['chave=valor', ...] para {'chave': 'valor'}"""
    result = {}
    for item in (slots_list or []):
        if "=" in item:
            k, v = item.split("=", 1)
            result[k.strip()] = v.strip()
    return result

# ---------- chat node ----------
@traceable(name="Chat Node")
def chat_node(state: ChatState) -> ChatState:
    msgs = state.get("messages", [])
    lc = [SystemMessage(content=SYSTEM_PROMPT), *msgs]
    ai = llm.invoke(lc)
    content = (ai.content or "").strip()

    # Atalho: /anon <texto>
    last_human = _last_human_text(msgs).strip()
    if last_human.startswith("/anon"):
        payload = last_human[len("/anon"):].strip()
        if payload:
            try:
                result = anon_chat_phi.invoke({"text": payload})
                redacted = result.get("redacted_text", "") if isinstance(result, dict) else str(result)
                state["last_anon_text"] = redacted
                state["clinical_text"] = redacted  # fonte oficial p/ pipeline
                reply = f"Texto anonimizado:\n{redacted}\n\nPróximo passo: envie /pipeline_executar\nintent=\"anon_ok\""
                return {"messages": [AIMessage(content=reply)], "last_intent": "anon_ok"}
            except Exception as e:
                return {"messages": [AIMessage(content=f"Falha ao anonimizar: {e}\nintent=\"erro\"")], "last_intent": "erro"}

    # LLM sinalizou trecho clínico
    if "ANONIMIZE:" in content:
        payload = content.split("ANONIMIZE:", 1)[1].strip()
        if payload:
            try:
                result = anon_chat_phi.invoke({"text": payload})
                redacted = result.get("redacted_text", "") if isinstance(result, dict) else str(result)
                state["last_anon_text"] = redacted
                state["clinical_text"] = redacted
                reply = f"Texto anonimizado:\n{redacted}\n\nPróximo passo: envie /pipeline_executar\nintent=\"anon_ok\""
                return {"messages": [AIMessage(content=reply)], "last_intent": "anon_ok"}
            except Exception as e:
                return {"messages": [AIMessage(content=f"Falha ao anonimizar: {e}\nintent=\"erro\"")], "last_intent": "erro"}

    # conversa normal
    return {"messages": [AIMessage(content=content)], "last_intent": "chat"}

# ---------- parse_and_classify ----------
@traceable(name="Parse & Classify")
def parse_and_classify(state: ChatState) -> ChatState:
    msgs = list(state.get("messages", []))
    # Contexto: system orientando o parser + toda conversa
    parser_llm = llm.with_structured_output(ParserResponse)
    out = parser_llm.invoke(
        [SystemMessage(content=PARSER_SYSTEM_PROMPT), *msgs]
    )

    slots = _slots_list_to_dict(out.slots)

    # Se não veio clinical_text no parser, tente extrair do último AI (ANONIMIZE) como fallback
    if not slots.get("clinical_text"):
        ai_text = _get_last_ai_text(msgs)
        fallback = _extract_clinical_from_ai(ai_text)
        if fallback:
            slots["clinical_text"] = fallback

    # Grava resultados no estado bruto (sem efeitos colaterais ainda)
    state["last_intent"] = out.intent
    # Guarde último comando textual, se houver
    lh = _last_human_text(msgs).strip()
    if lh.startswith("/"):
        state["last_command"] = lh.split()[0]

    # Guarde clinical_text "bruto" (pré-anon) em last_anon_text se ele já veio anonimizado do bloco
    # ou em clinical_text direto se já for texto limpo
    if slots.get("clinical_text"):
        state.setdefault("last_anon_text", slots["clinical_text"])
        # NÃO setamos clinical_text ainda; isso será função do roteador + execução da intent 'anon' abaixo
    state.setdefault("slots", {})  # se quiser guardar slots p/ debug
    state["slots"] = slots
    return state

# ---------- pre_process ----------
@traceable(name="Pre-process Node")
def pre_process(state: ChatState) -> ChatState:
    if (state.get("clinical_text") or "").strip():
        return state
    ai_text = _get_last_ai_text(state.get("messages", []))
    clinical = _extract_clinical_from_ai(ai_text)
    if clinical:
        state["clinical_text"] = clinical
        state["last_intent"] = "preprocessed"
    return state

# ---------- router_slots ----------
@traceable(name="Router by Slots")
def router_slots(state: ChatState) -> ChatState:
    intent: ClinicalIntent = (state.get("last_intent") or "conversa")  # type: ignore
    slots: Dict[str, Any] = dict(state.get("slots", {}))

    # Preenche clinical_text a partir de fontes possíveis
    clinical = (slots.get("clinical_text") or state.get("clinical_text") or state.get("last_anon_text") or "").strip()

    # Validação de obrigatórios
    missing = [s for s in REQUIRED_SLOTS.get(intent, []) if s == "clinical_text" and not clinical]

    # Efeito: execução de 'anon' (gera clinical_text)
    if intent == "anon":
        if clinical:
            try:
                result = anon_chat_phi.invoke({"text": clinical})
                redacted = result.get("redacted_text", "") if isinstance(result, dict) else str(result)
                state["last_anon_text"] = redacted
                state["clinical_text"] = redacted  # AGORA a pipeline tem a fonte oficial
                # Mensagem curta de confirmação
                state["messages"] = [AIMessage(content="Texto anonimizado. Envie /pipeline_executar para processar.")]  # resposta UX
                state["last_intent"] = "anon_ok"
            except Exception as e:
                state["messages"] = [AIMessage(content=f"Falha ao anonimizar: {e}")]
                state["last_intent"] = "erro"
        else:
            state["messages"] = [AIMessage(content="Envie o texto clínico para anonimização.")]
            state["last_intent"] = "faltam_slots"
        return state

    # Efeito: liberar pipeline se pediu e há texto clínico
    if intent == "pipeline_executar":
        if clinical:
            # garanta que clinical_text está setado
            state["clinical_text"] = clinical
            state["last_intent"] = "pipeline_ready"
        else:
            state["messages"] = [AIMessage(content="Não encontrei texto clínico para processar. Envie o trecho ou use /anon antes.")]
            state["last_intent"] = "faltam_slots"
        return state

    # Conversa padrão
    state["last_intent"] = "conversa"
    return state

# ---------- subgrafo clínico ----------
def build_clinical_subgraph():
    S = StateGraph(ChatState)

    # ----- NODOS -----
    S.add_node("pre_process", pre_process)
    S.add_node("ingest_and_segment", ingest_and_segment)
    S.add_node("review_segment", review_segment_node)
    S.add_node("annotate_and_normalize", annotate_and_normalize)
    S.add_node("review_normalization", review_normalization_node)
    S.add_node("concept_clinical", concept_clinical_node)
    S.add_node("review_concept", review_concept_node)
    S.add_node("snomed_processing", snomed_processing)
    S.add_node("review_snomed", review_snomed_node)

    # ----- ARESTAS -----
    S.set_entry_point("pre_process")
    S.add_edge("pre_process", "ingest_and_segment")
    S.add_edge("ingest_and_segment", "review_segment")
    S.add_edge("review_segment", "annotate_and_normalize")
    S.add_edge("annotate_and_normalize", "review_normalization")
    S.add_edge("review_normalization", "concept_clinical")
    S.add_edge("concept_clinical", "review_concept")
    S.add_edge("review_concept", "snomed_processing")
    S.add_edge("snomed_processing", "review_snomed")
    S.add_edge("review_snomed", END)

    return S.compile()

# ---------- roteador ----------
def router(state: ChatState) -> str:
    intent = (state.get("last_intent") or "conversa").strip()
    # Se o nó router_slots marcou pronto para pipeline
    if intent in ("pipeline_ready", "pipeline_auto"):
        return "pipeline"
    # Se usuário pediu pipeline mas ainda faltam slots, volte ao chat p/ instruir
    if intent in ("faltam_slots", "erro"):
        return "chat"
    # Se o usuário acabou de pedir anon e confirmamos (anon_ok), esperamos o /pipeline_executar
    if intent in ("anon_ok",):
        return "chat"
    # Qualquer outro caso: conversa
    return "chat"

def should_continue_chat(state: ClinicalProcessState) -> str:
    intent = state.get("last_intent", "conversa")
    if intent in ("pipeline_ready", "pipeline_auto"):
        return "process_pipeline"
    if intent == "conversa":
        return "respond_chat"
    if intent in ("faltam_slots", "erro"):
        return "respond_error"
    return "respond_chat"

def build_agent():
    g = StateGraph(ClinicalProcessState)
    clinical_sub = build_clinical_subgraph()

    g.add_node("chat", chat_node)
    g.add_node("parse", parse_and_classify)
    g.add_node("route_slots", router_slots)
    g.add_node("respond_chat", lambda s: s)
    g.add_node("respond_error", lambda s: s)
    g.add_node("clinical_pipeline", clinical_sub)
    g.add_node("post_pipeline", post_pipeline_handler)  # ← ADICIONE AQUI

    g.set_entry_point("chat")
    g.add_edge("chat", "parse")
    g.add_edge("parse", "route_slots")
    
    g.add_conditional_edges(
        "route_slots",
        should_continue_chat,
        {
            "process_pipeline": "clinical_pipeline",
            "respond_chat": "respond_chat",
            "respond_error": "respond_error",
        }
    )
    
    # ← MUDE ESTA LINHA
    g.add_edge("clinical_pipeline", "post_pipeline")  # pipeline → post_pipeline (não direto para END)
    g.add_edge("post_pipeline", END)  # post_pipeline → END
    g.add_edge("respond_chat", END)
    g.add_edge("respond_error", END)
    
    return g.compile()

@traceable(name="Post-Pipeline Handler")
def post_pipeline_handler(state: ClinicalProcessState) -> ClinicalProcessState:
    """Extract clinical_results and format response for chat."""
    try:
        results = state.get("clinical_results", [])
        chunks = state.get("chunks", [])
        
        if not results or not chunks:
            summary = "Pipeline sem resultados. Verifique os dados de entrada."
            state["messages"] = [AIMessage(content=summary)]
            return state
        
        # Formata saída com estrutura
        postcoord_results = [
            {
                "texto_original": c.get("raw"),
                "texto_normalizado": c.get("normalized"),
                "expressao_snomed": c.get("postcoord"),
                "status": c.get("status")
            }
            for c in chunks
        ]
        
        summary = f"""✅ Pipeline concluído com sucesso!

Itens processados: {len(postcoord_results)}

Resultados disponíveis para download/visualização.

Próximos passos:
- Use /nova_analise para processar outro texto
- Use /exportar para baixar resultados"""
        
        state["messages"] = [AIMessage(content=summary)]
        state["clinical_results"] = postcoord_results  # Guarde estruturado
        
    except Exception as e:
        print(f"[ERROR] Post-pipeline: {e}")
        state["messages"] = [AIMessage(content=f"Erro ao processar resultados: {str(e)}")]
    
    return state

agent = build_agent()

def normalize_session_id(s: str) -> str:
    return (s or "web:anon").replace(" ", "_")[:64]
