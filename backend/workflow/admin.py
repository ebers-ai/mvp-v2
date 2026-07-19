from django.contrib import admin

from .models import ArtifactReference, PipelineRun, PipelineStageExecution, PromptAnnotation, PromptTemplate, PromptVersion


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


class PromptVersionInline(admin.TabularInline):
    model = PromptVersion
    extra = 0
    readonly_fields = ("created_at",)
    fields = ("created_at", "created_by", "note", "is_valid")
    can_delete = False


class PromptAnnotationInline(admin.TabularInline):
    model = PromptAnnotation
    extra = 0
    readonly_fields = ("created_at",)
    fields = ("created_at", "created_by", "body")
    can_delete = True


@admin.register(PromptTemplate)
class PromptTemplateAdmin(admin.ModelAdmin):
    list_display = ("key", "service", "label", "active_version", "updated_at")
    list_filter = ("service",)
    search_fields = ("key", "label", "description")
    readonly_fields = ("updated_at",)
    inlines = [PromptVersionInline, PromptAnnotationInline]


@admin.register(PromptVersion)
class PromptVersionAdmin(admin.ModelAdmin):
    list_display = ("prompt", "created_by", "created_at", "is_valid")
    list_filter = ("is_valid", "prompt__service")
    search_fields = ("prompt__key", "created_by", "note", "content")
    readonly_fields = ("created_at",)


@admin.register(PromptAnnotation)
class PromptAnnotationAdmin(admin.ModelAdmin):
    list_display = ("prompt", "created_by", "created_at")
    list_filter = ("prompt__service",)
    search_fields = ("prompt__key", "created_by", "body")
    readonly_fields = ("created_at",)
