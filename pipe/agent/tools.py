from __future__ import annotations

# ---------------------------
# Imports padrão e terceiros
# ---------------------------
import os
import re
import json
from itertools import groupby
from pathlib import Path
from functools import lru_cache
from typing import Optional

import pdfplumber
from langchain.tools import tool
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import OpenAIEmbeddings
from langchain_experimental.text_splitter import SemanticChunker
from langchain_openai import ChatOpenAI

from pipe.agent.prompts import (
    ANON_CHAT_PHI_PROMPT_TEMPLATE,
    INTL_CLINICAL_TERMS_PROMPT_TEMPLATE,
    SEGMENTAR_EM_BLOCOS_IA_PROMPT_TEMPLATE,
)

from dotenv import load_dotenv

# Carrega as variáveis do arquivo .env
load_dotenv()

_llm = ChatOpenAI(model=os.getenv("ANON_MODEL", os.getenv("MODEL", "gpt-4o-mini")), temperature=0.0)

# ============================================================
# (NODE categorize/structure/fhir)
# ============================================================
@tool("infer_clinical_category")
def _infer_clinical_category(text: str) -> str:
    t = (text or "").lower()
    if not t:
        return "non_clinical"

    keyword_map = {
        "diagnosis": ["diagnos", "carcinoma", "cancer", "neoplas", "cid", "impress", "hipotese"],
        "symptom": ["dor", "febre", "tosse", "dispneia", "nausea", "vomito", "queixa", "sintoma"],
        "procedure": ["cirurg", "proced", "biops", "cateter", "intub", "drenagem"],
        "medication": ["mg", "comprim", "medica", "droga", "prescri", "dose", "tomar", "iv"],
        "exam_result": ["exame", "resultado", "laudo", "achado", "hemograma", "creatinina", "tc", "rm"],
        "family_history": ["historia familiar", "mae", "pai", "irmao", "hereditar"],
        "plan": ["conduta", "plano", "retorno", "acompanhar", "encaminhar"],
        "demographic": ["idade", "sexo", "masculino", "feminino", "nasc"],
    }
    for category, keywords in keyword_map.items():
        if any(k in t for k in keywords):
            return category
    return "non_clinical"


@tool("default_fhir_status")
def _default_fhir_status(resource_type: str) -> Optional[str]:
    if resource_type in {"Condition", "MedicationStatement"}:
        return "active"
    if resource_type in {"Procedure", "FamilyMemberHistory"}:
        return "completed"
    if resource_type == "Observation":
        return "final"
    if resource_type == "CarePlan":
        return "active"
    return None


# ============================================================
# (NODE preprocess)TOOL 1 — ler_e_segmentar
# ============================================================

@tool("ler_e_segmentar")
def ler_e_segmentar(caminho_arquivo: str) -> list[str]:
    """
    Lê um arquivo texto e segmenta por quebras de linha.
    Compacta múltiplas linhas vazias consecutivas em uma única linha vazia.
    """
    with open(caminho_arquivo, "r", encoding="utf-8") as f:
        texto = f.read()

    linhas = re.split(r"(?:\r\n|\r|\n)", texto)
    linhas = [l.strip() for l in linhas]

    resultado: list[str] = []
    for is_vazia, grupo in groupby(linhas, key=lambda x: x == ""):
        if is_vazia:
            resultado.append("")
        else:
            resultado.extend(grupo)

    return resultado

# ============================================================
# (NODE preprocess)TOOL 2 — segmentar_em_blocos_ia
# ============================================================
@tool("segmentar_em_blocos_ia")
def segmentar_em_blocos_ia(lista_linhas: list[str]) -> dict:
    """
    Agrupa linhas de prontuário em blocos clínicos coerentes usando LLM.
    Retorna JSON no formato {"blocos": [{"titulo_detectado": str, "linhas": list[str]}]}.
    """
    try:
        msg = _llm.bind(response_format={"type": "json_object"}).invoke(
            [
                SystemMessage(content=SEGMENTAR_EM_BLOCOS_IA_PROMPT_TEMPLATE),
                HumanMessage(content=json.dumps(lista_linhas, ensure_ascii=False)),
            ]
        )
        raw = (msg.content or "").strip()
        if isinstance(raw, list):
            raw = "".join(str(x) for x in raw)
        data = json.loads(raw) if isinstance(raw, str) else raw
        return data if isinstance(data, dict) else {"blocos": []}
    except Exception as e:
        return {"erro": str(e)}


# ============================================================
# (NODE anonymize)TOOL 1 — anon_chat_phi
# ============================================================

@tool("anon_chat_phi")
def anon_chat_phi(text: str) -> dict:
    """
    Anonimize o texto clínico substituindo QUALQUER PHI por <PHI_0001>, <PHI_0002>, ...
    NÃO anonimiza datas. Retorna também um mapa phi_map para futura desanonimização.

    Saída:
      {
        "redacted_text": str,
        "phi_map": dict[str, str]
      }
    """
    if not isinstance(text, str) or not text.strip():
        return {"redacted_text": "", "phi_map": {}}

    prompt = ANON_CHAT_PHI_PROMPT_TEMPLATE.format(text=text)

    try:
        resp = _llm.invoke([HumanMessage(content=prompt)])
        raw = (resp.content or "").strip()
        data = json.loads(raw)
        redacted = (data.get("redacted_text") or "").strip()
        phi_map = data.get("phi_map") or {}
        # sanity check
        if not isinstance(phi_map, dict):
            phi_map = {}
    except Exception as e:
        print("⚠️ ERRO NA ANONIMIZAÇÃO:", e)
        redacted, phi_map = "", {}

    return {"redacted_text": redacted, "phi_map": phi_map}

# ============================================================
# (NODE segment)TOOL 1 — 
# ============================================================
@tool("segment_text")
def segment_text(
    text: str,
    min_words: int = 3,
    max_chars: int = 180,
    breakpoint_type: str = "percentile",
    breakpoint_amount: float = 60.0,
) -> list[str]:
    """
    Pipeline:
      2) SemanticChunker para cortes coerentes (coarse)
      3) split clínico por frases + pseudo-delimitadores (: ; |) e cabeçalhos
      4) mescla/força corte por tamanho; remove vazios; sem '\\n'
    """
    if not isinstance(text, str) or not text.strip():
        return []
    # Marcar cabeçalhos e bullets ANTES de achatar
    HEADER_TERMS = [
        r"PRÉVIO", r"HDA(?:\s*\d{1,2}/\d{1,2})?", r"ATUAL",
        r"Subjetivo", r"Objetivo", r"Impress[aã]o", r"Conduta",
    ]
    marked = cleaned
    for ht in HEADER_TERMS:
        marked = re.sub(rf"(?i)\b{ht}\b\s*[:\-]?", r" <HDR_SPLIT> \g<0>:", marked)
    marked = re.sub(r"(?m)^\s*([#>\-\u2022])\s*", r" <BLT_SPLIT> \1 ", marked)

    # Achatar quebras reais
    marked = marked.replace("\r\n", " ").replace("\r", " ").replace("\n", " ")
    marked = re.sub(r"\s+", " ", marked).strip()

    # ---------- 2) Coarse cut por SemanticChunker (opcional) ----------
    use_semantic = os.getenv("USE_SEMANTIC_CHUNK", "1") == "1" and bool(os.getenv("OPENAI_API_KEY"))
    coarse_blocks: list[str] = []

    def _semantic_blocks(txt: str) -> list[str]:
        try:
            embeddings = OpenAIEmbeddings()
            splitter = SemanticChunker(
                embeddings,
                breakpoint_threshold_type=breakpoint_type,
                breakpoint_threshold_amount=breakpoint_amount,
            )
            docs = splitter.create_documents([txt])
            return [d.page_content for d in docs if (d.page_content or "").strip()]
        except Exception:
            return []

    if use_semantic and len(marked) > 400:
        # split preliminar por marcadores fortes para dar pistas ao semântico
        primaries = re.split(r"\s*<(?:HDR|BLT)_SPLIT>\s*", marked)
        for blk in primaries:
            blk = blk.strip()
            if not blk:
                continue
            sb = _semantic_blocks(blk)
            if sb:
                coarse_blocks.extend(sb)
            else:
                coarse_blocks.append(blk)
    else:
        coarse_blocks = re.split(r"\s*<(?:HDR|BLT)_SPLIT>\s*", marked)

    # ---------- 3) Refinamento clínico por frases/pseudo-delims ----------
    SENT_SEP = r'(?<=[.!?])\s+'           # frases “normais”
    PSEUDO_SEP = r'(?<=[;:])\s+| \| '     # pseudo-delimitadores clínicos
    words_total = len(marked.split())
    adaptive_min = min_words if words_total > 120 else max(3, min_words - 1)

    def _explode_block(block: str) -> list[str]:
        parts = re.split(SENT_SEP, block)
        refined: list[str] = []
        for p in parts:
            refined += re.split(PSEUDO_SEP, p)
        out = []
        for frag in refined:
            frag = re.sub(r"\s+", " ", frag).strip(" -;:| ")
            if len(frag.split()) >= adaptive_min:
                out.append(frag)
        return out

    candidates: list[str] = []
    for b in coarse_blocks:
        b = (b or "").strip()
        if not b:
            continue
        candidates.extend(_explode_block(b))

    # ---------- 4) Controle de tamanho / merges / force-split ----------
    def force_split_long(s: str) -> list[str]:
        # corta por ; : | - e por espaço próximo ao limite
        bits = re.split(r"\s*[;:\|\-]\s*", s)
        out = []
        for b in bits:
            b = b.strip()
            if not b:
                continue
            if len(b) <= max_chars:
                out.append(b)
            else:
                buf = b
                while len(buf) > max_chars:
                    cut = buf.rfind(" ", 0, max_chars)
                    if cut == -1:
                        cut = max_chars
                    out.append(buf[:cut].strip())
                    buf = buf[cut:].strip()
                if buf:
                    out.append(buf)
        return out

    # se veio “blocão” ou frases muito grandes, aplica split forçado
    normalized: list[str] = []
    for c in (candidates or [marked]):
        if len(c) > max_chars:
            normalized.extend(force_split_long(c))
        else:
            normalized.append(c)

    # opcional: merge de frases muito curtas com a anterior
    MERGE_MIN_WORDS = 5
    merged: list[str] = []
    for frag in normalized:
        if not merged:
            merged.append(frag)
            continue
        if len(frag.split()) < MERGE_MIN_WORDS and len((merged[-1] + " " + frag)) <= max_chars:
            merged[-1] = (merged[-1] + " " + frag).strip()
        else:
            merged.append(frag)

    # ---------- 5) Normalização final ----------
    chunks = [re.sub(r"\s+", " ", c).strip() for c in merged if c and c.strip()]
    return chunks



# ============================================================
# (NODE concepts)TOOL 1 — ingest_semantic_chunks (wrapper para o helper)
# ============================================================
@tool("intl_clinical_terms")
def intl_clinical_terms(text: str, max_terms: int = 8) -> str:
    """
    Converte um chunk clínico em termos da literatura médica,
    estilo SNOMED CT (apenas <Preferred term> (semantic tag), um por linha).
    Nunca vazio; usa fallback 'Clinical finding (finding)'.
    """
    if not isinstance(text, str) or not text.strip():
        return "Clinical finding (finding)"

    prompt = INTL_CLINICAL_TERMS_PROMPT_TEMPLATE.format(text=text, max_terms=max_terms)
    try:
        resp = _llm.invoke([HumanMessage(content=prompt)])
        out = (resp.content or "").strip()
        out = out.replace("\r", "").strip()
        # garante não vazio
        return out if out else "Clinical finding (finding)"
    except Exception:
        return "Clinical finding (finding)"

@tool("postcoord_sn")
def postcoord_sn(precoord_chunks: list[str]) -> list[str]:
    """
    Pós-coordenação SNOMED (mock):
    Substitui ocorrências do conceito textual por um código SNOMED formatado.

    Parâmetros
    ----------
    precoord_chunks : list[str]
        Lista de trechos (frases/chunks) pré-coordenados.

    Retorna
    -------
    list[str]
        Lista com os chunks transformados.
    """
    target = "Chest pain (finding)"
    replacement = "22253000 |Chest pain (finding)|"
    return [c.replace(target, replacement) for c in precoord_chunks]
