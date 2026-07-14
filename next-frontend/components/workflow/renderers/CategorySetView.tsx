import { asArray, asObject, textValue, type JsonObject } from "../../../lib/workflow";
import { Confidence, EmptyRendererState } from "./RendererPrimitives";

export function CategorySetView({ payload }: { payload: JsonObject }) {
  const categories = asArray(payload.categories).map(asObject);
  if (!categories.length) return <EmptyRendererState />;

  return (
    <div className="structured-list">
      {categories.map((category, index) => {
        const label = textValue(category.category || category.name || category.label || `Categoria ${index + 1}`);
        return (
          <div className="structured-row" key={`${label}-${index}`}>
            <div>
              <strong>{label}</strong>
              <span>{textValue(category.reason || category.source || category.chunk_id)}</span>
            </div>
            <Confidence value={category.confidence || category.score || payload.confidence} />
          </div>
        );
      })}
    </div>
  );
}

