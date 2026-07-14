import { asArray, asObject, textValue, type JsonObject } from "../../../lib/workflow";
import { Confidence, EmptyRendererState } from "./RendererPrimitives";

type ConceptGroup = {
  key: string;
  sentence: string;
  items: JsonObject[];
};

function groupConceptsBySentence(concepts: JsonObject[]): ConceptGroup[] {
  const groups: ConceptGroup[] = [];
  const indexByKey = new Map<string, number>();

  concepts.forEach((concept, index) => {
    const key = textValue(concept.chunk_id) || `chunk-${index}`;
    const sentence = textValue(concept.normalized_text || concept.anon);
    let groupIndex = indexByKey.get(key);
    if (groupIndex === undefined) {
      groupIndex = groups.length;
      indexByKey.set(key, groupIndex);
      groups.push({ key, sentence, items: [] });
    }
    groups[groupIndex].items.push(concept);
  });

  return groups;
}

export function ConceptCandidateSetView({ payload }: { payload: JsonObject }) {
  const allConcepts = asArray(payload.concept_candidates).map(asObject);
  const concepts = allConcepts.filter((concept) => {
    const span = asObject(concept.source_span);
    return Boolean(concept.concept || span.text);
  });
  if (!concepts.length) return <EmptyRendererState />;

  const groups = groupConceptsBySentence(concepts);

  return (
    <div className="structured-stack">
      {groups.map((group) => (
        <div className="concept-group" key={group.key}>
          {group.sentence ? <p className="concept-sentence">{group.sentence}</p> : null}
          <div className="concept-chip-row">
            {group.items.map((concept, index) => {
              const span = asObject(concept.source_span);
              const term = textValue(concept.concept || concept.source_concept || concept.candidate || span.text);
              return (
                <span className="concept-chip" key={`${term}-${index}`} title={textValue(span.text) || undefined}>
                  <span>{term || `Conceito ${index + 1}`}</span>
                  <Confidence value={concept.confidence || concept.score || payload.confidence} />
                </span>
              );
            })}
          </div>
        </div>
      ))}
    </div>
  );
}
