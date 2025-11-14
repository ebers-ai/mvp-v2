// src/lib/types/hitl.ts

export type HitlStageId =
  | "review_pre_process"
  | "review_segment"
  | "review_normalization"
  | "review_concept"
  | "review_snomed";

export type HitlFieldType = "checkbox" | "textarea" | "button-group" | "editable-text";

export interface HitlField {
  type: HitlFieldType;
  name: string;
  label?: string;
  // para casos como button-group / per_chunk, etc.
  options?: string[];
  per_chunk?: boolean;
}

export interface HitlFormSchema {
  stage: HitlStageId;
  type: "form" | "chunks_review" | "concepts_review" | "snomed_review";
  title: string;
  description?: string;
  fields?: HitlField[];
  // dados brutos que o backend mandou (original/anon, chunks, etc.)
  data?: Record<string, any>;
  chunks?: any[];
  actions?: any[];
  concept_fields?: any[];
}

export interface ClinicalHitlState {
  hitl_stage?: HitlStageId | null;
  hitl_ui_schema?: HitlFormSchema | null;
}

export interface HitlSubmitPayload {
  stage: HitlStageId;
  data: Record<string, any>;
}
