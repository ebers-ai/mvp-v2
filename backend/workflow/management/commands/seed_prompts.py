from __future__ import annotations

from django.core.management.base import BaseCommand

from workflow.prompt_catalog import seed_prompt_templates


class Command(BaseCommand):
    help = "Popula ou atualiza o catalogo versionado de prompts editaveis."

    def handle(self, *args, **options):
        counts = seed_prompt_templates()
        self.stdout.write(
            self.style.SUCCESS(
                f"Prompts sincronizados: {counts['templates']} templates novos, "
                f"{counts['versions']} versoes iniciais novas."
            )
        )
