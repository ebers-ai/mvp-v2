export type ArtifactReference = {
  run_id: string;
  document_id: string;
  correlation_id: string;
  schema_name: string;
  schema_version: string;
  uri: string;
  sha256: string;
  created_at: string;
};

export type WorkflowStage = {
  stage: string;
  service: string;
  endpoint: string;
  status: "pending" | "running" | "completed" | "failed" | "review_required" | string;
  attempts: number;
  input_artifacts: ArtifactReference[];
  output_artifacts: ArtifactReference[];
  result_status?: string;
  started_at: string | null;
  finished_at: string | null;
  error_code: string | null;
  error_message: string | null;
};

export type WorkflowRun = {
  run_id: string;
  document_id: string;
  correlation_id: string;
  session_id: string;
  user_external_id: string | null;
  status: "pending" | "running" | "completed" | "failed" | "review_required" | string;
  mode: string;
  input_preview: string;
  text_sha256: string;
  error_code: string | null;
  error_message: string | null;
  created_at: string;
  updated_at: string;
  stages: WorkflowStage[];
  artifacts: Record<string, ArtifactReference>;
};

export type WorkflowRunResponse = {
  ok: boolean;
  run?: WorkflowRun;
  runs?: WorkflowRun[];
  artifact?: ArtifactReference;
  payload?: Record<string, unknown>;
  deleted_run_id?: string;
  error?: string;
};

export type ArtifactContent = {
  artifact: ArtifactReference;
  payload: Record<string, unknown>;
};
