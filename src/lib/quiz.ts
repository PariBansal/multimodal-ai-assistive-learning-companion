export type QuizChoice = { id: string; text: string };
export type QuizQuestion = { question_id: string; prompt: string; choices: QuizChoice[] };
export type ParsedQuiz = { questions: QuizQuestion[] };

export function parseQuizDetail(detail: unknown): { quiz: ParsedQuiz | null; error: string | null } {
  try {
    const value = typeof detail === "string" ? JSON.parse(detail) : detail;
    if (!value || typeof value !== "object" || !Array.isArray((value as { questions?: unknown }).questions)) {
      return { quiz: null, error: "This saved item does not contain a quiz question list." };
    }
    const sourceQuestions = (value as { questions: unknown[] }).questions;
    if (sourceQuestions.length === 0) return { quiz: null, error: "This quiz contains no questions." };
    const ids = new Set<string>();
    const questions: QuizQuestion[] = [];
    for (const row of sourceQuestions) {
      if (!row || typeof row !== "object") return { quiz: null, error: "A question is not in the expected format." };
      const question = row as Record<string, unknown>;
      if (typeof question.question_id !== "string" || !question.question_id.trim() || ids.has(question.question_id)) {
        return { quiz: null, error: "Question IDs must be present and unique." };
      }
      if (typeof question.prompt !== "string" || !question.prompt.trim() || !Array.isArray(question.choices) || question.choices.length !== 4) {
        return { quiz: null, error: "Each question needs a prompt and exactly four answer choices." };
      }
      const choiceIds = new Set<string>();
      const choices: QuizChoice[] = [];
      for (const choice of question.choices) {
        if (!choice || typeof choice !== "object") return { quiz: null, error: "An answer choice is not in the expected format." };
        const entry = choice as Record<string, unknown>;
        if (typeof entry.id !== "string" || !entry.id.trim() || choiceIds.has(entry.id) || typeof entry.text !== "string" || !entry.text.trim()) {
          return { quiz: null, error: "Every answer choice needs a unique ID and readable text." };
        }
        choiceIds.add(entry.id);
        choices.push({ id: entry.id, text: entry.text.trim() });
      }
      ids.add(question.question_id);
      questions.push({ question_id: question.question_id, prompt: question.prompt.trim(), choices });
    }
    return { quiz: { questions }, error: null };
  } catch {
    return { quiz: null, error: "The saved quiz data is not valid JSON." };
  }
}
