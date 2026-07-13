export interface SnomedCode {
  code: string;
  display: string;
  system: string;
}

export interface FhirResource {
  resourceType?: string;
  [key: string]: unknown;
}

export type JsonRecord = Record<string, unknown>;

export interface AssertionFhirMapping {
  resource_type?: string | null;
  status_hint?: string | null;
  verification_hint?: string | null;
  disabled?: boolean;
  reason?: string;
  [key: string]: unknown;
}

export interface ClinicalEntity {
  entity_id?: string;
  chunk_id?: string;
  original_text?: string;
  normalized_text?: string;
  normalized_entity?: string;
  source_concept?: string;
  semantic_type?: string;
  semantic_role?: string;
  evidence_sentence?: string;
  character_offsets?: JsonRecord;
  source_span?: JsonRecord;
  surface_span?: string;
  derivation_type?: string;
  assertion_status?: string;
  temporality?: string;
  experiencer?: string;
  certainty?: string;
  cue_id?: string | null;
  cue_text?: string | null;
  rule_ids_applied?: string[];
  context_confidence?: number;
  requires_human_review?: boolean;
  review_reason?: string | null;
  blocking_reason?: string | null;
  fhir_mapping?: AssertionFhirMapping | null;
  [key: string]: unknown;
}

export interface AssertionMetricSet {
  total_entities?: number;
  reviewed_entities?: number;
  review_rate?: number;
  fhir_blocked_count?: number;
  missing_snomed_candidate?: number;
  assertion_conflicts?: number;
  scope_errors?: number;
  low_confidence_entities?: number;
  cue_inside_entity_span_count?: number;
  scope_crossed_list_separator_count?: number;
  scope_crossed_section_boundary_count?: number;
  metadata_mapped_to_fhir_count?: number;
  absent_condition_confirmed_count?: number;
  negated_procedure_completed_count?: number;
  empty_chunk_id_count?: number;
  critical_context_errors?: number;
  fhir_disabled_count?: number;
  section_header_count?: number;
  qualifier_count?: number;
  body_site_isolated_count?: number;
  semantic_type_corrected_count?: number;
  [key: string]: unknown;
}

export interface ScientificMetricSet {
  entity_precision?: number | null;
  entity_recall?: number | null;
  entity_f1?: number | null;
  assertion_accuracy?: number | null;
  assertion_macro_f1?: number | null;
  assertion_f1_by_class?: JsonRecord;
  scope_error_rate_against_gold?: number | null;
  hallucination_rate?: number | null;
  critical_error_rate?: number | null;
  review_rate?: number | null;
  todo?: string;
  [key: string]: unknown;
}

export interface ContextMetrics extends AssertionMetricSet {
  engineering?: AssertionMetricSet;
  scientific?: ScientificMetricSet;
}

export interface AssertionDetectionData {
  clinical_entities?: ClinicalEntity[];
  debug?: JsonRecord;
  metrics?: ContextMetrics;
  [key: string]: unknown;
}

export interface ClinicalChunk {
  id: number;
  chunk_id?: string;
  paragrafo?: string;
  raw: string;
  anon: string;
  normalized: string;
  clinical_category: string;
  concepts_raw?: string;
  concepts_anchored?: JsonRecord[];
  concepts_audit?: JsonRecord[];
  concepts_text: string;
  clinical_entities: ClinicalEntity[];
  context_debug: JsonRecord;
  context_metrics: ContextMetrics;
  assertion_detection: AssertionDetectionData;
  primary_snomed: Record<string, unknown>;
  snomed_audit?: JsonRecord[];
  fhir_structured: FhirResource;
  status: string;
  error: string | null;
}

export interface ClinicalBlock {
  titulo_detectado: string;
  linhas: string[];
}

export interface ClinicalData {
  clinical_text_raw: string;
  clinical_text: string;
  phi_map?: JsonRecord;
  blocos: ClinicalBlock[];
  chunks: ClinicalChunk[];
  processing_metadata: {
    assertion_detection?: {
      engineering_metrics?: AssertionMetricSet;
      scientific_metrics?: ScientificMetricSet;
      [key: string]: unknown;
    };
    context_metrics?: AssertionMetricSet;
    persistence?: {
      ok?: boolean;
      reason?: string;
      error?: string;
      [key: string]: unknown;
    };
    [key: string]: unknown;
  };
}

export const PIPELINE_NODES = [
  { id: "preprocess", label: "Preprocess" },
  { id: "anonymize", label: "Anonymize" },
  { id: "segment", label: "Segment" },
  { id: "categorize", label: "Categorize" },
  { id: "normalize", label: "Normalize" },
  { id: "concepts", label: "Concepts" },
  { id: "assertion_detection", label: "Assertion" },
  { id: "snomed", label: "SNOMED" },
  { id: "fhir", label: "FHIR" },
] as const;

export type PipelineStage = (typeof PIPELINE_NODES)[number]["id"];

export const PIPELINE_STAGES = PIPELINE_NODES.map((node) => node.id) as PipelineStage[];
