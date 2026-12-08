// Formes renvoyées par l'API (src/eduvance/api/schemas.py). Aucune ne porte
// de coût : l'élève ne le voit jamais (invariant 12).

export type Mode = "explain_my_error" | "understand_answer" | "learn_notion";

export interface Notion {
  id: string;
  title: string;
}

export interface Exercise {
  id: string;
  title: string;
  statement: string; // LaTeX
  check_kind: "derivative" | "expression" | "choice";
  choices: string[];
}

export interface Citation {
  ref: string;
  label: string;
}

export interface AssertionReview {
  quote: string;
  kind: string;
  verdict: "correct" | "incorrect" | "incomplete" | "unverifiable";
  path: "symbolic" | "catalogue" | "none";
  reason: string;
  subject: string | null;
  claimed: string | null;
  computed: string | null;
  fiche: { code: string; title: string } | null;
}

export interface SessionTurn {
  session_id: string;
  status: "awaiting_answer" | "closed";
  message: string;
  review: AssertionReview[] | null;
  exercise: Exercise | null;
  citations: Citation[] | null;
}

export interface Progress {
  step: string;
  label: string;
}

export interface EvidenceSummary {
  autonomous_success: number;
  autonomous_failure: number;
  assisted_count: number;
  dispute_count: number;
  event_count: number;
}

/** Deux champs distincts, jamais fusionnés (invariant 8). */
export interface NotionMastery {
  notion_id: string;
  estimate: number;
  confidence: number;
  evidence: EvidenceSummary;
  last_event_at: string;
}

export interface Twin {
  student_id: string;
  notions: NotionMastery[];
}

export interface Evidence {
  id: string;
  occurred_at: string;
  kind: string;
  outcome: "success" | "failure" | null;
  misconception: string | null;
  fiche_title: string | null;
  statement: string | null;
  production: string | null;
  exercise_title: string | null;
  disputed: boolean;
  disputable: boolean;
}

export interface DisputeResult {
  dispute_id: string;
  disputed_event_id: string;
  created: boolean;
  follow_up: string;
  /** La réponse à la question supplémentaire peut être évaluée. */
  answerable: boolean;
}
