from __future__ import annotations

# ---------------------------
# Imports padrão e terceiros
# ---------------------------
import os
import re
import json
from pathlib import Path
from functools import lru_cache
import unicodedata
import pdfplumber
from langchain.tools import tool
from langchain_community.chat_models import ChatOllama
from langchain_core.messages import HumanMessage
from langchain_openai import OpenAIEmbeddings
from langchain_experimental.text_splitter import SemanticChunker
from langchain_openai import ChatOpenAI
import spacy

from pipe.agent.ABBR_MAP import ABBR_MAP

# ---------------------------
# LLM backend
# ---------------------------
USE_OLLAMA = os.getenv("USE_OLLAMA_TOOL", "0") == "1"
if USE_OLLAMA:
    _llm = ChatOllama(
        model=os.getenv("OLLAMA_MODEL", "llama3.2:3b"),
        base_url=os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434"),
        temperature=0.0,
        model_kwargs={
            "num_gpu": 0,
            "low_vram": True,
            "num_ctx": 1024,
            "num_batch": 8,
        },
    )
else:
    _llm = ChatOpenAI(
        model=os.getenv("ANON_MODEL", os.getenv("MODEL", "gpt-5")),
        temperature=0.0
    )

# ============================================================
# TOOL 1 — anon_chat_phi
# ============================================================
@tool("anon_chat_phi")
def anon_chat_phi(text: str) -> dict:
    """
    Anonimize o texto clínico substituindo QUALQUER PHI por '█'.
    Entrada: text (str)
    Saída: {"redacted_text": str}
    """
    if not isinstance(text, str) or not text.strip():
        return {"redacted_text": ""}

    prompt = (
        "Anonimize o texto a seguir substituindo QUALQUER dado pessoal identificável "
        "(nome, documento, telefone, e-mail, endereço, datas específicas, hospitais, "
        "clínicas, profissionais, etc.) por caracteres '█'.\n\n"
        "Devolva APENAS o texto anonimizado, sem explicações, sem marcações extras.\n\n"
        f"Texto:\n{repr(text)}"
    )
    resp = _llm.invoke([HumanMessage(content=prompt)])
    redacted = (getattr(resp, "content", "") or "").strip()
    return {"redacted_text": redacted}

# ============================================================
# TOOL 2 — render_side_by_side
# ============================================================
@tool("render_side_by_side")
def render_side_by_side(original: str, anon: str, width: int = 60) -> str:
    """
    Gera visualização lado-a-lado do texto original e anonimizado.
    Retorna string formatada pronta para exibir no chat.
    """
    if not original or not anon:
        return ""

    o_lines = original.splitlines() if original else [""]
    a_lines = anon.splitlines() if anon else [""]
    fmt = lambda s: (s[:width]).ljust(width)

    rows = []
    max_lines = max(len(o_lines), len(a_lines))
    for i in range(max_lines):
        ro = fmt(o_lines[i]) if i < len(o_lines) else " " * width
        ra = fmt(a_lines[i]) if i < len(a_lines) else " " * width
        rows.append(f"│ {ro} │ {ra} │")

    head = f"""┌{'─'*width}┬{'─'*width}┐
│ {'ORIGINAL':<{width}}│ {'ANONIMIZADO':<{width}}│
├{'─'*width}┼{'─'*width}┤
"""
    tail = f"""└{'─'*width}┴{'─'*width}┘"""
    ask = "\n\n❓ Quer estruturar o texto clínico agora? (Responda 'Sim' ou 'Não')"
    return head + "\n".join(rows) + "\n" + tail + ask

# ============================================================
# TOOL 3 — clean_text
# ============================================================
# TOOL 3 — clean_text  (substitua só o bloco final)
@tool("clean_text")
def clean_text(text: str) -> str:
    """Limpeza profunda de prontuário: normaliza acentuação, preserva ':', ';', '>', remove ruído e espaços extras."""
    if not isinstance(text, str):
        return ""
    text = unicodedata.normalize("NFKC", text)

    # NÃO remova ':' ';' '>' (delimitadores bons)
    text = re.sub(r"[#=\-]{2,}", " ", text)
    text = re.sub(r"\bRegistro:\s*\d+", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\bHPP:", "Histórico de doenças prévias:", text, flags=re.IGNORECASE)

    text = re.sub(r"[.,;:]{2,}", ".", text)
    text = re.sub(r"\s+", " ", text)

    # permita : ; > (e pontuação básica) na whitelist
    text = re.sub(r"[^\w\s,.()/:;>\-]", "", text)

    return text.strip()

# ============================================================
# HELPER — extract_and_split_file (base)
# ============================================================
@tool("extract_and_split_file")
def extract_and_split_file(
    file_path: str,
    snomed_terms: list[str] | None = None,
    breakpoint_type: str = "percentile",
    breakpoint_amount: float = 60.0
) -> list[str]:
    """
    Lê PDF/TXT, aplica `clean_text` e divide com `SemanticChunker`.
    Depois, força corte por sentença para unidades menores.
    """
    snomed_terms = snomed_terms or []
    ext = os.path.splitext(file_path)[1].lower()
    text = ""

    if ext == ".pdf":
        with pdfplumber.open(file_path) as pdf:
            text = " ".join(page.extract_text() or "" for page in pdf.pages)
    elif ext == ".txt":
        with open(file_path, "r", encoding="utf-8") as f:
            text = f.read()
    else:
        raise ValueError(f"Formato de arquivo não suportado: {ext}")

    # usa a TOOL de limpeza (invocação direta)
    text = clean_text.invoke(text)

    embeddings = OpenAIEmbeddings()
    text_splitter = SemanticChunker(
        embeddings,
        breakpoint_threshold_type=breakpoint_type,
        breakpoint_threshold_amount=breakpoint_amount,
    )

    docs = text_splitter.create_documents([text])
    chunks = [doc.page_content for doc in docs]

    # força divisão por sentenças curtas
    refined_chunks: list[str] = []
    for c in chunks:
        sentences = re.split(r'(?<=[.!?])\s+', c)
        refined_chunks.extend([s for s in sentences if len(s.split()) > 3])

    return refined_chunks

# ============================================================
# TOOL 4 — ingest_semantic_chunks (wrapper para o helper)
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
      1) clean_text -> remove '█' -> marca cabeçalhos/bullets
      2) (opcional) SemanticChunker para cortes coerentes (coarse)
      3) split clínico por frases + pseudo-delimitadores (: ; |) e cabeçalhos
      4) mescla/força corte por tamanho; remove vazios; sem '\\n'
    """
    if not isinstance(text, str) or not text.strip():
        return []

    # ---------- 1) Limpeza padronizada ----------
    cleaned = clean_text.invoke({"text": text})
    cleaned = (cleaned or "").replace("█", "")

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
# NER / Normalização
# ============================================================
DISABLE_CLINICAL_NER = os.getenv("DISABLE_CLINICAL_NER", "0") == "1"

@lru_cache(maxsize=1)
def get_nlp_clinical():
    """
    Carrega o pipeline spaCy:
    - Se DISABLE_CLINICAL_NER=1, usa spacy.blank('pt') com sentencizer.
    - Senão tenta seu modelo custom; se falhar, tenta 'pt_core_news_lg';
      se falhar, cai no blank('pt').
    """
    if DISABLE_CLINICAL_NER:
        try:
            nlp = spacy.blank("pt")
            if "sentencizer" not in nlp.pipe_names:
                nlp.add_pipe("sentencizer")
            print("[INFO] NER desativado por env var. Usando spacy.blank('pt').")
            return nlp
        except Exception as e:
            print("[WARN] spaCy indisponível; usando stub NER:", e)
            return None

    # 1) tenta modelo custom
    try:
        model_dir = Path(__file__).parent / "models" / "clinical_ner_model" / "model-best"
        if model_dir.exists():
            print("[INFO] Carregando modelo clínico custom:", model_dir)
            return spacy.load(str(model_dir))
    except Exception as e:
        print("[WARN] Falha no custom:", e)

    # 2) tenta 'pt_core_news_lg'
    try:
        print("[WARN] Custom ausente. Tentando 'pt_core_news_lg'…")
        return spacy.load("pt_core_news_lg")
    except Exception as e:
        print("[WARN] 'pt_core_news_lg' indisponível:", e)

    # 3) fallback blank
    try:
        print("[WARN] Usando spaCy blank('pt') sem NER — seguirá sem entidades.")
        nlp = spacy.blank("pt")
        if "sentencizer" not in nlp.pipe_names:
            nlp.add_pipe("sentencizer")
        return nlp
    except Exception as e:
        print("[WARN] spaCy indisponível; usando stub NER:", e)
        return None

@tool("detect_abbreviations")
def detect_abbreviations(chunks: list[str]) -> list[dict]:
    """
    Detecta possíveis 'abreviações'/entidades via NER (quando disponível).
    Retorna lista com {chunk, abbreviations:[{text,label},...]}.
    """
    nlp_clinical = get_nlp_clinical()
    results = []
    for chunk in chunks:
        if nlp_clinical is None:
            ents = []
        else:
            doc = nlp_clinical(chunk)
            ents = getattr(doc, "ents", [])
        abbreviations = [
            {"text": ent.text.strip(), "label": getattr(ent, "label_", "")}
            for ent in ents
            if getattr(ent, "text", "").strip()
        ]
        results.append({"chunk": chunk, "abbreviations": abbreviations})
    return results

@tool("normalize_text")
def normalize_text_tool(abbrev_chunks: list[dict]) -> list[str]:
    """
    Expande siglas médicas com base no ABBR_MAP e faz normalização leve.
    Entrada: [{"chunk": str, "abbreviations":[{"text":..., "label":...}, ...]}, ...]
    Retorna lista de strings normalizadas.
    """
    normalized = []
    for item in abbrev_chunks:
        text = item.get("chunk", "")

        # 1) Expande tudo do mapa (mesmo não detectado)
        for abbr, expanded in ABBR_MAP.items():
            text = re.sub(rf"\b{re.escape(abbr)}\b", expanded, text, flags=re.IGNORECASE)

        # 2) Expande o que o NER detectou (reforço)
        for abbr_info in item.get("abbreviations", []):
            abbr = (abbr_info.get("text") or "").strip()
            if not abbr:
                continue
            expanded = ABBR_MAP.get(abbr, abbr)
            text = re.sub(rf"\b{re.escape(abbr)}\b", expanded, text, flags=re.IGNORECASE)

        # 3) Higienização leve
        text = re.sub(r"[#=\-]{2,}", " ", text)
        text = re.sub(r"\s+", " ", text)
        text = re.sub(r"\bnao\b", "não", text, flags=re.IGNORECASE)

        normalized.append(text.strip())

    return normalized

@tool("intl_clinical_terms")
def intl_clinical_terms(text: str, max_terms: int = 8) -> str:
    """
    Converte um chunk clínico em termos da literatura médica,
    estilo SNOMED CT (apenas <Preferred term> (semantic tag), um por linha).
    Nunca vazio; usa fallback 'Clinical finding (finding)'.
    """
    if not isinstance(text, str) or not text.strip():
        return "Clinical finding (finding)"

    prompt = f"""You are a medical terminologist. Read the normalized Portuguese clinical sentence and output ONLY the international medical terms in English, formatted in a SNOMED CT-like style (preferred term + semantic tag in parentheses). 

Rules:
- Output ONLY the terms, one per line. No bullets, no numbering, no extra text.
- Use concise, standardized, professional wording (international medical literature).
- Expand abbreviations.
- Prefer disorder/finding/procedure/observable/body structure/medication tags when appropriate.
- Do not invent codes. Do not include IDs. Only '<Preferred term> (semantic tag)'.
- Maximum {max_terms} lines.
- If nothing is clearly identifiable, output exactly: Clinical finding (finding)

Portuguese input:
{text}
"""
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