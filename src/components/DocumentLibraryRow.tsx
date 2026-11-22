import { useState } from "react";
import { FileText, ExternalLink, RefreshCw, X } from "lucide-react";
import { supabase } from "@/integrations/supabase/client";

type Props = {
  title: string;
  detail: string;
  addedAt: string;
  storagePath?: string;
  status: string;
  errorMessage: string | null;
  onRetry: () => void;
  onDelete: () => void;
};

export default function DocumentLibraryRow({ title, detail, addedAt, storagePath, status, errorMessage, onRetry, onDelete }: Props) {
  const [opening, setOpening] = useState(false);
  const [openError, setOpenError] = useState("");
  const [fileUrl, setFileUrl] = useState("");

  async function openDocument() {
    if (!storagePath) return;
    setOpening(true);
    setOpenError("");
    setFileUrl("");
    const { data, error } = await supabase.storage.from("learning-materials").createSignedUrl(storagePath, 300);
    setOpening(false);
    if (error || !data?.signedUrl) {
      setOpenError(error?.message || "A secure link could not be created.");
      return;
    }
    setFileUrl(data.signedUrl);
  }

  return <article className="material-row">
    <span className="recent-icon document"><FileText size={17}/></span>
    <div className="material-main">
      <strong>{title}</strong>
      <small>{detail} · Added {new Date(addedAt).toLocaleDateString()}</small>
      {errorMessage && <small className="mt-1 block text-xs font-medium text-rose-700">Processing error: {errorMessage}</small>}
      {openError && <small className="mt-1 block text-xs font-medium text-rose-700">File access error: {openError}</small>}
    </div>
    <span className={`status-pill ${status}`}><span/>{status}</span>
    {storagePath && (fileUrl ? <a className="small-outline" href={fileUrl} target="_blank" rel="noreferrer"><ExternalLink size={14}/>Open file</a> : <button className="small-outline" onClick={() => void openDocument()} disabled={opening}>
      <ExternalLink size={14}/>{opening ? "Preparing…" : "Get secure link"}
    </button>)}
    {storagePath && <button className="small-outline" onClick={onRetry} disabled={status === "processing"}>
      <RefreshCw size={14}/>{status === "ready" ? "Reprocess" : status === "failed" ? "Retry processing" : status === "processing" ? "Processing…" : "Process"}
    </button>}
    <button className="more-button" onClick={onDelete} aria-label={`Remove ${title}`}><X size={15}/></button>
  </article>;
}
