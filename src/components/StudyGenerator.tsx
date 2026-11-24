import { useState, type FormEvent } from "react";
import type { Session } from "@supabase/supabase-js";
import { Sparkles } from "lucide-react";
import { toast } from "sonner";
import { aiApi } from "@/lib/aiApi";

type SourceDocument = { id: string; status: string; original_name: string };

export default function StudyGenerator({ session, documents, onGenerated }: { session: Session; documents: SourceDocument[]; onGenerated: () => Promise<void> }) {
  const [sourceText, setSourceText] = useState("");
  const [kind, setKind] = useState("quiz");
  const [topic, setTopic] = useState("");
  const [difficulty, setDifficulty] = useState("medium");
  const [questionCount, setQuestionCount] = useState(10);
  const [documentIds, setDocumentIds] = useState<string[]>([]);
  const [generating, setGenerating] = useState(false);
  const [generated, setGenerated] = useState<{ title: string; topic: string; difficulty: string; questionCount: number } | null>(null);
  const readyDocuments = documents.filter(document => document.status === "ready");
  const hasSource = sourceText.trim().length >= 30 || documentIds.length > 0;
  const topicMissing = kind === "quiz" && !topic.trim();

  async function generate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!hasSource) {
      toast.error("Add at least 30 characters of source text or select a processed document.");
      return;
    }
    if (topicMissing) {
      toast.error("Add a topic so your saved quiz and analytics are labeled correctly.");
      return;
    }
    setGenerating(true);
    setGenerated(null);
    try {
      const queued = await aiApi.generate(session, { source_text: sourceText.trim(), kind, topic: topic.trim(), difficulty, question_count: questionCount, document_ids: documentIds });
      toast.message("Study material generation queued");
      const completed = await aiApi.waitForJob(session, queued.job_id);
      const result = completed.result;
      const content = result.content as { questions?: unknown[] } | undefined;
      const count = kind === "quiz" ? content?.questions?.length || questionCount : 0;
      const title = kind === "quiz" ? `Quiz: ${topic.trim()}` : `Generated ${kind}`;
      setGenerated({ title, topic: topic.trim() || "General", difficulty, questionCount: count });
      await onGenerated();
      toast.success("Generated and saved to your interactive quiz library.");
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Generation service unavailable");
    } finally {
      setGenerating(false);
    }
  }

  return <section className="panel generator-panel">
    <div className="panel-heading"><div><span className="eyebrow">SOURCE-BASED STUDY MATERIAL</span><h3>Create a practice quiz</h3><p className="generator-description">Choose your source and quiz settings. Selected documents are combined with any pasted text and sent as the generation source.</p></div><span className="online-dot">{import.meta.env.VITE_AI_API_URL ? "CONNECTED API" : "LOCAL / OPTIONAL AI"}</span></div>
    <form className="study-generator-form" onSubmit={event => void generate(event)}>
      <label className="generator-label">Paste notes or reading (optional if you select a document)<textarea rows={5} maxLength={30000} value={sourceText} onChange={event => setSourceText(event.target.value)} placeholder="Paste source material here. Questions will be based only on this text…"/></label>
      <div className="generator-settings">
        <label>Material type<select value={kind} onChange={event => setKind(event.target.value)}><option value="quiz">Interactive quiz</option><option value="summary">Chapter summary</option><option value="notes">Study notes</option><option value="concepts">Key concepts</option><option value="flashcards">Flashcards</option></select></label>
        <label>Topic{kind === "quiz" && <span className="required-mark">Required for quiz</span>}<input value={topic} onChange={event => setTopic(event.target.value)} maxLength={300} placeholder="e.g. Cell biology" required={kind === "quiz"}/></label>
        <label>Difficulty<select value={difficulty} onChange={event => setDifficulty(event.target.value)}><option value="easy">Easy</option><option value="medium">Medium</option><option value="hard">Hard</option></select></label>
        {kind === "quiz" && <label>Question count<select value={questionCount} onChange={event => setQuestionCount(Number(event.target.value))}>{[3, 5, 10, 15, 20].map(count => <option key={count} value={count}>{count} questions</option>)}</select></label>}
      </div>
      <fieldset className="source-picker"><legend>Processed source documents <span>(optional; select one or more)</span></legend>{readyDocuments.length ? <div className="source-document-list">{readyDocuments.map(document => <label className="source-document-option" key={document.id}><input type="checkbox" checked={documentIds.includes(document.id)} onChange={event => setDocumentIds(current => event.target.checked ? [...current, document.id] : current.filter(id => id !== document.id))}/><span className="source-checkbox" aria-hidden="true"/><span><strong>{document.original_name}</strong><small>Processed and ready</small></span></label>)}</div> : <p className="source-empty">No processed documents yet. Upload and process a document in your Study Library, or paste text above.</p>}</fieldset>
      {!hasSource && <p className="generator-hint">Provide 30 or more characters, or choose a processed document.</p>}
      <button className="primary-btn generator-submit" disabled={generating || !hasSource || topicMissing}>{generating ? <><span className="generator-spinner"/> Creating your material…</> : <>Generate and save <Sparkles size={15}/></>}</button>
    </form>
    {generated && <div className="generation-success" role="status"><span className="generation-success-icon"><Sparkles size={17}/></span><div><strong>{generated.title} added to your library</strong><p>{generated.topic} · {generated.difficulty} · {generated.questionCount} questions. Open the quiz below when you’re ready.</p></div></div>}
  </section>;
}
