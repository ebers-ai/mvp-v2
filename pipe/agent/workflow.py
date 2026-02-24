from __future__ import annotations
from dotenv import load_dotenv 
load_dotenv() 
import os
import re
import json
import tempfile
from itertools import groupby
from typing import Dict, Any, Optional
from langchain_openai import ChatOpenAI
from langchain_openai import OpenAIEmbeddings
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage, AnyMessage
from langsmith import traceable
from pipe.agent.state import ClinicalState
from pipe.agent.prompts import (NORMALIZE_PROMPT)
from pipe.agent.constants import (FHIR_CATEGORY_TO_RESOURCE)

from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_experimental.text_splitter import SemanticChunker

from .embeddings import search_snomed
from .tools import (
    intl_clinical_terms,
    expand_medical_terms,
    infer_clinical_category,
    clean_anon,
    anon_chat_phi,
    ler_e_segmentar,
    segmentar_em_blocos_ia,
    _default_fhir_status,
)

MODEL_NAME = os.getenv("MODEL", "gpt-4o-mini")
llm = ChatOpenAI(model=MODEL_NAME, temperature=0)

def _get_last_human_text(messages: list[AnyMessage] | None) -> str:
    for msg in reversed(messages or []):
        if isinstance(msg, HumanMessage):
            return (msg.content or "").strip()
        if isinstance(msg, dict):
            msg_type = str(msg.get("type") or msg.get("role") or "").lower()
            if msg_type in {"human", "user"}:
                return str(msg.get("content") or "").strip()
    return ""

def _first_non_empty_line(text: str) -> str:
    for line in (text or "").splitlines():
        s = line.strip()
        if s:
            return s
    return ""

def save_partial_state_to_file(state: Dict[str, Any], stage: str) -> None:
    os.makedirs("debug_states", exist_ok=True)

    safe_state = {}

    for key, value in state.items():
        try:
            json.dumps(value)
            safe_state[key] = value
        except TypeError:
            # Converte objetos não serializáveis para string
            safe_state[key] = str(value)

    file_path = f"debug_states/{stage}.json"

    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(safe_state, f, ensure_ascii=False, indent=2)
        
# =============================================================================
# preprocess -> anonymize -> segment -> categorize -> normalize(só clinicos) -> 
# structure -> snomed -> fhir 
# =============================================================================
# ok
@traceable(name="PreProcess")
def preprocess(state: ClinicalState) -> ClinicalState:
    # Pego o input recebido
    clinical_text = (state.get("clinical_text_raw") or "").strip()
   # Se estiver vazio retorno a mensagem abaixo
    if not clinical_text:
        raise ValueError("clinical_text_raw está vazio.")
    
   # Existe texto? Sim -> utilizo a tool para retirar quebras de linha
    segmented_lines = ler_e_segmentar.invoke({
        "texto": clinical_text
    })
   
   # Aplico a tool para segmentar o texto em blocos 
    structured_blocks_response = segmentar_em_blocos_ia.invoke({
        "lista_linhas": segmented_lines
    }) or {}
   
    # Adiciono as mudanças na key blocos
    state["blocos"] = structured_blocks_response.get("blocos", [])
    save_partial_state_to_file(state, "preprocess")
   
    return state
# ok
@traceable(name="Anonymize")
def anonymize(state: ClinicalState) -> ClinicalState:
    blocos = state.get("blocos", [])
    
    if not blocos:
        return state

    anonymized_blocks = []
    global_phi_map = {}

    for bloco in blocos:
        print("BLOCOS NO ANON:", len(blocos))
        titulo = bloco.get("titulo_detectado", "")
        linhas = bloco.get("linhas", [])

        texto_bloco = "\n".join(linhas)

        result = anon_chat_phi.invoke({"text": texto_bloco}) or {}

        redacted_text = result.get("redacted_text", texto_bloco)
        phi_map = result.get("phi_map", {})

        global_phi_map.update(phi_map)

        novas_linhas = redacted_text.split("\n")

        anonymized_blocks.append({
            "titulo_detectado": titulo,
            "linhas": novas_linhas
        })

    state["blocos"] = anonymized_blocks
    state["phi_map"] = global_phi_map
    state["clinical_text"] = "\n".join(
        "\n".join(bloco["linhas"]) for bloco in anonymized_blocks
    )

    save_partial_state_to_file(state, "anonymize")

    return state
# ok
@traceable(name="Segment")
def segment(state: ClinicalState) -> ClinicalState:
    """
    Nodo híbrido: 
    1. Usa RecursiveSplitter para normalizar quebras de linha e limpar o texto.
    2. Usa SemanticChunker para agrupar as frases por contexto clínico.
    """
    blocos = state.get("blocos", [])
    phi_map = state.get("phi_map", {})
    
    # 1. Configurar o Splitter de "Limpeza" (Recursive)
    # Objetivo: Quebrar em parágrafos/frases e remover espaços inúteis
    recursive_cleaner = RecursiveCharacterTextSplitter(
        chunk_size=150,
        chunk_overlap=0,
        separators=["\n\n", "\n", ". "]
    )
    
    # 2. Configurar o Splitter Semântico (Refino)
    semantic_splitter = SemanticChunker(
        OpenAIEmbeddings(), 
        breakpoint_threshold_type="percentile" 
    )
    
    processed_chunks = []
    chunk_id = 0

    for bloco in blocos:
        titulo = bloco.get("titulo_detectado", "Geral")
        linhas_bloco = bloco.get("linhas", [])
        
        # Limpa PHI (Usa sua tool)
        texto_limpo = clean_anon.invoke({
            "linhas": linhas_bloco, 
            "phi_map": phi_map
        })
        
        if not texto_limpo.strip():
            continue

        # --- ETAPA HÍBRIDA ---
        
        # A. Primeiro passamos o Recursive para "unificar" linhas quebradas
        # e transformar o blocão em uma lista de strings menores e limpas
        fragmentos = recursive_cleaner.split_text(texto_limpo)
        
        # B. Unimos os fragmentos com um espaço simples (removendo os \n indesejados)
        texto_normalizado = " ".join([f.strip() for f in fragmentos if f.strip()])
        
        # C. Agora o SemanticChunker recebe um texto fluído, sem quebras aleatórias
        splits_semanticos = semantic_splitter.split_text(texto_normalizado)
        
        for segment_text in splits_semanticos:
            # Limpeza final de espaços duplos que podem ter sobrado
            final_text = " ".join(segment_text.split())
            
            processed_chunks.append({
                "id": chunk_id,
                "paragrafo": titulo,
                "raw": str(linhas_bloco), # Cast para string para evitar erros de serialização
                "anon": final_text,
                "normalized": "",
                "clinical_category": "",
                "fhir_structured": {},
                "primary_snomed": {},
                "status": "segmented",
                "error": None
            })
            chunk_id += 1

    state["chunks"] = processed_chunks
    save_partial_state_to_file(state, "segment")
    return state


    chunks = state.get("chunks", [])
    
    for chunk in chunks:
        # Só categoriza se houver conteúdo e ainda não tiver sido categorizado
        if chunk.get("anon") and not chunk.get("clinical_category"):
            categoria = infer_clinical_category.invoke(chunk["anon"])
            
            chunk["clinical_category"] = categoria
            chunk["status"] = "categorized"
            
    state["chunks"] = chunks
    save_partial_state_to_file(state, "categorize")
    return state
# ok
@traceable(name="Normalize")
def normalize(state: ClinicalState) -> ClinicalState:
    """
    Nodo que expande siglas e normaliza o texto dos chunks categorizados 
    como Clinical ou Diagnostics.
    """
    chunks = state.get("chunks", [])
    
    # Categorias que precisam de expansão de termos técnicos
    target_categories = ["Clinical", "Diagnostics"]
    
    for chunk in chunks:
        categoria = chunk.get("clinical_category", "")
        
        # Só normaliza se for das categorias alvo e tiver texto
        if categoria in target_categories and chunk.get("anon"):
            # Chamada da IA para expandir siglas
            texto_normalizado = expand_medical_terms.invoke(chunk["anon"])
            
            chunk["normalized"] = texto_normalizado
            chunk["status"] = "normalized"
        else:
            # Para outras categorias, o normalized é apenas o anon original
            chunk["normalized"] = chunk.get("anon", "")

    state["chunks"] = chunks
    save_partial_state_to_file(state, "normalize")
    return state
# ok
# Level 4 Record-keeping and Data Exchange for the healthcare process
@traceable(name="Categorize")
def categorize(state: ClinicalState) -> ClinicalState:
    chunks = state.get("chunks", [])
    
    for chunk in chunks:
        # Só categoriza se houver conteúdo e ainda não tiver sido categorizado
        if chunk.get("anon") and not chunk.get("clinical_category"):
            categoria = infer_clinical_category.invoke(chunk["anon"])
            
            chunk["clinical_category"] = categoria
            chunk["status"] = "categorized"
            
    state["chunks"] = chunks
    save_partial_state_to_file(state, "categorize")
    return state

@traceable(name="Concepts")
def concepts(state: Dict[str, Any]) -> Dict[str, Any]:
    pass

@traceable(name="Structure")
def structure(state: dict) -> dict:
    pass

@traceable(name="Snomed")
def snomed(state: dict) -> dict:
    pass

@traceable(name="Fhir")
def fhir(state: dict) -> dict:
    pass
