import { useState } from "react";
import { ClinicalData } from "@/types/clinical";
import { mockClinicalData } from "../data/mockData";
import PipelineView from "./PipelineView";
import TreeView from "./TreeView";
import { FolderTree, Send, Workflow } from "lucide-react";
import { useIsMobile } from "@/hooks/use-mobile";

type ViewMode = "pipeline" | "tree";

const ClinicalApp = () => {
  const [inputText, setInputText] = useState("");
  const [viewMode, setViewMode] = useState<ViewMode>("pipeline");
  const [data, setData] = useState<ClinicalData | null>(null);
  const [processed, setProcessed] = useState(false);
  const [submittedTexts, setSubmittedTexts] = useState<string[]>([]);
  const isMobile = useIsMobile();

  const handleProcess = () => {
    const trimmedInput = inputText.trim();
    if (!trimmedInput) return;

    setSubmittedTexts((prev) => [...prev, trimmedInput]);
    setData(mockClinicalData);
    setProcessed(true);
    setInputText("");
  };

  if (isMobile) {
    return (
      <div className="flex flex-col h-screen overflow-hidden bg-background">
        {/* Header */}
        <div className="p-4 border-b border-border flex items-center gap-2.5 shrink-0">
          <img
            src="/img/icon.jpg"
            alt="Ícone do Ebers"
            className="h-8 w-8 rounded-sm object-cover"
          />
          <h1 className="text-sm font-semibold tracking-tight text-foreground">
            Estruturação Clínica
          </h1>
        </div>

        {/* Main content */}
        <div className="flex-1 overflow-y-auto p-4 pb-36">
          {data && processed ? (
            viewMode === "pipeline" ? (
              <PipelineView data={data} />
            ) : (
              <TreeView data={data} />
            )
          ) : (
            <div className="flex-1 flex items-center justify-center h-full">
              <div className="text-center space-y-2">
                <img
                  src="/img/icon.jpg"
                  alt="Ícone do Ebers"
                  className="h-20 w-20 rounded-md object-cover opacity-30 mx-auto"
                />
                <p className="text-sm text-muted-foreground font-mono">
                  Cole o texto clínico e pressione Enviar
                </p>
              </div>
            </div>
          )}
        </div>

        <div className="fixed inset-x-0 bottom-0 z-50 border-t border-border bg-background">
          <div className="px-4 py-3 border-b border-border">
            <label className="text-[10px] font-mono text-muted-foreground uppercase tracking-wider">
              Input Clínico
            </label>
            <div className="mt-2 flex items-center gap-2">
              <input
                value={inputText}
                onChange={(e) => setInputText(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") handleProcess();
                }}
                placeholder="Cole o texto clínico..."
                className="h-9 w-full rounded-md border border-border bg-card px-3 text-sm text-foreground focus:outline-none focus:ring-1 focus:ring-ring font-mono placeholder:text-muted-foreground/50"
              />
              <button
                onClick={handleProcess}
                disabled={!inputText.trim()}
                className="h-9 w-9 shrink-0 rounded-md bg-foreground text-background hover:bg-foreground/90 disabled:opacity-30 disabled:cursor-not-allowed transition-colors flex items-center justify-center"
                aria-label="Enviar texto clínico"
              >
                <Send className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>

          {/* Bottom bar - Pipeline/Árvore */}
          <div className="flex">
            <button
              onClick={() => setViewMode("pipeline")}
              className={`flex-1 py-3 text-xs font-mono transition-colors duration-150 ${
                viewMode === "pipeline"
                  ? "bg-accent text-foreground"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              <span className="inline-flex items-center gap-1.5">
                <Workflow className="h-3.5 w-3.5" />
                Pipeline
              </span>
            </button>
            <button
              onClick={() => setViewMode("tree")}
              className={`flex-1 py-3 text-xs font-mono border-l border-border transition-colors duration-150 ${
                viewMode === "tree"
                  ? "bg-accent text-foreground"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              <span className="inline-flex items-center gap-1.5">
                <FolderTree className="h-3.5 w-3.5" />
                Tree
              </span>
            </button>
          </div>
        </div>
      </div>
    );
  }

  // Desktop layout (unchanged)
  return (
    <div className="flex h-screen overflow-hidden">
      {/* Left Panel */}
      <div className="w-[30%] min-w-[320px] border-r border-border flex flex-col bg-background">
        <div className="p-5 border-b border-border">
          <div className="flex items-center gap-2.5">
            <img
              src="/img/icon.jpg"
              alt="Ícone do Ebers"
              className="h-8 w-8 rounded-sm object-cover"
            />
            <h1 className="text-sm font-semibold tracking-tight text-foreground">
              Ebers
            </h1>
          </div>
          <p className="text-xs text-muted-foreground mt-1 font-mono">
            Pipeline Ontológica Clínica
          </p>
        </div>

        <div className="flex-1 p-5 flex flex-col gap-4 overflow-y-auto">
          <div className="flex-1 min-h-[260px] rounded-lg border border-border bg-card flex flex-col">
            <label className="text-xs font-mono text-muted-foreground uppercase tracking-wider">
              Entrada Clínica
            </label>
            <div className="mt-2 flex-1 min-h-0 overflow-y-auto rounded-md border border-border bg-background p-3">
              {submittedTexts.length > 0 ? (
                <div className="space-y-2">
                  {submittedTexts.map((message, index) => (
                    <div key={`${message}-${index}`} className="flex justify-end">
                      <div className="max-w-[92%] rounded-md bg-accent px-3 py-2 text-xs font-mono text-foreground whitespace-pre-wrap break-words">
                        {message}
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-xs text-muted-foreground font-mono">
                  Envie o texto clínico para processar.
                </p>
              )}
            </div>
            <div className="mt-2 flex items-center gap-2">
              <input
                value={inputText}
                onChange={(e) => setInputText(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") handleProcess();
                }}
                placeholder="Digite ou cole o texto clínico..."
                className="h-9 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground focus:outline-none focus:ring-1 focus:ring-ring font-mono placeholder:text-muted-foreground/50"
              />
              <button
                onClick={handleProcess}
                disabled={!inputText.trim()}
                className="h-9 w-9 shrink-0 rounded-md bg-foreground text-background hover:bg-foreground/90 disabled:opacity-30 disabled:cursor-not-allowed transition-colors flex items-center justify-center"
                aria-label="Enviar texto clínico"
              >
                <Send className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>

          <div className="flex rounded-lg border border-border bg-card overflow-hidden">
            <button
              onClick={() => setViewMode("pipeline")}
              className={`flex-1 py-2 text-xs font-mono transition-colors duration-150 ${
                viewMode === "pipeline"
                  ? "bg-accent text-foreground"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              <span className="inline-flex items-center gap-1.5">
                <Workflow className="h-3.5 w-3.5" />
                Pipeline
              </span>
            </button>
            <button
              onClick={() => setViewMode("tree")}
              className={`flex-1 py-2 text-xs font-mono border-l border-border transition-colors duration-150 ${
                viewMode === "tree"
                  ? "bg-accent text-foreground"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              <span className="inline-flex items-center gap-1.5">
                <FolderTree className="h-3.5 w-3.5" />
                Tree
              </span>
            </button>
          </div>
        </div>
      </div>

      {/* Right Panel */}
      <div className="flex-1 flex flex-col bg-background overflow-hidden">
        {data && processed ? (
          <div className="flex-1 p-5 overflow-y-auto">
            {viewMode === "pipeline" ? (
              <PipelineView data={data} />
            ) : (
              <TreeView data={data} />
            )}
          </div>
        ) : (
          <div className="flex-1 flex items-center justify-center">
            <div className="text-center space-y-2">
              <img
                src="/img/icon.jpg"
                alt="Ícone do Ebers"
                className="h-20 w-20 rounded-md object-cover opacity-30 mx-auto"
              />
              <p className="text-sm text-muted-foreground font-mono">
                Cole o texto clínico
              </p>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};

export default ClinicalApp;
