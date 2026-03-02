import { useState } from "react";
import { ClinicalChunk } from "@/types/clinical";
import StatusIndicator from "./StatusIndicator";
import { ChevronRight } from "lucide-react";

interface ChunkCardProps {
  chunk: ClinicalChunk;
}

type Section = "RAW" | "ANON" | "NORMALIZED" | "CATEGORY" | "CONCEPTS" | "SNOMED" | "FHIR";

const SECTIONS: Section[] = ["RAW", "ANON", "NORMALIZED", "CATEGORY", "CONCEPTS", "SNOMED", "FHIR"];
const SECTION_LABELS: Record<Section, string> = {
  RAW: "Bruto",
  ANON: "Anonimizado",
  NORMALIZED: "Normalizado",
  CATEGORY: "Categoria",
  CONCEPTS: "Conceitos",
  SNOMED: "SNOMED",
  FHIR: "FHIR",
};

const ChunkCard = ({ chunk }: ChunkCardProps) => {
  const [expandedSections, setExpandedSections] = useState<Section[]>([]);

  const toggle = (section: Section) => {
    setExpandedSections((prev) =>
      prev.includes(section) ? prev.filter((item) => item !== section) : [...prev, section],
    );
  };

  const getContent = (section: Section): string => {
    switch (section) {
      case "RAW":
        return chunk.raw;
      case "ANON":
        return chunk.anon;
      case "NORMALIZED":
        return chunk.normalized;
      case "CATEGORY":
        return chunk.clinical_category;
      case "CONCEPTS":
        return chunk.concepts_text;
      case "SNOMED":
        return JSON.stringify(chunk.primary_snomed, null, 2);
      case "FHIR":
        return JSON.stringify(chunk.fhir_structured, null, 2);
    }
  };

  const isJson = (section: Section) => section === "SNOMED" || section === "FHIR";

  return (
    <div className="border border-border rounded-lg bg-card animate-fade-in">
      <div className="flex items-center justify-between px-4 py-3 border-b border-border">
        <div className="flex items-center gap-3">
          <span className="text-xs font-mono text-muted-foreground">
            Fragmento #{chunk.id}
          </span>
          <span className="text-xs px-2 py-0.5 rounded bg-secondary text-muted-foreground font-mono">
            {chunk.clinical_category}
          </span>
        </div>
        <StatusIndicator status={chunk.status} />
      </div>

      <div className="divide-y divide-border">
        {SECTIONS.map((section) => (
          <div key={section}>
            <button
              onClick={() => toggle(section)}
              className="w-full flex items-center gap-2 px-4 py-2.5 text-xs font-mono text-muted-foreground hover:text-foreground hover:bg-accent/30 transition-colors duration-150"
            >
              <ChevronRight
                className={`h-3 w-3 transition-transform duration-200 ${
                  expandedSections.includes(section) ? "rotate-90" : ""
                }`}
              />
              {SECTION_LABELS[section]}
            </button>
            {expandedSections.includes(section) && (
              <div className="px-4 pb-3 animate-fade-in">
                <pre
                  className={`text-xs leading-relaxed p-3 rounded bg-secondary/50 overflow-x-auto ${
                    isJson(section)
                      ? "font-mono text-muted-foreground"
                      : "font-sans text-foreground/80 whitespace-pre-wrap"
                  }`}
                >
                  {getContent(section)}
                </pre>
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
};

export default ChunkCard;
