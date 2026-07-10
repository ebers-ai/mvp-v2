import { useState } from "react";
import { ClinicalData } from "@/types/clinical";
import { ChevronRight, FileText, Shield, Layers, Box } from "lucide-react";

interface TreeViewProps {
  data: ClinicalData;
}

interface TreeNodeProps {
  label: string;
  icon?: React.ReactNode;
  children?: React.ReactNode;
  content?: string | object;
  depth?: number;
  onSelect?: (content: string) => void;
}

const TreeNode = ({ label, icon, children, content, depth = 0, onSelect }: TreeNodeProps) => {
  const [expanded, setExpanded] = useState(depth < 2);
  const hasChildren = !!children;
  const hasContent = !!content;

  const handleClick = () => {
    if (hasChildren) {
      setExpanded(!expanded);
    }
    if (hasContent && onSelect) {
      onSelect(typeof content === "string" ? content : JSON.stringify(content, null, 2));
    }
  };

  return (
    <div className="relative">
      {depth > 0 && (
        <div
          className="absolute left-0 top-0 bottom-0 border-l border-border"
          style={{ marginLeft: `${(depth - 1) * 20 + 8}px` }}
        />
      )}
      <button
        onClick={handleClick}
        className="w-full flex items-center gap-2 py-1.5 text-sm hover:bg-accent/30 rounded transition-colors duration-150 group"
        style={{ paddingLeft: `${depth * 20 + 8}px` }}
      >
        {hasChildren ? (
          <ChevronRight
            className={`h-3 w-3 text-muted-foreground transition-transform duration-200 ${
              expanded ? "rotate-90" : ""
            }`}
          />
        ) : (
          <span className="w-3" />
        )}
        {icon && <span className="text-muted-foreground">{icon}</span>}
        <span className={`font-mono text-xs ${hasContent ? "text-foreground group-hover:text-foreground" : "text-muted-foreground"}`}>
          {label}
        </span>
      </button>
      {expanded && hasChildren && (
        <div className="animate-fade-in">{children}</div>
      )}
    </div>
  );
};

const TreeView = ({ data }: TreeViewProps) => {
  const [selectedContent, setSelectedContent] = useState<string | null>(null);
  const getBlockTitle = (bloco: unknown, index: number) => {
    if (bloco && typeof bloco === "object" && "titulo_detectado" in bloco) {
      return String((bloco as { titulo_detectado?: unknown }).titulo_detectado || `Bloco ${index + 1}`);
    }
    if (typeof bloco === "string") return bloco || `Bloco ${index + 1}`;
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

  return (
    <div className="flex flex-col md:flex-row gap-4 h-full">
      <div className="w-full md:w-1/2 overflow-y-auto border border-border rounded-lg bg-card p-2">
        <TreeNode
          label="Texto Clínico Bruto"
          icon={<FileText className="h-3.5 w-3.5" />}
          content={data.clinical_text_raw}
          onSelect={setSelectedContent}
        >
          <TreeNode
            label="Anonimizado"
            icon={<Shield className="h-3.5 w-3.5" />}
            depth={1}
            content={data.clinical_text}
            onSelect={setSelectedContent}
          >
            <TreeNode
              label="Blocos"
              icon={<Layers className="h-3.5 w-3.5" />}
              depth={2}
            >
              {data.blocos.map((bloco, index) => (
                <TreeNode
                  key={`${getBlockTitle(bloco, index)}-${index}`}
                  label={getBlockTitle(bloco, index)}
                  icon={<FileText className="h-3.5 w-3.5" />}
                  depth={3}
                  content={getBlockText(bloco)}
                  onSelect={setSelectedContent}
                />
              ))}
              {data.chunks.map((chunk) => (
                <TreeNode
                  key={chunk.id}
                  label={`Fragmento ${chunk.id}`}
                  icon={<Box className="h-3.5 w-3.5" />}
                  depth={3}
                >
                  <TreeNode label="Bruto" depth={4} content={chunk.raw} onSelect={setSelectedContent} />
                  <TreeNode label="Normalizado" depth={4} content={chunk.normalized} onSelect={setSelectedContent} />
                  <TreeNode label="Conceitos" depth={4} content={chunk.concepts_text} onSelect={setSelectedContent} />
                  <TreeNode label="Assertion Detection" depth={4} content={chunk.assertion_detection} onSelect={setSelectedContent} />
                  <TreeNode label="Context Metrics" depth={4} content={chunk.context_metrics} onSelect={setSelectedContent} />
                  <TreeNode label="SNOMED" depth={4} content={chunk.primary_snomed} onSelect={setSelectedContent} />
                  <TreeNode label="FHIR" depth={4} content={chunk.fhir_structured} onSelect={setSelectedContent} />
                </TreeNode>
              ))}
              <TreeNode
                label="Processing Metadata"
                icon={<Layers className="h-3.5 w-3.5" />}
                depth={3}
                content={data.processing_metadata}
                onSelect={setSelectedContent}
              />
            </TreeNode>
          </TreeNode>
        </TreeNode>
      </div>

      <div className="w-full md:w-1/2 border border-border rounded-lg bg-card p-4 overflow-y-auto min-h-[200px]">
        {selectedContent ? (
          <pre className="text-xs font-mono leading-relaxed text-foreground/80 whitespace-pre-wrap">
            {selectedContent}
          </pre>
        ) : (
          <div className="flex items-center justify-center h-full text-muted-foreground text-xs font-mono">
            Selecione um nó para ver o conteúdo
          </div>
        )}
      </div>
    </div>
  );
};

export default TreeView;
