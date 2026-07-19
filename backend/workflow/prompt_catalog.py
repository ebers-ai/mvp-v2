from __future__ import annotations

from dataclasses import dataclass

from django.db import transaction

from .models import PromptTemplate, PromptVersion


@dataclass(frozen=True)
class PromptCatalogEntry:
    key: str
    service: str
    label: str
    description: str
    required_placeholders: list[str]
    default_content: str


def prompt_catalog_entries() -> list[PromptCatalogEntry]:
    from pipe.ai_extraction.agent.prompts import (
        ASSERTION_PERIPHERY_LLM_PROMPT_TEMPLATE,
        CATEGORIZE_PROMPT_TEMPLATE,
        INTL_CLINICAL_TERMS_PROMPT_TEMPLATE,
        NORMALIZE_PROMPT,
    )
    from pipe.document_preparation.agent.prompts import (
        ANON_CHAT_PHI_PROMPT_TEMPLATE,
        SEGMENTAR_EM_BLOCOS_IA_PROMPT_TEMPLATE,
    )

    return [
        PromptCatalogEntry(
            key="document_preparation.segmentar_em_blocos",
            service="document_preparation",
            label="Segmentar em blocos",
            description="Agrupa linhas do prontuario em blocos clinicos estruturais.",
            required_placeholders=[],
            default_content=SEGMENTAR_EM_BLOCOS_IA_PROMPT_TEMPLATE,
        ),
        PromptCatalogEntry(
            key="document_preparation.anon_chat_phi",
            service="document_preparation",
            label="Anonimizacao PHI",
            description="Remove identificadores pessoais preservando termos clinicos relevantes.",
            required_placeholders=["{text}"],
            default_content=ANON_CHAT_PHI_PROMPT_TEMPLATE,
        ),
        PromptCatalogEntry(
            key="ai_extraction.categorize",
            service="ai_extraction",
            label="Classificar segmento",
            description="Classifica chunks em categorias clinicas usadas pela extracao.",
            required_placeholders=["{text}"],
            default_content=CATEGORIZE_PROMPT_TEMPLATE,
        ),
        PromptCatalogEntry(
            key="ai_extraction.normalize",
            service="ai_extraction",
            label="Normalizar texto clinico",
            description="Expande abreviacoes e normaliza o texto antes da extracao de conceitos.",
            required_placeholders=["{text}"],
            default_content=NORMALIZE_PROMPT,
        ),
        PromptCatalogEntry(
            key="ai_extraction.intl_clinical_terms",
            service="ai_extraction",
            label="Termos clinicos internacionais",
            description="Extrai termos estilo SNOMED CT ancorados literalmente no texto.",
            required_placeholders=["{text}", "{max_terms}"],
            default_content=INTL_CLINICAL_TERMS_PROMPT_TEMPLATE,
        ),
        PromptCatalogEntry(
            key="ai_extraction.assertion_periphery_llm",
            service="ai_extraction",
            label="Detectar periferia (LLM)",
            description="Analisa assertion/certeza/temporalidade/experiencer por conceito, em paralelo ao motor determinístico.",
            required_placeholders=["{chunk_text}", "{concepts_block}"],
            default_content=ASSERTION_PERIPHERY_LLM_PROMPT_TEMPLATE,
        ),
    ]


@transaction.atomic
def seed_prompt_templates(*, created_by: str = "seed_prompts") -> dict[str, int]:
    created_templates = 0
    created_versions = 0

    for entry in prompt_catalog_entries():
        template, created = PromptTemplate.objects.update_or_create(
            key=entry.key,
            defaults={
                "service": entry.service,
                "label": entry.label,
                "description": entry.description,
                "required_placeholders": entry.required_placeholders,
                "default_content": entry.default_content,
            },
        )
        if created:
            created_templates += 1
        if not template.active_version_id:
            version = PromptVersion.objects.create(
                prompt=template,
                content=entry.default_content,
                created_by=created_by,
                note="Seed inicial a partir das constantes Python",
                is_valid=True,
            )
            template.active_version = version
            template.save(update_fields=["active_version", "updated_at"])
            created_versions += 1

    return {"templates": created_templates, "versions": created_versions}
