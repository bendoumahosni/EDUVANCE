import { useState } from "react";
import type { Api, StartSession } from "../api";
import { Tex } from "../Tex";
import type { Mode, Notion } from "../types";
import { Dialogue, type Entry } from "./Dialogue";

export const MODES: Record<Mode, { title: string; summary: string }> = {
  explain_my_error: {
    title: "Comprends ton erreur",
    summary: "Tu as résolu un exercice. On cherche ensemble d'où vient l'erreur.",
  },
  understand_answer: {
    title: "Comprends cette réponse",
    summary: "Tu as une réponse (corrigé, camarade, site). On la vérifie passage par passage.",
  },
  learn_notion: {
    title: "Apprends-moi",
    summary: "On relit le cours sur une notion, puis tu t'entraînes sur un exercice.",
  },
};

function MathField({
  id,
  label,
  value,
  onChange,
  rows,
  maxLength,
  placeholder,
}: {
  id: string;
  label: string;
  value: string;
  onChange: (value: string) => void;
  rows: number;
  maxLength: number;
  placeholder: string;
}) {
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <textarea
        id={id}
        rows={rows}
        maxLength={maxLength}
        value={value}
        placeholder={placeholder}
        onChange={(e) => onChange(e.target.value)}
      />
      {value.trim() && (
        <div className="preview" aria-label={`Aperçu : ${label}`}>
          <Tex>{value}</Tex>
        </div>
      )}
    </div>
  );
}

/** Saisie d'une séance puis dialogue. */
export function Session({
  api,
  studentId,
  mode,
  notions,
  onLeave,
}: {
  api: Api;
  studentId: string;
  mode: Mode;
  notions: Notion[];
  onLeave: () => void;
}) {
  const [notionId, setNotionId] = useState(notions[0]?.id ?? "");
  const [statement, setStatement] = useState("");
  const [production, setProduction] = useState("");
  const [running, setRunning] = useState<{ start: StartSession; opening: Entry[] } | null>(null);

  if (running) {
    return (
      <Dialogue
        api={api}
        start={running.start}
        opening={running.opening}
        onRestart={() => setRunning(null)}
      />
    );
  }

  const needsText = mode !== "learn_notion";
  const ready = notionId && (!needsText || (statement.trim() && production.trim()));
  const submit = () => {
    const start: StartSession = {
      session_id: crypto.randomUUID(),
      student_id: studentId,
      notion_id: notionId,
      mode,
      ...(needsText ? { statement: statement.trim(), production: production.trim() } : {}),
    };
    const opening: Entry[] = needsText
      ? [
          { from: "student", text: `Énoncé : ${statement.trim()}` },
          {
            from: "student",
            text: `${mode === "explain_my_error" ? "Ce que j'ai fait" : "La réponse"} : ${production.trim()}`,
          },
        ]
      : [];
    setRunning({ start, opening });
  };

  return (
    <form
      className="start"
      onSubmit={(e) => {
        e.preventDefault();
        if (ready) submit();
      }}
    >
      <h2>{MODES[mode].title}</h2>
      <p className="hint">{MODES[mode].summary}</p>
      <div className="field">
        <label htmlFor="notion">Notion</label>
        <select id="notion" value={notionId} onChange={(e) => setNotionId(e.target.value)}>
          {notions.map((n) => (
            <option key={n.id} value={n.id}>
              {n.title}
            </option>
          ))}
        </select>
      </div>
      {needsText && (
        <>
          <MathField
            id="statement"
            label="Énoncé"
            rows={3}
            maxLength={4000}
            value={statement}
            onChange={setStatement}
            placeholder="Calculer $f'(x)$ pour $f(x)=\sin(3x)$."
          />
          <MathField
            id="production"
            label={mode === "explain_my_error" ? "Ce que tu as écrit" : "La réponse à comprendre"}
            rows={5}
            maxLength={mode === "explain_my_error" ? 4000 : 8000}
            value={production}
            onChange={setProduction}
            placeholder="$f'(x)=\cos(3x)$"
          />
          <p className="hint">Les formules s'écrivent entre $…$, par exemple $\sqrt{"{x}"}$.</p>
        </>
      )}
      <div className="actions">
        <button type="button" className="secondary" onClick={onLeave}>
          Retour
        </button>
        <button type="submit" disabled={!ready}>
          Commencer
        </button>
      </div>
    </form>
  );
}
