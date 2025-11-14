// src/lib/stages/index.tsx
"use client";

import React from "react";
import { ClinicalHitlState, HitlSubmitPayload, HitlFormSchema, HitlStageId } from "../types/hitl";
import { ReviewPreProcessStage } from "./review-pre-process";

export interface HitlStageRendererProps {
  stage: HitlStageId;
  schema: HitlFormSchema;
  onSubmit: (payload: HitlSubmitPayload) => void;
}

// Mapa de estágio → componente React
const STAGE_RENDERERS: Partial<Record<HitlStageId, React.FC<HitlStageRendererProps>>> = {
  review_pre_process: ReviewPreProcessStage,
  // depois você adiciona:
  // review_segment: ReviewSegmentStage,
  // review_normalization: ReviewNormalizationStage,
  // ...
};

interface HitlPanelProps {
  state: ClinicalHitlState | null | undefined;
  onSubmit: (payload: HitlSubmitPayload) => void;
}

/**
 * Componente único que olha para hitl_stage + hitl_ui_schema
 * e decide qual "tela HITL" desenhar.
 */
export function HitlPanel({ state, onSubmit }: HitlPanelProps) {
  if (!state) return null;

  const stage = state.hitl_stage;
  const schema = state.hitl_ui_schema;

  if (!stage || !schema) return null;

  const Renderer = STAGE_RENDERERS[stage];
  if (!Renderer) return null;

  return <Renderer stage={stage} schema={schema} onSubmit={onSubmit} />;
}
