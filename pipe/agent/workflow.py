#workflow.py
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
from pipe.agent.state import ClinicalState
from pipe.agent.prompts import (NORMALIZE_PROMPT)
from pipe.agent.constants import (FHIR_CATEGORY_TO_RESOURCE)
from langsmith import traceable
# segmentation function
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_experimental.text_splitter import SemanticChunker
# simple and  special tools 
from .embeddings import search_snomed
from .concept_guard import anchor_concepts_to_text
from .clinical_context import apply_context_to_chunk, build_entities_from_anchored_concepts
from .persistence import persist_pipeline_state
from .runtime_status import mark_stage, save_run_result, trace_call
from .tools import (
    postcoord_sn,
    intl_clinical_terms,
    expand_medical_terms,
    infer_clinical_category,
    clean_anon,
    anon_chat_phi,
    ler_e_segmentar,
    segmentar_em_blocos_ia,
)

import os
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

if not OPENAI_API_KEY:
    raise RuntimeError("OPENAI_API_KEY não configurada no ambiente")

llm = ChatOpenAI(
    model=os.getenv("ANON_MODEL", os.getenv("MODEL", "gpt-4o-mini")),
    temperature=0.0,
    api_key=OPENAI_API_KEY
)

_KNOWN_SECTION_TITLES = {
    "PREVIO",
    "PRÉVIO",
    "HDA",
    "HMA",
    "ATUAL",
    "SUBJETIVO",
    "OBJETIVO",
    "IMPRESSAO",
    "IMPRESSÃO",
    "CONDUTA",
    "PLANO",
    "CULTURAIS",
    "ATB",
    "INVASOES",
    "INVASÕES",
    "MUC",
    "S",
    "O",
    "A",
    "P",
}


def _normalize_heading_token(line: str) -> str:
    token = (line or "").strip()
    token = re.sub(r"^#+\s*", "", token)
    token = token.rstrip(":").strip()
    return token.upper()


def _is_structural_heading(line: str) -> bool:
    if not isinstance(line, str):
        return False
    stripped = line.strip()
    if not stripped:
        return False
    normalized = _normalize_heading_token(stripped)
    if normalized in _KNOWN_SECTION_TITLES:
        return True
    # Títulos curtos em caixa alta com ':' tendem a ser cabeçalho estrutural.
    if stripped.endswith(":") and len(stripped) <= 40 and stripped.upper() == stripped:
        return True
    return False


def _fallback_split_blocks(segmented_lines: list[str]) -> list[dict]:
    blocks: list[dict] = []
    current_title: str | None = None
    current_lines: list[str] = []

    def flush_current() -> None:
        nonlocal current_title, current_lines
        if current_title and current_lines:
            blocks.append({
                "titulo_detectado": current_title,
                "linhas": current_lines,
            })
        current_title = None
        current_lines = []

    for line in segmented_lines:
        if _is_structural_heading(line):
            flush_current()
            current_title = line.strip().rstrip(":").strip()
            continue

        if current_title is None:
            # Ignora texto solto antes do primeiro cabeçalho estrutural.
            if line.strip():
                current_title = "INICIO"
                current_lines.append(line)
            continue

        current_lines.append(line)

    flush_current()
    return blocks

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
    mark_stage(state.get("session_id"), "preprocess", "Pré-processando texto clínico")
    # 1. Validação de entrada
    clinical_text = (state.get("clinical_text_raw") or "").strip()
    if not clinical_text:
        raise ValueError("clinical_text_raw está vazio.")
    
    # 2. Segmentação física de linhas (Regex/Geralmente infalível)
    segmented_lines = trace_call(
        state.get("session_id"),
        "preprocess",
        "ler_e_segmentar",
        lambda: ler_e_segmentar.invoke({"texto": clinical_text}),
    )
   
    # 3. Tentativa de segmentação por IA
    try:
        structured_blocks_response = trace_call(
            state.get("session_id"),
            "preprocess",
            "segmentar_em_blocos_ia",
            lambda: segmentar_em_blocos_ia.invoke({"lista_linhas": segmented_lines}) or {},
        )
        
        # Extrai os blocos da resposta
        blocos = structured_blocks_response.get("blocos", [])
        
        # LOG DE DEBUG: Se a IA respondeu mas não trouxe blocos
        if not blocos:
            print("⚠️ Tool segmentar_em_blocos_ia retornou sucesso mas sem blocos.")
            
    except Exception as e:
        print(f"Erro crítico na Tool de IA: {e}")
        blocos = []
   
    # 4. ESTRATÉGIA DE FALLBACK ESTRUTURAL
    # Se 'blocos' estiver vazio (por erro ou resposta vazia da IA),
    # resegmenta deterministicamente por títulos estruturais.
    if not blocos:
        print("🚀 Aplicando fallback estrutural por títulos clínicos.")
        blocos = _fallback_split_blocks(segmented_lines)

    # Último recurso para não interromper pipeline: mantém sem 'Geral'.
    if not blocos:
        first_non_empty = next((line for line in segmented_lines if line.strip()), "INICIO")
        blocos = [{"titulo_detectado": first_non_empty.strip(), "linhas": segmented_lines}]
   
    # 5. Atualização do estado
    state["blocos"] = blocos
    
    # Salvamos para conferência
    save_partial_state_to_file(state, "preprocess")
   
    return state
# ok
@traceable(name="Anonymize")
def anonymize(state: ClinicalState) -> ClinicalState:
    mark_stage(state.get("session_id"), "anonymize", "Anonimizando PHI")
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

        result = trace_call(
            state.get("session_id"),
            "anonymize",
            f"anon_chat_phi:block_{len(anonymized_blocks)}",
            lambda: anon_chat_phi.invoke({"text": texto_bloco}) or {},
            metadata={"titulo_detectado": titulo},
        )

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
    mark_stage(state.get("session_id"), "segment", "Segmentando em chunks semânticos")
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
    # Em produção, se embeddings falhar por conexão, fazemos fallback sem derrubar a pipeline.
    use_semantic_chunker = (os.getenv("USE_SEMANTIC_CHUNKER", "true").strip().lower() in {"1", "true", "yes", "on"})
    semantic_splitter = None
    if use_semantic_chunker:
        try:
            semantic_splitter = SemanticChunker(
                OpenAIEmbeddings(api_key=OPENAI_API_KEY),
                breakpoint_threshold_type="percentile"
            )
        except Exception as e:
            print(f"⚠️ SemanticChunker indisponível, usando fallback recursivo: {e}")
    
    processed_chunks = []
    chunk_id = 0

    for bloco in blocos:
        titulo = bloco.get("titulo_detectado", "Geral")
        linhas_bloco = bloco.get("linhas", [])
        
        # Limpa PHI (Usa sua tool)
        texto_limpo = trace_call(
            state.get("session_id"),
            "segment",
            f"clean_anon:block_{chunk_id}",
            lambda: clean_anon.invoke({"linhas": linhas_bloco, "phi_map": phi_map}),
            metadata={"titulo_detectado": titulo},
        )
        
        if not texto_limpo.strip():
            continue

        # --- ETAPA HÍBRIDA ---
        
        # A. Primeiro passamos o Recursive para "unificar" linhas quebradas
        # e transformar o blocão em uma lista de strings menores e limpas
        fragmentos = recursive_cleaner.split_text(texto_limpo)
        
        # B. Unimos os fragmentos com um espaço simples (removendo os \n indesejados)
        texto_normalizado = " ".join([f.strip() for f in fragmentos if f.strip()])
        
        # C. Se SemanticChunker estiver disponível, usa chunk semântico.
        # Caso contrário, ou se falhar por conexão, cai no fallback recursivo.
        try:
            if semantic_splitter is not None:
                splits_semanticos = trace_call(
                    state.get("session_id"),
                    "segment",
                    f"semantic_chunker:block_{chunk_id}",
                    lambda: semantic_splitter.split_text(texto_normalizado),
                    metadata={"mode": "semantic"},
                )
            else:
                splits_semanticos = trace_call(
                    state.get("session_id"),
                    "segment",
                    f"recursive_chunker:block_{chunk_id}",
                    lambda: recursive_cleaner.split_text(texto_normalizado),
                    metadata={"mode": "recursive"},
                )
        except Exception as e:
            print(f"⚠️ Falha no chunk semântico, aplicando fallback recursivo: {e}")
            splits_semanticos = trace_call(
                state.get("session_id"),
                "segment",
                f"recursive_chunker_fallback:block_{chunk_id}",
                lambda: recursive_cleaner.split_text(texto_normalizado),
                metadata={"mode": "fallback"},
            )

        if not splits_semanticos:
            splits_semanticos = [texto_normalizado]
        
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
                "concepts_text": "",
                "concepts_raw": "",
                "concepts_anchored": [],
                "concepts_audit": [],
                "clinical_entities": [],
                "context_debug": {},
                "context_metrics": {},
                "fhir_structured": {},
                "primary_snomed": {},
                "snomed_audit": [],
                "status": "segmented",
                "error": None
            })
            chunk_id += 1

    state["chunks"] = processed_chunks
    save_partial_state_to_file(state, "segment")
    return state
# ok
@traceable(name="Normalize")
def normalize(state: ClinicalState) -> ClinicalState:
    mark_stage(state.get("session_id"), "normalize", "Normalizando termos clínicos")
    """
    Nodo que expande siglas e normaliza o texto e os títulos dos parágrafos.
    """
    chunks = state.get("chunks", [])
    
    for chunk in chunks:
        # 1. Expandir o parágrafo (ex: "HDA" -> "História da Doença Atual")
        if chunk.get("paragrafo"):
            # Aplicamos a expansão também ao título do parágrafo
            paragrafo_expandido = trace_call(
                state.get("session_id"),
                "normalize",
                f"expand_medical_terms:paragrafo:chunk_{chunk.get('id', 0)}",
                lambda: expand_medical_terms.invoke(chunk["paragrafo"]),
            )
            chunk["paragrafo"] = paragrafo_expandido

        # 2. Expandir o corpo do texto (anon)
        if chunk.get("anon"):
            texto_normalizado = trace_call(
                state.get("session_id"),
                "normalize",
                f"expand_medical_terms:anon:chunk_{chunk.get('id', 0)}",
                lambda: expand_medical_terms.invoke(chunk["anon"]),
            )
            chunk["normalized"] = texto_normalizado
            chunk["status"] = "normalized"
        else:
            chunk["normalized"] = chunk.get("anon", "")

    state["chunks"] = chunks
    save_partial_state_to_file(state, "normalize")
    return state
# ok
# Level 4 Record-keeping and Data Exchange for the healthcare process
@traceable(name="Categorize")
def categorize(state: ClinicalState) -> ClinicalState:
    mark_stage(state.get("session_id"), "categorize", "Classificando categorias clínicas")
    chunks = state.get("chunks", [])
    
    for chunk in chunks:
        # Só categoriza se houver conteúdo e ainda não tiver sido categorizado
        if chunk.get("anon") and not chunk.get("clinical_category"):
            categoria = trace_call(
                state.get("session_id"),
                "categorize",
                f"infer_clinical_category:chunk_{chunk.get('id', 0)}",
                lambda: infer_clinical_category.invoke(chunk["anon"]),
            )
            
            chunk["clinical_category"] = categoria
            chunk["status"] = "categorized"
            
    state["chunks"] = chunks
    save_partial_state_to_file(state, "categorize")
    return state
# ok
@traceable(name="Concepts")
def concepts(state: Dict[str, Any]) -> Dict[str, Any]:
    mark_stage(state.get("session_id"), "concepts", "Extraindo conceitos clínicos")
    """
    Nodo que identifica termos clínicos internacionais (estilo SNOMED CT)
    apenas para chunks das categorias Clinical e Diagnostics.
    """
    chunks = state.get("chunks", [])
    if not chunks:
        return state

    # Categorias alvo para extração de conceitos técnicos
    target_categories = ["Clinical", "Diagnostics"]

    for chunk in chunks:
        categoria = chunk.get("clinical_category", "")
        
        # Só extraímos conceitos se for das categorias alvo e houver texto normalizado
        if categoria in target_categories and chunk.get("normalized"):
            try:
                # Chamamos a tool passando o texto já normalizado (sem siglas)
                # O texto normalizado facilita muito a identificação correta pela IA
                raw_terms = trace_call(
                    state.get("session_id"),
                    "concepts",
                    f"intl_clinical_terms:chunk_{chunk.get('id', 0)}",
                    lambda: intl_clinical_terms.invoke({"text": chunk["normalized"], "max_terms": 8}),
                )

                anchored = anchor_concepts_to_text(
                    chunk.get("normalized") or chunk.get("anon") or "",
                    raw_terms,
                )

                chunk["concepts_raw"] = raw_terms
                chunk["concepts_anchored"] = anchored["accepted"]
                chunk["concepts_audit"] = anchored["audit"]
                chunk["concepts_text"] = anchored["concepts_text"]
                chunk["status"] = "concepts_extracted"
            except Exception as e:
                chunk["error"] = f"Erro na extração de conceitos: {str(e)}"
                chunk["concepts_raw"] = ""
                chunk["concepts_anchored"] = []
                chunk["concepts_audit"] = []
                chunk["concepts_text"] = ""
        else:
            # Para categorias não clínicas, mantemos vazio ou fallback
            chunk["concepts_text"] = ""

    # Atualiza o estado com os chunks processados
    state["chunks"] = chunks
    
    # Salva o progresso para conferência (debug)
    save_partial_state_to_file(state, "concepts")
    
    return state
# Não implementado
@traceable(name="Structure")
def structure(state: ClinicalState) -> ClinicalState:
    mark_stage(state.get("session_id"), "structure", "Estruturando recursos clínicos")
    chunks = state.get("chunks", [])
    aggregate = {
        "total_entities": 0,
        "reviewed_entities": 0,
        "review_rate": 0.0,
        "scope_errors": 0,
        "assertion_conflicts": 0,
        "fhir_blocked_count": 0,
    }

    for index, chunk in enumerate(chunks):
        if chunk.get("clinical_category") not in ["Clinical", "Diagnostics"]:
            continue
        if not (chunk.get("clinical_entities") or chunk.get("concepts_anchored")):
            chunk["clinical_entities"] = []
            chunk["context_debug"] = {"cues": [], "decisions": []}
            chunk["context_metrics"] = {
                "total_entities": 0,
                "reviewed_entities": 0,
                "review_rate": 0.0,
                "scope_errors": 0,
                "assertion_conflicts": 0,
                "fhir_blocked_count": 0,
            }
            continue

        enriched_chunk = apply_context_to_chunk(chunk)
        enriched_chunk["status"] = "fhir_structured"
        chunks[index] = enriched_chunk

        metrics = enriched_chunk.get("context_metrics") or {}
        for key in ["total_entities", "reviewed_entities", "scope_errors", "assertion_conflicts", "fhir_blocked_count"]:
            aggregate[key] += int(metrics.get(key) or 0)

    if aggregate["total_entities"]:
        aggregate["review_rate"] = aggregate["reviewed_entities"] / aggregate["total_entities"]

    metadata = dict(state.get("processing_metadata") or {})
    metadata["context_metrics"] = aggregate
    state["processing_metadata"] = metadata
    state["chunks"] = chunks
    save_partial_state_to_file(state, "structure")
    return state # Sempre retorne o state!
# ok
@traceable(name="Snomed")
def snomed(state: ClinicalState) -> ClinicalState:
    mark_stage(state.get("session_id"), "snomed", "Codificando conceitos em SNOMED")
    chunks = state.get("chunks", [])
    if not chunks:
        return state

    for chunk in chunks:
        # Filtramos categorias clínicas
        if chunk.get("clinical_category") in ["Clinical", "Diagnostics"]:
            entities = chunk.get("clinical_entities") or []
            if not entities and chunk.get("concepts_anchored"):
                entities = build_entities_from_anchored_concepts(chunk)
                chunk["clinical_entities"] = entities

            snomed_codings = []
            snomed_audit = []

            for entity in entities:
                entity_id = str(entity.get("entity_id") or "")
                concept = str(entity.get("source_concept") or entity.get("normalized_text") or "").strip()
                source_span = entity.get("source_span") or {}
                if not source_span and entity.get("character_offsets"):
                    offsets = entity.get("character_offsets") or {}
                    try:
                        start = int(offsets.get("start", -1))
                        end = int(offsets.get("end", -1))
                    except (TypeError, ValueError):
                        start, end = -1, -1
                    source_text = (chunk.get("normalized") or chunk.get("anon") or "")[start:end] if start >= 0 and end > start else ""
                    source_span = {"text": source_text, "start": start, "end": end}
                    entity["source_span"] = source_span
                try:
                    span_start = int(source_span.get("start", -1))
                    span_end = int(source_span.get("end", -1))
                except (TypeError, ValueError):
                    span_start, span_end = -1, -1
                if not concept or not source_span.get("text") or span_start < 0 or span_end <= span_start:
                    snomed_audit.append({
                        "entity_id": entity_id,
                        "concept": concept,
                        "accepted": False,
                        "reason": "missing_anchored_source_span",
                    })
                    continue
                try:
                    # 1. Busca no banco (Retorna lista de dicts: [{'conceptId': ...}, ...])
                    search_results = trace_call(
                        state.get("session_id"),
                        "snomed",
                        f"search_snomed:chunk_{chunk.get('id', 0)}",
                        lambda: search_snomed(concept, k=1),
                        metadata={"entity_id": entity_id, "concept": concept, "source_span": source_span},
                    )

                    if not search_results:
                        entity["snomed_candidates"] = []
                        entity["selected_snomed"] = {"code": None, "display": None}
                        entity["requires_human_review"] = True
                        reason = entity.get("review_reason")
                        entity["review_reason"] = (
                            f"{reason};missing_snomed_candidate" if reason else "missing_snomed_candidate"
                        )
                        entity["blocking_reason"] = entity.get("blocking_reason") or "missing_snomed_candidate"
                        entity["fhir_mapping"] = {
                            **(entity.get("fhir_mapping") or {}),
                            "resource_type": None,
                            "blocking_reason": entity["blocking_reason"],
                        }
                        snomed_audit.append({
                            "entity_id": entity_id,
                            "concept": concept,
                            "source_span": source_span,
                            "accepted": False,
                            "reason": "missing_snomed_candidate",
                        })
                        continue
                    
                    # 2. Chama a tool passando o conceito e a LISTA de dicionários
                    final_mapping = trace_call(
                        state.get("session_id"),
                        "snomed",
                        f"postcoord_sn:chunk_{chunk.get('id', 0)}",
                        lambda: postcoord_sn.invoke({
                            "original_concept": concept,
                            "precoord_chunks": search_results
                        }),
                        metadata={"entity_id": entity_id, "concept": concept, "source_span": source_span},
                    )

                    final_mapping["entity_id"] = entity_id
                    final_mapping["source_span"] = source_span
                    final_mapping["source_concept"] = concept
                    final_mapping["assertion_status"] = entity.get("assertion_status")
                    snomed_codings.append(final_mapping)
                    entity["snomed_candidates"] = [
                        {
                            "code": str(candidate.get("conceptId", "")),
                            "display": concept,
                            "match_type": "approximate",
                            "score": None,
                        }
                        for candidate in search_results
                    ]
                    entity["selected_snomed"] = {
                        "code": final_mapping.get("code"),
                        "display": final_mapping.get("display"),
                        "full": final_mapping.get("full"),
                        "entity_id": entity_id,
                    }
                    snomed_audit.append({
                        "entity_id": entity_id,
                        "concept": concept,
                        "source_span": source_span,
                        "accepted": True,
                        "assertion_status": entity.get("assertion_status"),
                        "code": final_mapping.get("code"),
                    })
                    
                except Exception as e:
                    print(f"Erro no termo '{concept}': {e}")
                    snomed_audit.append({
                        "entity_id": entity_id,
                        "concept": concept,
                        "source_span": source_span,
                        "accepted": False,
                        "reason": str(e),
                    })
                    continue

            # 3. Atualização do Chunk
            chunk["primary_snomed"] = {
                "codings": snomed_codings,
                "count": len(snomed_codings)
            }
            chunk["snomed_audit"] = snomed_audit
            chunk["clinical_entities"] = entities
            if isinstance(chunk.get("fhir_structured"), dict):
                chunk["fhir_structured"]["clinical_entities"] = entities
            chunk["status"] = "snomed_coded"

    state["chunks"] = chunks
    save_partial_state_to_file(state, "snomed")
    return state

# Não implementado
@traceable(name="Fhir")
def fhir(state: ClinicalState) -> ClinicalState:
    mark_stage(state.get("session_id"), "fhir", "Gerando bundle FHIR e persistindo estado")
    persistence_result = trace_call(
        state.get("session_id"),
        "fhir",
        "persist_pipeline_state",
        lambda: persist_pipeline_state(state),
    )
    metadata = dict(state.get("processing_metadata") or {})
    metadata["persistence"] = persistence_result
    state["processing_metadata"] = metadata
    save_run_result(state.get("session_id"), dict(state))
    if not bool(persistence_result.get("ok")):
        reason = str(persistence_result.get("reason") or "unknown_reason")
        error = str(persistence_result.get("error") or "")
        detail = f"persist_pipeline_state falhou: {reason}"
        if error:
            detail = f"{detail} | {error}"
        raise RuntimeError(detail)
    save_partial_state_to_file(state, "fhir")
    return state
