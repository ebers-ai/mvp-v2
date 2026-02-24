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
from langchain_openai import ChatOpenAI
from langchain_core.prompts import ChatPromptTemplate
from pipe.agent.prompts import (
    ANON_CHAT_PHI_PROMPT_TEMPLATE,
    INTL_CLINICAL_TERMS_PROMPT_TEMPLATE,
    SEGMENTAR_EM_BLOCOS_IA_PROMPT_TEMPLATE,
)

from dotenv import load_dotenv
from typing import List, Dict
# Carrega as variáveis do arquivo .env
load_dotenv()

_llm = ChatOpenAI(model=os.getenv("ANON_MODEL", os.getenv("MODEL", "gpt-4o-mini")), temperature=0.0)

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
        msg = _llm.invoke(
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
        resp = _llm.invoke([
            SystemMessage(content="Você responde APENAS JSON válido."),
            HumanMessage(content=prompt)
            ])
        
        raw = (resp.content or "").strip()
        print("========== RAW ANON ==========")
        print(raw)
        print("================================")
        # remove blocos ```json
        if raw.startswith("```"):
            raw = raw.strip("```json").strip("```").strip()

        # tenta extrair JSON mesmo se vier texto extra
        start = raw.find("{")
        end = raw.rfind("}") + 1
        raw_json = raw[start:end]

        data = json.loads(raw_json)

        redacted = data.get("redacted_text", text)
        phi_map = data.get("phi_map", {})

        if not isinstance(phi_map, dict):
            phi_map = {}

        return {
            "redacted_text": redacted,
            "phi_map": phi_map
        }

    except Exception as e:
        print("⚠️ ERRO NA ANONIMIZAÇÃO:", e)
        print("RAW RECEBIDO:", raw)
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
    Expande apenas siglas e abreviações médicas para seus nomes completos.
    Mantém o restante do texto exatamente igual ao original.
    """
    llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)
    
    # Prompt restritivo para evitar parafrasear o texto
    prompt = f"""Você é um editor técnico de prontuários.
    Sua única tarefa é substituir siglas e abreviações médicas pelo termo por extenso em português.
    
    REGRAS CRÍTICAS:
    1. Não altere nenhuma palavra que não seja uma sigla ou abreviação.
    2. Mantenha a pontuação e a estrutura original do texto.
    3. Não adicione comentários, explicações ou saudações.
    4. Não tente melhorar o estilo do texto.
    5. Exemplo: "HDA de IAM" -> "História da Doença Atual de Infarto Agudo do Miocárdio".

    Texto original: {text}
    
    Texto resultante:"""
    
    response = llm.predict(prompt)
    return response.strip()

# ============================================================
# (NODE categorize)TOOL 1 — _infer_clinical_category
# ============================================================
@tool("infer_clinical_category")
def infer_clinical_category(text: str) -> str:
    """
    Analisa um segmento de texto clínico e o categoriza de acordo com o padrão FHIR (Level 4/5).
    Categorias: Clinical, Diagnostics, Medications, Workflow, Financial, Clinical Reasoning, Medication Definition.
    """
    llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)
    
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

@tool("default_fhir_status")
def _default_fhir_status(resource_type: str) -> Optional[str]:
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

