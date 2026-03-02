import { useState } from "react";
import { ClinicalData, PipelineStage } from "@/types/clinical";
import StageSelector from "./StageSelector";
import ChunkCard from "./ChunkCard";
import DiffViewer from "./DiffViewer";
import { Eye } from "lucide-react";

interface PipelineViewProps {
  data: ClinicalData;
}

const PipelineView = ({ data }: PipelineViewProps) => {
  const [activeStage, setActiveStage] = useState<PipelineStage>("Bruto");
  const [showDiff, setShowDiff] = useState(false);
  const getBlockTitle = (bloco: unknown, index: number) => {
    if (bloco && typeof bloco === "object" && "titulo_detectado" in bloco) {
      return String((bloco as { titulo_detectado?: unknown }).titulo_detectado || `(sem título)`);
    }
    if (typeof bloco === "string") return bloco || `(sem título)`;
    return `Bloco ${index + 1}`;
  };
  const getBlockText = (bloco: unknown) => {
    if (bloco && typeof bloco === "object" && "linhas" in bloco) {
      const linhas = (bloco as { linhas?: unknown }).linhas;
      if (Array.isArray(linhas)) return linhas.map((linha) => String(linha ?? "")).join("\n");
    }
    if (typeof bloco === "string") return bloco;
    return "";
  };

  const renderStageContent = () => {
    switch (activeStage) {
      case "Bruto":
        return (
          <div className="space-y-4">
            <h3 className="text-xs font-mono text-muted-foreground uppercase tracking-wider">
              Texto Clínico Bruto
            </h3>
            <pre className="text-sm leading-relaxed p-4 rounded-lg bg-card border border-border font-sans whitespace-pre-wrap text-foreground/80">
              {data.clinical_text_raw}
            </pre>
          </div>
        );
      case "Anonimizar":
        return (
          <div className="space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-mono text-muted-foreground uppercase tracking-wider">
                Texto Anonimizado
              </h3>
              <button
                onClick={() => setShowDiff(!showDiff)}
                className="flex items-center gap-1.5 text-xs font-mono text-muted-foreground hover:text-foreground transition-colors"
              >
                <Eye className="h-3 w-3" />
                {showDiff ? "Ocultar Diferenças" : "Mostrar Diferenças"}
              </button>
            </div>
            {showDiff ? (
              <DiffViewer
                original={data.clinical_text_raw}
                modified={data.clinical_text}
                labelOriginal="Bruto"
                labelModified="Anonimizado"
              />
            ) : (
              <pre className="text-sm leading-relaxed p-4 rounded-lg bg-card border border-border font-sans whitespace-pre-wrap text-foreground/80">
                {data.clinical_text}
              </pre>
            )}
          </div>
        );
      case "Blocos":
        return (
          <div className="space-y-4">
            <h3 className="text-xs font-mono text-muted-foreground uppercase tracking-wider">
              Blocos Clínicos
            </h3>
            <div className="space-y-2">
              {data.blocos.map((bloco, i) => (
                <div
                  key={i}
                  className="px-4 py-3 rounded-lg bg-card border border-border"
                >
                  <div className="mb-2 font-mono text-sm text-foreground/90">
                    <span className="text-muted-foreground mr-2">#{i + 1}</span>
                    {getBlockTitle(bloco, i)}
                  </div>
                  <pre className="text-sm leading-relaxed whitespace-pre-wrap text-foreground/80 font-sans">
                    {getBlockText(bloco)}
                  </pre>
                </div>
              ))}
            </div>
          </div>
        );
      default:
        return (
          <div className="space-y-4">
            <h3 className="text-xs font-mono text-muted-foreground uppercase tracking-wider">
              {activeStage} — Fragmentos
            </h3>
            <div className="space-y-3">
              {data.chunks.map((chunk) => (
                <ChunkCard key={chunk.id} chunk={chunk} />
              ))}
            </div>
          </div>
        );
    }
  };

  return (
    <div className="space-y-4">
      <StageSelector activeStage={activeStage} onStageChange={setActiveStage} />
      <div className="overflow-y-auto">{renderStageContent()}</div>
    </div>
  );
};

export default PipelineView;
