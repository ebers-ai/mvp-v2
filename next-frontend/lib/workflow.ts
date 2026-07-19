import type { ArtifactReference, WorkflowRun, WorkflowStage } from "./types";

export type JsonObject = Record<string, unknown>;

export const artifactOrder = [
  "IngestionResult",
  "DocumentPreparationResult",
  "CategorySet",
  "ConceptCandidateSet",
  "AssertionResultSet",
  "TerminologyMappingResult",
  "FhirTransactionCandidate",
  "ReconciliationResult",
  "GroundingValidationResult",
  "FhirValidationResult",
  "FhirPublicationReceipt"
];

export const schemaLabels: Record<string, string> = {
  IngestionResult: "Texto recebido",
  DocumentPreparationResult: "Preparação",
  CategorySet: "Categorização",
  ConceptCandidateSet: "Conceitos",
  AssertionResultSet: "Periferias",
  TerminologyMappingResult: "Terminologia SNOMED",
  FhirTransactionCandidate: "Transação FHIR",
  ReconciliationResult: "Reconciliação",
  GroundingValidationResult: "Grounding",
  FhirValidationResult: "Validação FHIR",
  FhirPublicationReceipt: "Publicação"
};

export const STAGE_LABELS: Record<string, string> = {
  ingestion_api: "Recebimento do texto",
  document_preparation: "Preparação do documento",
  ai_extraction_categorize: "Categorização clínica",
  ai_extraction_concepts: "Normalização e conceitos",
  ai_extraction_assertions: "Detecção de Periferias",
  terminology_mapper_snomed: "Mapeamento SNOMED",
  fhir_transaction_factory: "Construção FHIR",
  entity_reconciliation: "Reconciliação clínica",
  grounding_validator: "Validação de evidência",
  ig_profile_validator: "Validação de perfil FHIR",
  fhir_upsert_service: "Publicação FHIR"
};

export const stageLabel = (stageId: string) => STAGE_LABELS[stageId] || stageId;

export const terminalRunStatuses = new Set(["completed", "failed"]);

export const shortId = (value: string, left = 8, right = 4) => {
  if (!value) return "-";
  if (value.length <= left + right + 3) return value;
  return `${value.slice(0, left)}...${value.slice(-right)}`;
};

export const statusLabel = (status: string) => {
  if (status === "completed") return "concluído";
  if (status === "failed") return "falha";
  if (status === "running") return "em processamento";
  if (status === "review_required" || status === "blocked") return "revisão";
  if (status === "pending") return "aguardando";
  if (status === "accepted") return "aceito";
  if (status === "warning") return "atenção";
  return status || "aguardando";
};

export const durationLabel = (stage: WorkflowStage) => {
  if (!stage.started_at || !stage.finished_at) return "-";
  const start = new Date(stage.started_at).getTime();
  const end = new Date(stage.finished_at).getTime();
  const ms = Math.max(0, end - start);
  if (ms < 1000) return `${ms}ms`;
  return `${(ms / 1000).toFixed(2)}s`;
};

export const relativeTime = (value: string | null | undefined) => {
  if (!value) return "-";
  const date = new Date(value);
  const deltaSeconds = Math.round((date.getTime() - Date.now()) / 1000);
  const formatter = new Intl.RelativeTimeFormat("pt-BR", { numeric: "auto" });
  const abs = Math.abs(deltaSeconds);
  if (abs < 60) return formatter.format(deltaSeconds, "second");
  const deltaMinutes = Math.round(deltaSeconds / 60);
  if (Math.abs(deltaMinutes) < 60) return formatter.format(deltaMinutes, "minute");
  const deltaHours = Math.round(deltaMinutes / 60);
  if (Math.abs(deltaHours) < 24) return formatter.format(deltaHours, "hour");
  return date.toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
};

export const asObject = (value: unknown): JsonObject => {
  if (value && typeof value === "object" && !Array.isArray(value)) return value as JsonObject;
  return {};
};

export const asArray = (value: unknown): unknown[] => (Array.isArray(value) ? value : []);

export const textValue = (value: unknown) => (value === null || value === undefined ? "" : String(value));

export const prettyJson = (value: unknown) => JSON.stringify(value, null, 2);

export const artifactRefsForRun = (run: WorkflowRun | null): ArtifactReference[] => {
  const values = Object.values(run?.artifacts || {});
  return values.sort((left, right) => {
    const leftIndex = artifactOrder.indexOf(left.schema_name);
    const rightIndex = artifactOrder.indexOf(right.schema_name);
    return (leftIndex < 0 ? 999 : leftIndex) - (rightIndex < 0 ? 999 : rightIndex);
  });
};

export const stageForSchema = (run: WorkflowRun | null, schemaName: string): WorkflowStage | undefined =>
  run?.stages.find((stage) => stage.output_artifacts.some((artifact) => artifact.schema_name === schemaName));

export const completedStageCount = (run: WorkflowRun | null) =>
  run?.stages.filter((stage) => stage.status === "completed").length || 0;

export const reviewStageCount = (run: WorkflowRun | null) =>
  run?.stages.filter((stage) => stage.status === "review_required").length || 0;

export const failedStageCount = (run: WorkflowRun | null) =>
  run?.stages.filter((stage) => stage.status === "failed").length || 0;

export const currentStage = (run: WorkflowRun | null) => {
  if (!run) return undefined;
  return (
    run.stages.find((stage) => stage.status === "running") ||
    run.stages.find((stage) => stage.status === "failed") ||
    run.stages.find((stage) => stage.status === "review_required") ||
    run.stages.find((stage) => stage.status === "pending") ||
    run.stages[run.stages.length - 1]
  );
};

export const isLiveRun = (run: WorkflowRun | null) =>
  Boolean(run && !terminalRunStatuses.has(run.status) && run.stages.some((stage) => ["pending", "running"].includes(stage.status)));

export const runHeading = (run: WorkflowRun | null) => {
  if (!run) return { title: "Nenhuma run selecionada", subtitle: "Inicie uma execução ou selecione um item recente." };
  if (run.status === "failed") return { title: "Falha na execução", subtitle: run.error_message || "O pipeline parou antes de concluir." };
  if (run.stages.some((stage) => stage.status === "running")) {
    const stage = currentStage(run);
    return { title: "Executando pipeline", subtitle: stage ? `Etapa atual: ${stageLabel(stage.stage)}` : "Aguardando próxima etapa." };
  }
  if (reviewStageCount(run) > 0) return { title: "Revisão necessária", subtitle: "Há decisões clínicas ou terminológicas aguardando validação." };
  if (run.status === "completed") return { title: "Concluído", subtitle: "Pipeline finalizado com os artefatos disponíveis para auditoria." };
  return { title: "Aguardando execução", subtitle: run.input_preview || run.session_id || "Pipeline pronto para iniciar." };
};

export const firstReviewSchema = (run: WorkflowRun | null) => {
  const stage = run?.stages.find((item) => item.status === "review_required" && item.output_artifacts.length > 0);
  return stage?.output_artifacts[0]?.schema_name || null;
};
