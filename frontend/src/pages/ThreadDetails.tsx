import ClinicalApp from "@/components/ClinicalApp";
import { useParams } from "react-router-dom";

const ThreadDetails = () => {
  const { threadId } = useParams();
  return <ClinicalApp initialThreadId={threadId || null} />;
};

export default ThreadDetails;
