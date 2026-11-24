import { useMemo, useState } from "react";
import type { Session } from "@supabase/supabase-js";
import { ArrowLeft, ArrowRight, Check, Circle, RotateCcw } from "lucide-react";
import { aiApi } from "@/lib/aiApi";
import { toast } from "sonner";

type LearningItem = { id: string; kind: string; title: string; detail: string; metadata: Record<string, unknown>; created_at: string };
type QuizQuestion = { question_id: string; prompt: string; choices: { id: string; text: string }[] };
type ReviewAnswer = QuizQuestion & { selected_answer: string | null; correct_answer: string; is_correct: boolean | null; explanation: string };
type Attempt = { score: number; total_questions: number; correct_count: number; incorrect_count: number; unanswered_count: number; answers: ReviewAnswer[] };

function parseQuestions(item: LearningItem): QuizQuestion[] | null {
  try {
    const parsed = JSON.parse(item.detail);
    if (!Array.isArray(parsed.questions) || parsed.questions.length === 0) return null;
    if (!parsed.questions.every((question: QuizQuestion) => question.question_id && question.prompt && Array.isArray(question.choices) && question.choices.length === 4 && question.choices.every(choice => choice.id && choice.text))) return null;
    return parsed.questions;
  } catch {
    return null;
  }
}

export default function InteractiveQuiz({ items, session, onComplete }: { items: LearningItem[]; session: Session; onComplete: () => void }) {
  const quizzes = useMemo(() => items.filter(item => item.metadata?.generated === true && item.kind === "quiz").map(item => ({ item, questions: parseQuestions(item) })), [items]);
  const [selectedId, setSelectedId] = useState("");
  const [current, setCurrent] = useState(0);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [reviewing, setReviewing] = useState(false);
  const [submitted, setSubmitted] = useState<Attempt | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [submissionKey, setSubmissionKey] = useState("");
  const [startedAt, setStartedAt] = useState<number | null>(null);
  const selectedQuiz = quizzes.find(quiz => quiz.item.id === selectedId);
  const questions = selectedQuiz?.questions ?? [];
  const unanswered = questions.filter(question => !answers[question.question_id]).length;

  function startQuiz(id: string) {
    const quiz = quizzes.find(entry => entry.item.id === id);
    if (!quiz?.questions) return;
    setSelectedId(id);
    setCurrent(0);
    setAnswers({});
    setReviewing(false);
    setSubmitted(null);
    setSubmissionKey(crypto.randomUUID());
    setStartedAt(Date.now());
  }

  async function submitQuiz() {
    if (!selectedQuiz || !submissionKey || submitting || submitted) return;
    if (!window.confirm("Submit this quiz now? You can review your answers afterward.")) return;
    setSubmitting(true);
    try {
      const elapsed = startedAt === null ? undefined : Math.max(0, Math.floor((Date.now() - startedAt) / 1000));
      const result = await aiApi.submitQuiz(session, { learning_item_id: selectedQuiz.item.id, idempotency_key: submissionKey, selected_answers: answers, duration_seconds: elapsed });
      setSubmitted({ score: result.score, total_questions: result.total_questions, correct_count: result.correct_count, incorrect_count: result.incorrect_count, unanswered_count: result.unanswered_count, answers: result.answers });
      setReviewing(false);
      onComplete();
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Your quiz could not be saved. Retry the same submission.");
    } finally {
      setSubmitting(false);
    }
  }

  function backToQuizzes() {
    setSelectedId("");
    setSubmitted(null);
    setReviewing(false);
  }

  if (!selectedQuiz) return <section className="panel quiz-library">
    <div className="panel-heading"><div><span className="eyebrow">ACTIVE RECALL</span><h3>Your interactive quizzes</h3></div><span className="quiz-count">{quizzes.length} saved</span></div>
    {quizzes.length === 0 ? <div className="quiz-empty"><span className="quiz-empty-icon"><Check size={20}/></span><div><strong>Your next quiz starts with a source.</strong><p>Generate a multiple-choice quiz above from notes or processed documents. Your attempt history will power the learning insights.</p></div></div> : <div className="quiz-list">{quizzes.map(({ item, questions: quizQuestions }) => <article className="quiz-list-card" key={item.id}><div><span className="eyebrow">{String(item.metadata?.difficulty || "medium").toUpperCase()} · {quizQuestions?.length ?? 0} QUESTIONS</span><h4>{item.title}</h4><p>{String(item.metadata?.topic || "General")} · Created {new Date(item.created_at).toLocaleDateString()}</p></div>{quizQuestions ? <button className="small-outline" onClick={() => startQuiz(item.id)}>Start quiz <ArrowRight size={14}/></button> : <span className="quiz-unavailable">No verified answer key</span>}</article>)}</div>}
  </section>;

  if (!questions.length || !selectedQuiz) return null;
  const question = questions[current];
  const topic = String(selectedQuiz.item.metadata?.topic || "General");
  const difficulty = String(selectedQuiz.item.metadata?.difficulty || "medium");

  if (submitted) return <section className="panel quiz-workspace">
    <button className="subtle-link quiz-back" onClick={backToQuizzes}><ArrowLeft size={14}/> All quizzes</button>
    <div className="quiz-result-heading"><span className="eyebrow">QUIZ COMPLETE · {topic}</span><h3>{submitted.score}% <span>score</span></h3><p>{submitted.correct_count} correct · {submitted.incorrect_count} incorrect · {submitted.unanswered_count} unanswered</p></div>
    <div className="quiz-result-stats"><div><strong>{submitted.correct_count}</strong><span>Correct</span></div><div><strong>{submitted.incorrect_count}</strong><span>Incorrect</span></div><div><strong>{submitted.unanswered_count}</strong><span>Unanswered</span></div></div>
    <div className="quiz-review-list"><div className="quiz-review-title"><div><span className="eyebrow">ANSWER REVIEW</span><h4>Learn from each question</h4></div><span>{difficulty} · {submitted.total_questions} questions</span></div>{submitted.answers.map((answer, index) => <article className={`quiz-answer-review ${answer.is_correct === true ? "correct" : answer.is_correct === false ? "incorrect" : "unanswered"}`} key={answer.question_id}><div className="quiz-answer-top"><span className="quiz-number">{String(index + 1).padStart(2, "0")}</span><strong>{answer.prompt}</strong><span className="quiz-result-pill">{answer.is_correct === true ? "Correct" : answer.is_correct === false ? "Review" : "Skipped"}</span></div><div className="quiz-answer-choices">{answer.choices.map(choice => <div className={`quiz-answer-choice ${choice.id === answer.correct_answer ? "answer-key" : ""} ${choice.id === answer.selected_answer && choice.id !== answer.correct_answer ? "answer-wrong" : ""}`} key={choice.id}><b>{choice.id}</b><span>{choice.text}</span>{choice.id === answer.correct_answer && <Check size={15}/>}</div>)}</div><p className="quiz-explanation"><strong>Why:</strong> {answer.explanation}</p></article>)}</div>
    <button className="primary-btn" onClick={() => startQuiz(selectedQuiz.item.id)}><RotateCcw size={15}/> Try again</button>
  </section>;

  return <section className="panel quiz-workspace">
    <div className="quiz-topline"><button className="subtle-link" onClick={backToQuizzes}><ArrowLeft size={14}/> All quizzes</button><span>{topic} <i>·</i> {difficulty}</span></div>
    <div className="quiz-title-row"><div><span className="eyebrow">QUESTION {String(current + 1).padStart(2, "0")} OF {String(questions.length).padStart(2, "0")}</span><h3>{selectedQuiz.item.title}</h3></div><span className="quiz-answered-count">{Object.keys(answers).length} / {questions.length} answered</span></div>
    <div className="quiz-progress-track" role="progressbar" aria-label="Quiz progress" aria-valuemin={0} aria-valuemax={questions.length} aria-valuenow={Object.keys(answers).length}><span style={{ width: `${Object.keys(answers).length / questions.length * 100}%` }}/></div>
    <div className="quiz-question-layout"><nav className="quiz-question-nav" aria-label="Question navigation">{questions.map((entry, index) => <button key={entry.question_id} className={`${current === index ? "active" : ""} ${answers[entry.question_id] ? "answered" : ""}`} onClick={() => { setReviewing(false); setCurrent(index); }} aria-label={`Question ${index + 1}${answers[entry.question_id] ? ", answered" : ", unanswered"}`}><span>{String(index + 1).padStart(2, "0")}</span>{answers[entry.question_id] ? <Check size={14}/> : <Circle size={12}/>}</button>)}</nav>
      <div className="quiz-question-card"><span className="quiz-question-index">QUESTION {current + 1}</span><h4>{question.prompt}</h4><div className="quiz-choice-list">{question.choices.map(choice => <button type="button" key={choice.id} className={`quiz-choice ${answers[question.question_id] === choice.id ? "selected" : ""}`} onClick={() => setAnswers(value => ({ ...value, [question.question_id]: choice.id }))} aria-pressed={answers[question.question_id] === choice.id}><span className="quiz-choice-letter">{choice.id}</span><span>{choice.text}</span><span className="quiz-choice-check">{answers[question.question_id] === choice.id && <Check size={15}/>}</span></button>)}</div></div>
    </div>
    {reviewing && <div className="quiz-final-review"><div><span className="eyebrow">FINAL REVIEW</span><h4>Ready when you are.</h4><p>{unanswered ? `${unanswered} question${unanswered === 1 ? " is" : "s are"} still unanswered. You can go back and finish, or submit with them blank.` : "Every question has an answer. Check your choices before submitting."}</p></div><div className="quiz-review-grid">{questions.map((entry, index) => <button key={entry.question_id} className={answers[entry.question_id] ? "answered" : ""} onClick={() => { setCurrent(index); setReviewing(false); }}>Q{index + 1}<span>{answers[entry.question_id] || "—"}</span></button>)}</div></div>}
    <div className="quiz-controls"><button className="small-outline" disabled={current === 0} onClick={() => { setReviewing(false); setCurrent(value => Math.max(0, value - 1)); }}><ArrowLeft size={14}/> Previous</button>{reviewing ? <><button className="small-outline" onClick={() => setReviewing(false)}>Back to quiz</button><button className="primary-btn" disabled={submitting} onClick={() => void submitQuiz()}>{submitting ? "Submitting…" : "Confirm submission"}<Check size={15}/></button></> : current < questions.length - 1 ? <button className="primary-btn" onClick={() => setCurrent(value => Math.min(questions.length - 1, value + 1))}>Next question <ArrowRight size={14}/></button> : <button className="primary-btn" onClick={() => setReviewing(true)}>Review answers <Check size={15}/></button>}</div>
  </section>;
}
