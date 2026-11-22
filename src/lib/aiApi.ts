import type { Session } from '@supabase/supabase-js';

const apiBase = import.meta.env.VITE_AI_API_URL || 'http://localhost:8000';

async function request<T>(session: Session, path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`${apiBase}${path}`, {
    ...init,
    headers: { Authorization: `Bearer ${session.access_token}`, ...(init.body ? { 'Content-Type': 'application/json' } : {}), ...init.headers },
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.detail || `AI service request failed (${response.status})`);
  return body as T;
}

export const aiApi = {
  processDocument: (session: Session, documentId: string) => request<{ status: string; chunks: number }>(session, '/documents/process', { method: 'POST', body: JSON.stringify({ document_id: documentId }) }),
  analyzeImage: (session: Session, documentId: string, question: string) => request<{description:string;mode:string;filename:string}>(session, '/images/analyze', {method:'POST',body:JSON.stringify({document_id:documentId,question})}),
  chat: (session: Session, payload: { conversation_id?: string; question: string; document_ids: string[] }) => request<{ conversation_id: string; answer: string; citations: { filename: string; excerpt: string; score: number }[]; mode: string }>(session, '/chat', { method: 'POST', body: JSON.stringify(payload) }),
  conversations: (session: Session) => request<{ id: string; title: string }[]>(session, '/conversations'),
  messages: (session: Session, id: string) => request<{ role: string; content: string; citations: { filename: string; excerpt: string; score: number }[] }[]>(session, `/conversations/${encodeURIComponent(id)}/messages`),
  generate: (session: Session, payload: { source_text: string; kind: string; topic?: string }) => request<{ mode: string; content: unknown }>(session, '/study/generate', { method: 'POST', body: JSON.stringify(payload) }),
  listCourses: (session: Session) => request<{id:string;title:string;description:string;published:boolean}[]>(session, '/courses'),
  createCourse: (session: Session, payload: {title:string;description:string;published:boolean}) => request<{id:string;title:string}>(session, '/courses', {method:'POST',body:JSON.stringify(payload)}),
  adminUsers: (session: Session) => request<{id:string;first_name:string|null;role:string}[]>(session, '/admin/users'),
  updateRole: (session: Session, userId: string, role: string) => request<{id:string;role:string}>(session, `/admin/users/${encodeURIComponent(userId)}/role`, {method:'PATCH',body:JSON.stringify({role})}),
  analytics: (session: Session) => request<{quiz_attempts:number;average_accuracy:number|null;study_minutes:number;weak_topics:{topic:string;average_score:number;attempts:number}[];course_progress:{title:string;progress:number}[];activity:{event_type:string;topic:string|null;duration_minutes:number;created_at:string}[]}>(session, '/analytics/summary'),
  recordStudyEvent: (session: Session,payload:{event_type:string;topic?:string;duration_minutes:number}) => request<unknown>(session, '/analytics/study-event',{method:'POST',body:JSON.stringify(payload)}),
};
