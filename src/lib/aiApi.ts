import type { Session } from '@supabase/supabase-js';

const apiBase = (import.meta.env.VITE_AI_API_URL || 'http://localhost:8000').replace(/\/+$/, '');
export type JobStatus = { id: string; job_type: string; status: 'queued' | 'processing' | 'completed' | 'failed'; attempts: number; max_attempts: number; error_message: string | null; result: Record<string, unknown> };
export type QuizAnalytics = { quiz_attempts: number; average_accuracy: number | null; best_score: number | null; correct_answers: number; incorrect_answers: number; unanswered_questions: number; study_minutes: number; topics: { topic: string; average_score: number; attempts: number; correct: number; incorrect: number }[]; strong_topics: { topic: string; average_score: number; attempts: number; correct: number; incorrect: number }[]; weak_topics: { topic: string; average_score: number; attempts: number; correct: number; incorrect: number }[]; difficulty_accuracy: { difficulty: string; attempts: number; accuracy: number | null }[]; progress_over_time: { date: string; score: number; attempts: number }[]; recommendations: { topic: string; reason: string; suggestion: string }[]; recent_attempts: { id: string; topic: string; difficulty: string; score: number; total_questions: number; correct_count: number; incorrect_count: number; unanswered_count: number; created_at: string }[]; course_progress: { title: string; progress: number }[]; activity: { event_type: string; topic: string | null; duration_minutes: number; created_at: string }[] };
export type QuizSubmission = { learning_item_id: string; idempotency_key: string; selected_answers: Record<string, string>; duration_seconds?: number };
export type QuizAttemptResult = { score: number; total_questions: number; correct_count: number; incorrect_count: number; unanswered_count: number; answers: { question_id: string; prompt: string; choices: { id: string; text: string }[]; selected_answer: string | null; correct_answer: string; is_correct: boolean | null; explanation: string }[] };

async function request<T>(session: Session, path: string, init: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${apiBase}${path}`, {
      ...init,
      headers: { Authorization: `Bearer ${session.access_token}`, ...(init.body ? { 'Content-Type': 'application/json' } : {}), ...init.headers },
    });
  } catch (error) {
    const cause = error instanceof Error ? error.message : 'Network request failed.';
    throw new Error(`Cannot reach the LumenLearn AI backend at ${apiBase}. Confirm FastAPI is listening on port 8000 and CORS allows this preview origin. ${cause}`);
  }
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.detail || `Learning service request failed (${response.status})`);
  return body as T;
}

export const aiApi = {
  processDocument: (session: Session, documentId: string) => request<{ job_id: string; status: string }>(session, '/documents/process', { method: 'POST', body: JSON.stringify({ document_id: documentId }) }),
  job: (session: Session, id: string) => request<JobStatus>(session, `/jobs/${encodeURIComponent(id)}`),
  retryJob: (session: Session, id: string) => request<{ id: string; status: string }>(session, `/jobs/${encodeURIComponent(id)}/retry`, { method: 'POST' }),
  waitForJob: async (session: Session, id: string, onUpdate?: (job: JobStatus) => void) => {
    const stopAt = Date.now() + 10 * 60 * 1000;
    while (Date.now() < stopAt) {
      const job = await request<JobStatus>(session, `/jobs/${encodeURIComponent(id)}`);
      onUpdate?.(job);
      if (job.status === 'completed') return job;
      if (job.status === 'failed') throw new Error(job.error_message || 'Background processing failed.');
      await new Promise(resolve => window.setTimeout(resolve, 1600));
    }
    throw new Error('This job is still processing. Check the library for its status.');
  },
  analyzeImage: (session: Session, documentId: string, question: string) => request<{ description: string; mode: string; filename: string }>(session, '/images/analyze', { method: 'POST', body: JSON.stringify({ document_id: documentId, question }) }),
  chat: (session: Session, payload: { conversation_id?: string; question: string; document_ids: string[] }) => request<{ conversation_id: string; answer: string; citations: { filename: string; excerpt: string; score: number }[]; mode: string }>(session, '/chat', { method: 'POST', body: JSON.stringify(payload) }),
  conversations: (session: Session) => request<{ id: string; title: string }[]>(session, '/conversations'),
  messages: (session: Session, id: string) => request<{ role: string; content: string; citations: { filename: string; excerpt: string; score: number }[] }[]>(session, `/conversations/${encodeURIComponent(id)}/messages`),
  generate: (session: Session, payload: { source_text: string; kind: string; topic?: string; difficulty?: string; question_count?: number; document_ids?: string[] }) => request<{ job_id: string; status: string }>(session, '/study/generate', { method: 'POST', body: JSON.stringify(payload) }),
  speech: (session: Session, text: string) => request<{ job_id: string; status: string }>(session, '/tts', { method: 'POST', body: JSON.stringify({ text }) }),
  analytics: (session: Session) => request<QuizAnalytics>(session, '/analytics/summary'),
  submitQuiz: (session: Session, payload: QuizSubmission) => request<QuizAttemptResult>(session, '/analytics/quiz-attempt', { method: 'POST', body: JSON.stringify(payload) }),
  recordStudyEvent: (session: Session, payload: { event_type: string; topic?: string; duration_minutes: number }) => request<unknown>(session, '/analytics/study-event', { method: 'POST', body: JSON.stringify(payload) }),
  listCourses: (session: Session) => request<{ id: string; title: string; description: string; published: boolean }[]>(session, '/courses'),
  createCourse: (session: Session, payload: { title: string; description: string; published: boolean }) => request<{ id: string; title: string; description: string; published: boolean }>(session, '/courses', { method: 'POST', body: JSON.stringify(payload) }),
  updateCourse: (session: Session, id: string, payload: { title: string; description: string; published: boolean }) => request<{ id: string; title: string; description: string; published: boolean }>(session, `/courses/${encodeURIComponent(id)}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  enroll: (session: Session, id: string) => request<{ course_id: string; student_id: string }>(session, `/courses/${encodeURIComponent(id)}/enroll`, { method: 'POST' }),
  updateCourseProgress: (session: Session, courseId: string, progress: number) => request<{ course_id: string; progress: number }>(session, `/courses/${encodeURIComponent(courseId)}/progress`, { method: 'POST', body: JSON.stringify({ progress }) }),
  courseMaterialUrl: (session: Session, courseId: string, documentId: string) => request<{ filename: string; url: string }>(session, `/courses/${encodeURIComponent(courseId)}/materials/${encodeURIComponent(documentId)}/url`),
  removeEnrollment: (session: Session, courseId: string, studentId: string) => request<{ removed: boolean }>(session, `/courses/${encodeURIComponent(courseId)}/enrollments/${encodeURIComponent(studentId)}`, { method: 'DELETE' }),
  listCourseAssignments: (session: Session, courseId: string) => request<{ id: string; title: string; description: string; due_at: string | null; points: number }[]>(session, `/courses/${encodeURIComponent(courseId)}/assignments`),
  courseTopics: (session: Session, courseId: string) => request<{ id: string; title: string; position: number }[]>(session, `/courses/${encodeURIComponent(courseId)}/topics`),
  addCourseTopic: (session: Session, courseId: string, title: string, position: number) => request<{ id: string; title: string; position: number }>(session, `/courses/${encodeURIComponent(courseId)}/topics`, { method: 'POST', body: JSON.stringify({ title, position }) }),
  courseMaterials: (session: Session, courseId: string) => request<{ id: string; original_name: string; status: string; modality: string }[]>(session, `/courses/${encodeURIComponent(courseId)}/materials`),
  linkMaterial: (session: Session, courseId: string, documentId: string) => request<unknown>(session, `/courses/${encodeURIComponent(courseId)}/materials`, { method: 'POST', body: JSON.stringify({ document_id: documentId }) }),
  myEnrollments: (session: Session) => request<{ course_id: string; progress: number; course: { id: string; title: string; description: string } }[]>(session, '/enrollments/mine'),
  myAssignments: (session: Session) => request<{ id: string; course_id: string; title: string; description: string; due_at: string | null; points: number; submission?: { status: string; score: number | null; feedback: string | null } }[]>(session, '/assignments/mine'),
  submitAssignment: (session: Session, id: string, content: string) => request<unknown>(session, `/assignments/${encodeURIComponent(id)}/submissions`, { method: 'POST', body: JSON.stringify({ content }) }),
  createAssignment: (session: Session, courseId: string, payload: { title: string; description: string; due_at: string | null; points: number }) => request<{ id: string; title: string }>(session, `/courses/${encodeURIComponent(courseId)}/assignments`, { method: 'POST', body: JSON.stringify(payload) }),
  enrollments: (session: Session, courseId: string) => request<{ student_id: string; progress: number; enrolled_at: string }[]>(session, `/courses/${encodeURIComponent(courseId)}/enrollments`),
  submissions: (session: Session, courseId: string) => request<{ id: string; assignment_id: string; student_id: string; content: string; score: number | null; feedback: string | null; status: string }[]>(session, `/courses/${encodeURIComponent(courseId)}/submissions`),
  grade: (session: Session, id: string, score: number, feedback: string) => request<unknown>(session, `/submissions/${encodeURIComponent(id)}/grade`, { method: 'PATCH', body: JSON.stringify({ score, feedback }) }),
  courseAnalytics: (session: Session, id: string) => request<{ enrollment_count: number; average_progress: number | null; assignment_count: number; submission_count: number; graded_count: number; average_assignment_score: number | null }>(session, `/courses/${encodeURIComponent(id)}/analytics`),
  adminUsers: (session: Session) => request<{ id: string; first_name: string | null; role: string }[]>(session, '/admin/users'),
  updateRole: (session: Session, userId: string, role: string) => request<{ id: string; role: string }>(session, `/admin/users/${encodeURIComponent(userId)}/role`, { method: 'PATCH', body: JSON.stringify({ role }) }),
  adminJobs: (session: Session) => request<{ id: string; job_type: string; status: string; attempts: number; error_message: string | null }[]>(session, '/admin/jobs'),
  retryAdminJob: (session: Session, id: string) => request<{ id: string; status: string }>(session, `/admin/jobs/${encodeURIComponent(id)}/retry`, { method: 'POST' }),
  adminAnalytics: (session: Session) => request<{ counts: Record<string, number> }>(session, '/admin/analytics'),
};
