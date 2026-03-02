export interface SnomedCode {
  code: string;
  display: string;
  system: string;
}

export interface FhirResource {
  resourceType?: string;
  [key: string]: unknown;
}

export interface ClinicalChunk {
  id: number;
  raw: string;
  anon: string;
  normalized: string;
  clinical_category: string;
  concepts_text: string;
  primary_snomed: Record<string, unknown>;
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
  blocos: ClinicalBlock[];
  chunks: ClinicalChunk[];
}

export const PIPELINE_STAGES = [
  "Bruto",
  "Anonimizar",
  "Blocos",
  "Segmentar",
  "Categorizar",
  "Normalizar",
  "Conceitos",
  "SNOMED",
  "FHIR",
] as const;

export type PipelineStage = (typeof PIPELINE_STAGES)[number];
