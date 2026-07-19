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
  review_reasons?: Array<{
    stage: string;
    service: string;
    reasons: string[];
  }>;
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

export type PromptVersion = {
  id: number;
  content: string;
  created_by: string;
  created_at: string;
  note: string;
  is_valid: boolean;
};

export type PromptTemplate = {
  id: number;
  key: string;
  service: string;
  label: string;
  description: string;
  required_placeholders: string[];
  default_content: string;
  active_content: string;
  active_version_id: number | null;
  updated_at: string;
  versions?: PromptVersion[];
};

export type PromptListResponse = {
  ok: boolean;
  can_edit?: boolean;
  prompts?: PromptTemplate[];
  error?: string;
  details?: string[];
};

export type PromptDetailResponse = {
  ok: boolean;
  can_edit?: boolean;
  prompt?: PromptTemplate;
  error?: string;
  details?: string[];
};

export type PromptPreviewResponse = {
  ok: boolean;
  preview?: {
    prompt_key: string;
    output: unknown;
  };
  error?: string;
  details?: string[];
};

export type PromptAnnotation = {
  id: number;
  body: string;
  created_by: string;
  created_at: string;
};

export type PromptAnnotationListResponse = {
  ok: boolean;
  annotations?: PromptAnnotation[];
  error?: string;
  details?: string[];
};

export type PromptAnnotationCreateResponse = {
  ok: boolean;
  annotation?: PromptAnnotation;
  error?: string;
  details?: string[];
};
