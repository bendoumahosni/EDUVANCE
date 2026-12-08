import { useEffect, useRef, useState } from "react";
import { ApiError, type Api, type StartSession } from "../api";
import { answerAsLatex } from "../math";
import { Tex, TexBlock } from "../Tex";
import type { AssertionReview, Citation, Exercise, Progress, SessionTurn } from "../types";

interface Entry {
  from: "student" | "tutor";
  text: string;
  exercise?: Exercise | null;
  citations?: Citation[] | null;
  review?: AssertionReview[] | null;
}

const VERDICTS: Record<AssertionReview["verdict"], string> = {
  correct: "Juste",
  incorrect: "Faux",
  incomplete: "Incomplet",
  unverifiable: "Non vérifiable",
};

function Review({ items }: { items: AssertionReview[] }) {
  return (
    <ol className="review">
      {items.map((item, i) => (
        <li key={i} className={`verdict-${item.verdict}`}>
          <div className="review-head">
            <span className="badge">{VERDICTS[item.verdict]}</span>
            {item.path === "symbolic" && <span className="hint">vérifié par le calcul</span>}
          </div>
          <blockquote>
            <Tex>{item.quote}</Tex>
          </blockquote>
          <p>
            <Tex>{item.reason}</Tex>
          </p>
          {item.claimed && item.computed && item.verdict === "incorrect" && (
            <p className="hint">
              Écrit : <Tex>{`$${item.claimed}$`}</Tex> — attendu : <Tex>{`$${item.computed}$`}</Tex>
            </p>
          )}
          {item.fiche && <p className="hint">Erreur fréquente : {item.fiche.title}</p>}
        </li>
      ))}
    </ol>
  );
}

function TutorEntry({ entry }: { entry: Entry }) {
  return (
    <div className="bubble tutor">
      <Tex>{entry.text}</Tex>
      {entry.review && entry.review.length > 0 && <Review items={entry.review} />}
      {entry.exercise && (
        <section className="exercise">
          <h3>{entry.exercise.title}</h3>
          <TexBlock>{entry.exercise.statement}</TexBlock>
        </section>
      )}
      {entry.citations && entry.citations.length > 0 && (
        <p className="sources">
          Cours : {entry.citations.map((c) => c.label).join(" · ")}
        </p>
      )}
    </div>
  );
}

function AnswerBox({
  exercise,
  disabled,
  onSend,
}: {
  exercise: Exercise | null;
  disabled: boolean;
  onSend: (answer: string) => void;
}) {
  const [text, setText] = useState("");
  if (exercise?.check_kind === "choice") {
    return (
      <div className="choices">
        {exercise.choices.map((choice) => (
          <button key={choice} disabled={disabled} onClick={() => onSend(choice)}>
            {choice}
          </button>
        ))}
      </div>
    );
  }
  const send = () => {
    const value = text.trim();
    if (value) {
      onSend(value);
      setText("");
    }
  };
  return (
    <form
      className="answer"
      onSubmit={(e) => {
        e.preventDefault();
        send();
      }}
    >
      <label htmlFor="answer">Ta réponse</label>
      <textarea
        id="answer"
        rows={3}
        maxLength={2000}
        value={text}
        disabled={disabled}
        placeholder={exercise ? "Par exemple : 3\\cos(3x)" : "Écris ta réponse ; les formules entre $…$"}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) send();
        }}
      />
      {text.trim() && (
        <div className="preview" aria-label="Aperçu">
          <Tex>{exercise ? answerAsLatex(text) : text}</Tex>
        </div>
      )}
      <button type="submit" disabled={disabled || !text.trim()}>
        Envoyer
      </button>
    </form>
  );
}

/** Un dialogue pédagogique : tours en flux, étapes visibles, jamais de coût. */
export function Dialogue({
  api,
  start,
  opening,
  onRestart,
  restartLabel = "Nouvelle séance",
}: {
  api: Api;
  start: StartSession;
  opening: Entry[];
  onRestart: () => void;
  restartLabel?: string;
}) {
  const [entries, setEntries] = useState<Entry[]>(opening);
  const [steps, setSteps] = useState<Progress[] | null>([]);
  const [turn, setTurn] = useState<SessionTurn | null>(null);
  const [error, setError] = useState<string | null>(null);
  const started = useRef(false);
  const end = useRef<HTMLDivElement>(null);

  const run = async (call: (onProgress: (p: Progress) => void) => Promise<SessionTurn>) => {
    setSteps([]);
    setError(null);
    try {
      const next = await call((p) => setSteps((s) => [...(s ?? []), p]));
      setTurn(next);
      setEntries((e) => {
        // L'exercice revient à chaque tour (indice, relance) : on ne le montre,
        // avec ses sources, qu'au tour où il apparaît.
        const shown = [...e].reverse().find((x) => x.exercise)?.exercise?.id;
        const fresh = next.exercise && next.exercise.id !== shown;
        return [
          ...e,
          {
            from: "tutor",
            text: next.message,
            exercise: fresh ? next.exercise : null,
            citations: fresh ? next.citations : null,
            review: next.review,
          },
        ];
      });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Une erreur est survenue.");
    } finally {
      setSteps(null);
    }
  };

  useEffect(() => {
    if (started.current) return; // StrictMode : un seul démarrage
    started.current = true;
    void run((onProgress) => api.startSession(start, onProgress));
  }, [api, start]);

  useEffect(() => {
    end.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [entries, steps]);

  const busy = steps !== null;
  // Un tour d'indice ne renvoie pas l'exercice : c'est toujours le dernier montré.
  const exercise =
    turn?.exercise ?? [...entries].reverse().find((e) => e.exercise)?.exercise ?? null;

  const send = (answer: string) => {
    if (!turn) return;
    const asMath = exercise && exercise.check_kind !== "choice";
    setEntries((e) => [...e, { from: "student", text: asMath ? answerAsLatex(answer) : answer }]);
    void run((onProgress) => api.answer(turn.session_id, answer, onProgress));
  };

  return (
    <div className="dialogue">
      {entries.map((entry, i) =>
        entry.from === "tutor" ? (
          <TutorEntry key={i} entry={entry} />
        ) : (
          <div key={i} className="bubble student">
            <Tex>{entry.text}</Tex>
          </div>
        ),
      )}
      {busy && (
        <div className="thinking" role="status" aria-live="polite">
          <span className="dots" aria-hidden="true" />
          <span>{steps.length > 0 ? steps[steps.length - 1].label : "Je regarde…"}</span>
        </div>
      )}
      {error && (
        <div className="error" role="alert">
          {error}
          {!turn && (
            <button className="link" onClick={onRestart}>
              Revenir
            </button>
          )}
        </div>
      )}
      {!busy && turn?.status === "awaiting_answer" && (
        <AnswerBox exercise={exercise} disabled={busy} onSend={send} />
      )}
      {!busy && turn?.status === "closed" && (
        <div className="closed">
          <p>Séance terminée.</p>
          <button onClick={onRestart}>{restartLabel}</button>
        </div>
      )}
      <div ref={end} />
    </div>
  );
}

export type { Entry };
