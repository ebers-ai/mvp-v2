interface StatusIndicatorProps {
  status: string;
}

const StatusIndicator = ({ status }: StatusIndicatorProps) => {
  const getStatusColor = () => {
    switch (status) {
      case "segmented":
      case "normalized":
      case "fhir_structured":
      case "postcoord":
        return "bg-status-warning";
      case "snomed_coded":
        return "bg-status-success";
      case "categorized":
        return "bg-status-warning";
      case "error":
        return "bg-status-error";
      default:
        return "bg-muted";
    }
  };

  const getLabel = () => {
    switch (status) {
      case "segmented":
        return "Segmentado";
      case "normalized":
        return "Normalizado";
      case "fhir_structured":
        return "FHIR";
      case "postcoord":
        return "SNOMED";
      case "snomed_coded":
        return "Codificado";
      case "categorized":
        return "Categorizado";
      case "error":
        return "Erro";
      default:
        return "Desconhecido";
    }
  };

  return (
    <div className="flex items-center gap-1.5">
      <span className={`inline-block h-2 w-2 rounded-full ${getStatusColor()}`} />
      <span className="text-xs text-muted-foreground font-mono">{getLabel()}</span>
    </div>
  );
};

export default StatusIndicator;
