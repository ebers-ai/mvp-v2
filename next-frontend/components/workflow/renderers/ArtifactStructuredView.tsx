import { type JsonObject } from "../../../lib/workflow";
import { AssertionResultSetView } from "./AssertionResultSetView";
import { CategorySetView } from "./CategorySetView";
import { ConceptCandidateSetView } from "./ConceptCandidateSetView";
import { DocumentPreparationResultView } from "./DocumentPreparationResultView";
import { FhirPublicationReceiptView } from "./FhirPublicationReceiptView";
import { FhirTransactionCandidateView } from "./FhirTransactionCandidateView";
import { FhirValidationResultView } from "./FhirValidationResultView";
import { GroundingValidationResultView } from "./GroundingValidationResultView";
import { IngestionResultView } from "./IngestionResultView";
import { ReconciliationResultView } from "./ReconciliationResultView";
import { TerminologyMappingResultView } from "./TerminologyMappingResultView";
import { UnknownArtifactView } from "./UnknownArtifactView";

export function ArtifactStructuredView({
  schemaName,
  payload,
  relatedPayloads,
  onPayloadChange
}: {
  schemaName: string;
  payload: JsonObject;
  relatedPayloads?: Record<string, JsonObject>;
  onPayloadChange: (payload: JsonObject) => void;
}) {
  if (schemaName === "IngestionResult") return <IngestionResultView payload={payload} />;
  if (schemaName === "DocumentPreparationResult") {
    return <DocumentPreparationResultView payload={payload} sourcePayload={relatedPayloads?.IngestionResult} />;
  }
  if (schemaName === "CategorySet") return <CategorySetView payload={payload} />;
  if (schemaName === "ConceptCandidateSet") return <ConceptCandidateSetView payload={payload} />;
  if (schemaName === "AssertionResultSet") return <AssertionResultSetView payload={payload} />;
  if (schemaName === "TerminologyMappingResult") return <TerminologyMappingResultView payload={payload} onPayloadChange={onPayloadChange} />;
  if (schemaName === "FhirTransactionCandidate") return <FhirTransactionCandidateView payload={payload} />;
  if (schemaName === "ReconciliationResult") return <ReconciliationResultView payload={payload} />;
  if (schemaName === "GroundingValidationResult") return <GroundingValidationResultView payload={payload} />;
  if (schemaName === "FhirValidationResult") return <FhirValidationResultView payload={payload} />;
  if (schemaName === "FhirPublicationReceipt") return <FhirPublicationReceiptView payload={payload} />;
  return <UnknownArtifactView payload={payload} schemaName={schemaName} />;
}
