from __future__ import annotations

import json
import os
import re
from itertools import groupby
from typing import Any, Dict, List

from langchain.tools import tool
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field, ValidationError

from .prompts import ANON_CHAT_PHI_PROMPT_TEMPLATE, SEGMENTAR_EM_BLOCOS_IA_PROMPT_TEMPLATE


def _llm(model_env: str = "ANON_MODEL"):
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        return None
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(model=os.getenv(model_env, os.getenv("MODEL", "gpt-4o-mini")), temperature=0.0, api_key=api_key)


class ClinicalBlock(BaseModel):
    titulo_detectado: str
    linhas: list[str] = Field(default_factory=list)


class SegmentBlocksOutput(BaseModel):
    blocos: list[ClinicalBlock] = Field(default_factory=list)


def _extract_json_object(raw: str) -> str:
    cleaned = raw.strip()
    if "```" in cleaned:
        cleaned = re.sub(r"```(?:json)?|```", "", cleaned).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}") + 1
    if start == -1 or end <= start:
        return cleaned
    return cleaned[start:end]


# ============================================================
# TOOLS
# ============================================================
@tool("ler_e_segmentar")
def ler_e_segmentar(texto: str) -> list[str]:
    """
    Segmenta texto clínico por quebras de linha.
    Compacta múltiplas linhas vazias consecutivas em uma única linha vazia.
    """

    linhas = re.split(r"(?:\r\n|\r|\n)", texto)
    linhas = [l.strip() for l in linhas]

    resultado: list[str] = []
    for is_vazia, grupo in groupby(linhas, key=lambda x: x == ""):
        if is_vazia:
            resultado.append("")
        else:
            resultado.extend(grupo)

    return resultado


@tool("segmentar_em_blocos_ia")
def segmentar_em_blocos_ia(lista_linhas: list[str]) -> dict:
    """
    Agrupa linhas de prontuário em blocos clínicos coerentes usando LLM.
    Retorna JSON no formato {"blocos": [{"titulo_detectado": str, "linhas": list[str]}]}.
    """
    try:
        llm = _llm()
        if llm is None:
            return {"erro": "OPENAI_API_KEY não configurada"}
        llm_json = llm.bind(response_format={"type": "json_object"})
        msg = llm_json.invoke(
            [
                SystemMessage(content=SEGMENTAR_EM_BLOCOS_IA_PROMPT_TEMPLATE),
                HumanMessage(content=json.dumps(lista_linhas, ensure_ascii=False)),
            ]
        )

        raw = msg.content or ""

        if isinstance(raw, list):
            raw = "".join(str(x) for x in raw)
        if isinstance(raw, str):
            raw_json = _extract_json_object(raw)
            parsed = json.loads(raw_json) if raw_json else {}
        elif isinstance(raw, dict):
            parsed = raw
        else:
            parsed = {}

        validated = SegmentBlocksOutput.model_validate(parsed)
        return validated.model_dump()
    except ValidationError as e:
        return {"erro": f"schema_validation_error: {str(e)}"}
    except Exception as e:
        return {"erro": str(e)}


@tool("anon_chat_phi")
def anon_chat_phi(text: str) -> dict:
    """
    Anonimiza PHI em texto clínico e retorna JSON com texto redigido e mapa de substituições.
    """
    if not isinstance(text, str) or not text.strip():
        return {"redacted_text": "", "phi_map": {}}

    prompt = ANON_CHAT_PHI_PROMPT_TEMPLATE.format(text=text)
    raw = ""  # Inicialização preventiva

    try:
        llm = _llm()
        if llm is None:
            raise RuntimeError("OPENAI_API_KEY não configurada")
        resp = llm.invoke([
            SystemMessage(content="Você responde APENAS JSON válido sem comentários."),
            HumanMessage(content=prompt)
        ])

        raw = (resp.content or "").strip()

        # Limpeza robusta de Markdown e espaços
        json_clean = raw
        if "```" in json_clean:
            json_clean = re.sub(r'```(?:json)?|```', '', json_clean).strip()

        # Localiza o objeto JSON real
        start = json_clean.find("{")
        end = json_clean.rfind("}") + 1
        if start == -1:
            raise ValueError("Nenhum objeto JSON encontrado na resposta.")

        data = json.loads(json_clean[start:end])

        return {
            "redacted_text": data.get("redacted_text", text),
            "phi_map": data.get("phi_map", {})
        }

    except Exception as e:
        print(f"⚠️ ERRO NA ANONIMIZAÇÃO: {e}")
        if raw:
            print(f"RAW QUE CAUSOU O ERRO: {raw[:200]}...") # Print seguro
        return {
            "redacted_text": text,
            "phi_map": {}
        }


@tool
def clean_anon(linhas: List[str], phi_map: Dict[str, str]) -> str:
    """
    Remove tags <PHI_XXXX> do texto.
    Substitui pelo valor do mapa se existir, caso contrário, deleta a tag.
    """
    texto_unificado = "\n".join(linhas)

    def replace_phi(match):
        token = match.group(1) # Captura PHI_XXXX
        # Se você quer APENAS retirar e NUNCA substituir pelos nomes reais,
        # use apenas: return ""
        # Se quiser tentar substituir e, se não der, retirar:
        return phi_map.get(token, "")

    # Aplica o regex e remove o que sobrar
    return re.sub(r'<(PHI_\d+)>', replace_phi, texto_unificado)
