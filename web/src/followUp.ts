import type { StartSession } from "./api";

/** Réponse à la question supplémentaire d'une contestation : une production
 * analysée en « Comprends ton erreur », l'énoncé étant la question elle-même.
 * Rien au-delà de la question et de la réponse ne part vers le modèle. */
export function followUpSession(
  sessionId: string,
  studentId: string,
  notionId: string,
  question: string,
  answer: string,
): StartSession | null {
  const production = answer.trim();
  if (!production || !question.trim()) return null;
  return {
    session_id: sessionId,
    student_id: studentId,
    notion_id: notionId,
    mode: "explain_my_error",
    statement: question.trim(),
    production,
  };
}
