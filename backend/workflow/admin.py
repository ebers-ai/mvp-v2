from django.contrib import admin

from .models import ArtifactReference, PipelineRun, PipelineStageExecution


class PipelineStageInline(admin.TabularInline):
    model = PipelineStageExecution
    extra = 0
    readonly_fields = ("stage", "service", "status", "attempts", "started_at", "finished_at")
    fields = ("stage", "service", "status", "attempts", "started_at", "finished_at")
    can_delete = False


@admin.register(PipelineRun)
class PipelineRunAdmin(admin.ModelAdmin):
    list_display = ("run_id", "status", "session_id", "created_at", "updated_at")
    search_fields = ("run_id", "session_id", "user_external_id")
    list_filter = ("status", "mode")
    readonly_fields = ("created_at", "updated_at")
    inlines = [PipelineStageInline]


@admin.register(PipelineStageExecution)
class PipelineStageExecutionAdmin(admin.ModelAdmin):
    list_display = ("stage", "service", "status", "attempts", "run")
    list_filter = ("status", "service")
    search_fields = ("stage", "service", "run__run_id")


@admin.register(ArtifactReference)
class ArtifactReferenceAdmin(admin.ModelAdmin):
    list_display = ("schema_name", "run", "sha256", "created_at")
    search_fields = ("schema_name", "run__run_id", "sha256")
