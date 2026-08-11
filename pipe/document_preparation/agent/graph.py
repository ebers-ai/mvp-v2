from __future__ import annotations

import logging
import os
import re
from typing import Any
from typing_extensions import TypedDict

from langchain_experimental.text_splitter import SemanticChunker
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langgraph.graph import END, StateGraph

from .tools import anon_chat_phi, clean_anon, ler_e_segmentar, segmentar_em_blocos_ia

logger = logging.getLogger(__name__)


class DocumentPreparationState(TypedDict, total=False):
    run_id: str
    document_id: str
    correlation_id: str
    clinical_text_raw: str
    clinical_text: str
    blocos: list[dict[str, Any]]
    source_blocos: list[dict[str, Any]]
    phi_map: dict[str, str]
    prompt_overrides: dict[str, str]
    chunks: list[dict[str, Any]]
    prepared_text: str
    status: str
    anonymization_skipped: bool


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
    stripped = str(line or "").strip()
    if not stripped:
        return False
    normalized = _normalize_heading_token(stripped)
    if normalized in _KNOWN_SECTION_TITLES:
        return True
    return stripped.endswith(":") and len(stripped) <= 40 and stripped.upper() == stripped


def _fallback_split_blocks(segmented_lines: list[str]) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = []
    current_title: str | None = None
    current_lines: list[str] = []

    def flush_current() -> None:
        nonlocal current_title, current_lines
        if current_title and current_lines:
            blocks.append({"titulo_detectado": current_title, "linhas": current_lines})
        current_title = None
        current_lines = []

    for line in segmented_lines:
        if _is_structural_heading(line):
            flush_current()
            current_title = line.strip().rstrip(":").strip()
            continue
        if current_title is None:
            if line.strip():
                current_title = "INICIO"
                current_lines.append(line)
            continue
        current_lines.append(line)

    flush_current()
    return blocks


def _split_text(text: str, *, chunk_size: int = 150) -> list[str]:
    pieces: list[str] = []
    current = ""
    for raw_piece in re.split(r"(\n\n|\n|\. )", text):
        piece = raw_piece.strip()
        if not piece:
            continue
        candidate = f"{current} {piece}".strip() if current else piece
        if len(candidate) <= chunk_size:
            current = candidate
            continue
        if current:
            pieces.append(current)
        current = piece
    if current:
        pieces.append(current)
    return pieces or [text]


def _semantic_splitter():
    if os.getenv("USE_SEMANTIC_CHUNKER", "true").strip().lower() not in {"1", "true", "yes", "on"}:
        return None
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        return None
    try:
        from langchain_openai import OpenAIEmbeddings

        return SemanticChunker(OpenAIEmbeddings(api_key=api_key), breakpoint_threshold_type="percentile")
    except Exception:
        return None


def _recursive_cleaner():
    return RecursiveCharacterTextSplitter(
        chunk_size=150,
        chunk_overlap=0,
        separators=["\n\n", "\n", ". "],
    )


def _recursive_split(text: str, cleaner: Any) -> list[str]:
    if cleaner is None:
        return _split_text(text)
    return cleaner.split_text(text)


_ENTRY_LABEL_RE = re.compile(r"^([A-ZÀ-Ý][A-ZÀ-Ýa-zà-ÿ0-9º°/\-\s]{0,28}):\s?")


def _is_entry_boundary(line: str) -> bool:
    """Detecta o início de uma entrada clínica atômica dentro de um bloco.

    Cobre tanto marcadores '#' quanto rótulos de campo como 'AR:', 'ACV:',
    'HDA 29/10:' etc. — esses marcadores podem aparecer em linhas próprias,
    sem '#', então não dá para depender só dele.
    """
    stripped = str(line or "").strip()
    if not stripped:
        return False
    if stripped.startswith("#"):
        return True
    return bool(_ENTRY_LABEL_RE.match(stripped))


def _group_lines_into_entries(lines: list[str]) -> list[list[int]]:
    """Agrupa índices de linha em entradas atômicas, nunca fundindo duas
    entradas marcadas em um único grupo. Linhas de continuação (sem marcador
    de fronteira) permanecem associadas à entrada anterior."""
    groups: list[list[int]] = []
    current: list[int] = []
    for idx, line in enumerate(lines):
        if current and _is_entry_boundary(line):
            groups.append(current)
            current = [idx]
        else:
            current.append(idx)
    if current:
        groups.append(current)
    return groups


def normalize_preserving_lines(text: str) -> str:
    """Normaliza espaços dentro de cada linha sem achatar a quebra de linha
    original em espaço — substitui o antigo ' '.join(text.split())."""
    normalized_lines = [" ".join(line.split()) for line in str(text or "").splitlines()]
    return "\n".join(line for line in normalized_lines if line)


def _prompt_override(state: DocumentPreparationState, key: str) -> str | None:
    overrides = state.get("prompt_overrides") or {}
    if not isinstance(overrides, dict):
        return None
    value = overrides.get(key)
    return str(value) if value else None


def _normalize_phi_key(key: Any) -> str:
    return str(key or "").strip().removeprefix("<").removesuffix(">")


def _reindex_phi_placeholders(
    redacted_text: str,
    phi_map: dict[str, Any],
    next_index: int,
) -> tuple[str, dict[str, str], int]:
    normalized_map = {_normalize_phi_key(key): str(value) for key, value in (phi_map or {}).items()}
    local_to_global: dict[str, str] = {}

    def replace_phi(match: re.Match[str]) -> str:
        nonlocal next_index
        local_key = match.group(1)
        if local_key not in local_to_global:
            local_to_global[local_key] = f"PHI_{next_index:04d}"
            next_index += 1
        return f"<{local_to_global[local_key]}>"

    rewritten = re.sub(r"<(PHI_\d+)>", replace_phi, redacted_text or "")
    remapped = {
        global_key: normalized_map[local_key]
        for local_key, global_key in local_to_global.items()
        if local_key in normalized_map
    }
    return rewritten, remapped, next_index


def preprocess(state: DocumentPreparationState) -> DocumentPreparationState:
    clinical_text = (state.get("clinical_text_raw") or "").strip()
    if not clinical_text:
        raise ValueError("clinical_text_raw está vazio")
    segmented_lines = ler_e_segmentar.invoke({"texto": clinical_text})
    segment_payload: dict[str, Any] = {"lista_linhas": segmented_lines}
    segment_prompt = _prompt_override(state, "document_preparation.segmentar_em_blocos")
    if segment_prompt:
        segment_payload["prompt_override"] = segment_prompt
    structured = segmentar_em_blocos_ia.invoke(segment_payload) or {}
    blocos = structured.get("blocos") or []
    if not blocos:
        blocos = _fallback_split_blocks(segmented_lines)
    if not blocos:
        first = next((line for line in segmented_lines if line.strip()), "INICIO")
        blocos = [{"titulo_detectado": first.strip(), "linhas": segmented_lines}]
    state["blocos"] = blocos
    state["source_blocos"] = [
        {
            "titulo_detectado": bloco.get("titulo_detectado", ""),
            "linhas": [str(line) for line in bloco.get("linhas", [])],
            "source_text": "\n".join(str(line) for line in bloco.get("linhas", [])),
        }
        for bloco in blocos
    ]
    state["status"] = "preprocessed"
    return state


def _skip_anonymization() -> bool:
    """Somente para dado ja anonimizado na origem (ex.: BraTeCA). NUNCA ativar
    com prontuario real de paciente: sem esse no, o texto segue sem redacao
    de PHI ate as chamadas de LLM downstream (categorize/normalize/extracao),
    inclusive as que saem para a API da OpenAI."""
    return os.getenv("SKIP_ANONYMIZATION", "false").strip().lower() in {"1", "true", "yes", "on"}


def anonymize(state: DocumentPreparationState) -> DocumentPreparationState:
    if _skip_anonymization():
        logger.warning(
            "SKIP_ANONYMIZATION ativo - pulando redacao de PHI. Uso valido apenas com dado ja "
            "anonimizado na origem (ex.: BraTeCA). NAO usar com prontuario real de paciente."
        )
        passthrough_blocks: list[dict[str, Any]] = []
        for bloco in state.get("blocos", []):
            source_linhas = [str(line) for line in bloco.get("linhas", [])]
            passthrough_blocks.append(
                {
                    "titulo_detectado": bloco.get("titulo_detectado", ""),
                    "linhas": list(source_linhas),
                    "source_linhas": source_linhas,
                    "source_text": "\n".join(source_linhas),
                }
            )
        state["blocos"] = passthrough_blocks
        state["phi_map"] = {}
        state["clinical_text"] = "\n".join("\n".join(bloco["linhas"]) for bloco in passthrough_blocks)
        state["status"] = "anonymized"
        state["anonymization_skipped"] = True
        return state

    anonymized_blocks: list[dict[str, Any]] = []
    global_phi_map: dict[str, str] = {}
    next_phi_index = 1
    for bloco in state.get("blocos", []):
        titulo = bloco.get("titulo_detectado", "")
        source_linhas = [str(line) for line in bloco.get("linhas", [])]
        source_text = "\n".join(source_linhas)
        anon_payload: dict[str, Any] = {"text": source_text}
        anon_prompt = _prompt_override(state, "document_preparation.anon_chat_phi")
        if anon_prompt:
            anon_payload["prompt_override"] = anon_prompt
        result = anon_chat_phi.invoke(anon_payload) or {}
        redacted_text, remapped_phi_map, next_phi_index = _reindex_phi_placeholders(
            str(result.get("redacted_text", source_text)),
            result.get("phi_map", {}),
            next_phi_index,
        )
        global_phi_map.update(remapped_phi_map)
        anonymized_blocks.append(
            {
                "titulo_detectado": titulo,
                "linhas": redacted_text.split("\n"),
                "source_linhas": source_linhas,
                "source_text": source_text,
            }
        )
    state["blocos"] = anonymized_blocks
    state["phi_map"] = global_phi_map
    state["clinical_text"] = "\n".join("\n".join(bloco["linhas"]) for bloco in anonymized_blocks)
    state["status"] = "anonymized"
    return state


def segment(state: DocumentPreparationState) -> DocumentPreparationState:
    recursive_cleaner = _recursive_cleaner()
    semantic_splitter = _semantic_splitter()
    processed_chunks: list[dict[str, Any]] = []
    chunk_id = 0
    for bloco in state.get("blocos", []):
        titulo = bloco.get("titulo_detectado", "Geral")
        linhas = bloco.get("linhas", [])
        source_linhas = bloco.get("source_linhas", linhas)
        entry_groups = _group_lines_into_entries(linhas)
        for entry_id, entry_line_indices in enumerate(entry_groups):
            entry_lines = [str(linhas[i]) for i in entry_line_indices if i < len(linhas)]
            entry_source_lines = [str(source_linhas[i]) for i in entry_line_indices if i < len(source_linhas)]

            texto_limpo = clean_anon.invoke({"linhas": entry_lines, "phi_map": state.get("phi_map", {})})
            texto_limpo = normalize_preserving_lines(texto_limpo)
            if not texto_limpo:
                continue
            source_text = normalize_preserving_lines("\n".join(entry_source_lines))

            # Cada entrada é segmentada isoladamente: o splitter nunca vê linhas
            # de duas entradas diferentes ao mesmo tempo, então não tem como
            # fundir '# Nega alergias' com a entrada seguinte, por exemplo.
            fragmentos_recursivos = _recursive_split(texto_limpo, recursive_cleaner)
            fragmentos_source = _recursive_split(source_text, recursive_cleaner) if source_text else []

            for fragment_index, fragment_text in enumerate(fragmentos_recursivos):
                texto_recursivo = normalize_preserving_lines(fragment_text)
                if not texto_recursivo:
                    continue
                source_fragment = (
                    fragmentos_source[fragment_index]
                    if fragment_index < len(fragmentos_source)
                    else source_text
                )
                source_fragment = normalize_preserving_lines(source_fragment)
                try:
                    if semantic_splitter is not None:
                        splits = semantic_splitter.split_text(texto_recursivo)
                    else:
                        splits = [texto_recursivo]
                except Exception:
                    splits = [texto_recursivo]
                if not splits:
                    splits = [texto_recursivo]
                for segment_text in splits:
                    final_text = normalize_preserving_lines(segment_text)
                    if not final_text:
                        continue
                    processed_chunks.append(
                        {
                            "id": chunk_id,
                            "paragrafo": titulo,
                            "entry_id": entry_id,
                            "raw": source_fragment,
                            "source_text": source_fragment,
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
                            "assertion_detection": {},
                            "fhir_structured": {},
                            "primary_snomed": {},
                            "snomed_audit": [],
                            "status": "segmented",
                            "error": None,
                        }
                    )
                    chunk_id += 1
    state["chunks"] = processed_chunks
    state["prepared_text"] = "\n\n".join(chunk["anon"] for chunk in processed_chunks if chunk.get("anon"))
    state["status"] = "segmented"
    return state


def persist_result(state: DocumentPreparationState) -> DocumentPreparationState:
    state["status"] = "completed"
    return state


def build_document_preparation_graph():
    graph = StateGraph(DocumentPreparationState)
    graph.add_node("preprocess", preprocess)
    graph.add_node("anonymize", anonymize)
    graph.add_node("segment", segment)
    graph.add_node("persist_result", persist_result)
    graph.set_entry_point("preprocess")
    graph.add_edge("preprocess", "anonymize")
    graph.add_edge("anonymize", "segment")
    graph.add_edge("segment", "persist_result")
    graph.add_edge("persist_result", END)
    return graph.compile()


agent = build_document_preparation_graph()


def run_document_preparation(state: dict[str, Any]) -> dict[str, Any]:
    return dict(agent.invoke(state))
