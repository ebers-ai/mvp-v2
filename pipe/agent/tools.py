#tools.py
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
from langchain_core.prompts import ChatPromptTemplate
from pydantic import BaseModel, Field, ValidationError
from pipe.agent.prompts import (
    ANON_CHAT_PHI_PROMPT_TEMPLATE,
    INTL_CLINICAL_TERMS_PROMPT_TEMPLATE,
    SEGMENTAR_EM_BLOCOS_IA_PROMPT_TEMPLATE,
)
from pipe.agent.constants import MEDICAL_DICT

from dotenv import load_dotenv
from typing import List, Dict
# Carrega as variáveis do arquivo .env
load_dotenv()
from langchain_openai import ChatOpenAI

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

if not OPENAI_API_KEY:
    raise RuntimeError("OPENAI_API_KEY não configurada no ambiente")

_llm = ChatOpenAI(
    model=os.getenv("ANON_MODEL", os.getenv("MODEL", "gpt-4o-mini")),
    temperature=0.0,
    api_key=OPENAI_API_KEY
)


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
# (NODE preprocess)TOOL 1 — ler_e_segmentar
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
        llm_json = _llm.bind(response_format={"type": "json_object"})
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

# ============================================================
# (NODE anonymize)TOOL 1 — anon_chat_phi
# ============================================================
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
        resp = _llm.invoke([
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

# ============================================================
# (NODE segment)TOOL 1 — clean_anon
# ============================================================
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

# ============================================================
# (NODE normalize)TOOL 2 — expand_medical_terms
# ============================================================
@tool("expand_medical_terms")
def expand_medical_terms(text: str) -> str:
    """
    Expande siglas e abreviações médicas usando um dicionário base e 
    inteligência artificial para garantir contexto (ex: 'O' pode ser Objetivo ou Oxigênio).
    """
    # Limpeza simples para checar no dicionário (ex: "O:" -> "O")
    clean_text = text.strip().replace(":", "")
    if clean_text in MEDICAL_DICT:
        return MEDICAL_DICT[clean_text]
    
    prompt = f"""Você é um especialista em transcrição de prontuários médicos.
    Sua tarefa é expandir siglas e abreviações, garantindo que o significado esteja correto conforme o contexto clínico.

    REGRAS DE OURO:
    1. CONTEXTO: Diferencie siglas iguais com significados diferentes (ex: "O" no início de frase como exame OBJETIVO vs "O2" como OXIGÊNIO).
    2. INTEGRIDADE: Não altere termos que já estão por extenso. Não parafraseie.
    3. PONTUAÇÃO: Mantenha todos os símbolos (| , : - /) e valores numéricos exatamente como estão.
    4. FOCO: Retorne APENAS o texto processado.

    Exemplos de expansão:
    - "AR: MV+, SEM RA" -> "Aparelho Respiratório: Murmúrio Vesicular presente, sem Ruídos Adventícios"
    - "ACV: RR 2T SS" -> "Aparelho Cardiovascular: Ritmo Regular em 2 Tempos, Sem Sopro"
    - "ABD: indolor à palp." -> "Abdomen: indolor à palpação"

    Texto para processar: {text}
    
    Texto resultante:"""
    
    response = _llm.invoke(prompt)
    return response.content.strip()

# ============================================================
# (NODE categorize)TOOL 1 — _infer_clinical_category
# ============================================================
@tool("infer_clinical_category")
def infer_clinical_category(text: str) -> str:
    """
    Analisa um segmento de texto clínico e o categoriza de acordo com o padrão FHIR (Level 4/5).
    Categorias: Clinical, Diagnostics, Medications, Workflow, Financial, Clinical Reasoning, Medication Definition.
    """
    if not OPENAI_API_KEY:
        raise RuntimeError("OPENAI_API_KEY não configurada no ambiente")

    llm = ChatOpenAI(
        model=os.getenv("ANON_MODEL", os.getenv("MODEL", "gpt-4o-mini")),
        temperature=0.0,
        api_key=OPENAI_API_KEY
    )
    
    prompt = ChatPromptTemplate.from_template("""
    Você é um especialista em padrões FHIR. Classifique o texto clínico abaixo em uma das seguintes categorias:
    
    - **Clinical**: Alergias, Problemas (diagnósticos), Procedimentos, Planos de Cuidado, Histórico Familiar.
    - **Diagnostics**: Resultados de exames, laudos, observações, imagens, espécimes.
    - **Medications**: Prescrições, administração de medicamentos, imunizações.
    - **Workflow**: Agendamentos, tarefas, encaminhamentos, triagem.
    - **Financial**: Cobertura de saúde, faturas, convênios.
    - **Clinical Reasoning**: Orientações baseadas em protocolos, medidas de qualidade.
    - **Non-Clinical**: Cabeçalhos, assinaturas, rodapés ou conversas irrelevantes.

    Texto: "{text}"
    
    Retorne APENAS o nome da categoria.
    """)
    
    chain = prompt | llm
    response = chain.invoke({"text": text})
    
    # Limpeza básica da resposta
    category = response.content.strip().split('\n')[0].replace('*', '')
    return category

# ============================================================
# (NODE concepts)TOOL 1 — intl_clinical_terms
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

# ============================================================
# (NODE snomed)TOOL 1 — postcoord_sn
# ============================================================
@tool("postcoord_sn")
def postcoord_sn(original_concept: str, precoord_chunks: list[dict]) -> dict:
    """
    Pós-coordenação SNOMED.
    Recebe o conceito original e os resultados da busca (lista de dicts com IDs).
    """
    # Se houver resultados na busca, pegamos o primeiro como o código principal
    if precoord_chunks and len(precoord_chunks) > 0:
        main_code = str(precoord_chunks[0].get("conceptId", ""))
        display = original_concept
        return {
            "code": main_code,
            "display": display,
            "full": f"{main_code} | {display} |"
        }
    
    # Fallback caso a busca venha vazia
    return {"code": "363714003", "display": "Interpretação clínica (finding)", "full": "363714003 |Interpretação clínica|"}

@tool("default_fhir_status")
def default_fhir_status(resource_type: str) -> Optional[str]:
    """
    Classificação FHIR por status.
    """
    if resource_type in {"Condition", "MedicationStatement"}:
        return "active"
    if resource_type in {"Procedure", "FamilyMemberHistory"}:
        return "completed"
    if resource_type == "Observation":
        return "final"
    if resource_type == "CarePlan":
        return "active"
    return None
