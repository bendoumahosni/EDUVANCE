import { useCallback, useEffect, useState } from "react";
import { ApiError, type Api } from "../api";
import { Tex } from "../Tex";
import type { DisputeResult, Evidence, Notion, NotionMastery } from "../types";

const KINDS: Record<string, string> = {
  solve: "Exercice fait seul",
  explain: "Explication",
  defend: "Justification",
  teach: "Explication à un autre",
  transfer: "Situation nouvelle",
  retention: "Rappel après quelques jours",
  assisted: "Avec aide",
  dispute: "Contestation",
};

// En dessous, l'estimation repose sur trop peu de preuves pour être lue seule.
const UNCERTAIN = 0.4;

function level(value: number): string {
  if (value < 0.35) return "faible";
  if (value < 0.7) return "moyenne";
  return "élevée";
}

/** Deux indicateurs, jamais fusionnés (invariant 8). */
function Indicators({ mastery }: { mastery: NotionMastery }) {
  const uncertain = mastery.confidence < UNCERTAIN;
  return (
    <div className="indicators">
      <div className={`meter estimate ${uncertain ? "uncertain" : ""}`}>
        <div className="meter-label">
          <span>Maîtrise estimée</span>
          <strong>{level(mastery.estimate)}</strong>
        </div>
        <div
          className="track"
          role="meter"
          aria-label="Maîtrise estimée"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={Math.round(mastery.estimate * 100)}
        >
          <div className="fill" style={{ width: `${mastery.estimate * 100}%` }} />
        </div>
      </div>
      <div className="meter confidence">
        <div className="meter-label">
          <span>Confiance dans cette estimation</span>
          <strong>{level(mastery.confidence)}</strong>
        </div>
        <div
          className="track"
          role="meter"
          aria-label="Confiance dans l'estimation"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={Math.round(mastery.confidence * 100)}
        >
          <div className="fill" style={{ width: `${mastery.confidence * 100}%` }} />
        </div>
      </div>
      {uncertain && (
        <p className="uncertain-note">
          Encore peu de preuves : cette estimation peut beaucoup bouger.
        </p>
      )}
    </div>
  );
}

function DisputeForm({
  api,
  studentId,
  item,
  onDone,
}: {
  api: Api;
  studentId: string;
  item: Evidence;
  onDone: (result: DisputeResult) => void;
}) {
  const [open, setOpen] = useState(false);
  const [comment, setComment] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!open) {
    return (
      <button className="link dispute" onClick={() => setOpen(true)}>
        Ce n'est pas ce que j'ai fait
      </button>
    );
  }
  const send = async () => {
    setSending(true);
    setError(null);
    try {
      const result = await api.dispute(studentId, item.id, comment.trim());
      onDone(result);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Envoi impossible.");
      setSending(false);
    }
  };
  return (
    <div className="dispute-form">
      <label htmlFor={`comment-${item.id}`}>Qu'as-tu fait, en quelques mots ? (facultatif)</label>
      <textarea
        id={`comment-${item.id}`}
        rows={2}
        maxLength={500}
        value={comment}
        onChange={(e) => setComment(e.target.value)}
      />
      {error && <p className="error">{error}</p>}
      <div className="actions">
        <button className="secondary" disabled={sending} onClick={() => setOpen(false)}>
          Annuler
        </button>
        <button disabled={sending} onClick={() => void send()}>
          Envoyer
        </button>
      </div>
    </div>
  );
}

/** Réponse à la question supplémentaire : évaluée par le Tuteur au regard de
 * la fiche contestée, une seule fois. */
function FollowUpAnswer({
  api,
  studentId,
  disputeId,
  onAnswered,
}: {
  api: Api;
  studentId: string;
  disputeId: string;
  onAnswered: () => void;
}) {
  const [answer, setAnswer] = useState("");
  const [step, setStep] = useState<string | null>(null);
  const [reply, setReply] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  if (reply !== null) {
    return (
      <div className="follow-up-reply">
        <Tex>{reply}</Tex>
      </div>
    );
  }
  const sending = step !== null;
  const send = async () => {
    setStep("Envoi…");
    setError(null);
    try {
      const turn = await api.answerDispute(studentId, disputeId, answer.trim(), (p) =>
        setStep(p.label),
      );
      setReply(turn.message);
      onAnswered();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Envoi impossible.");
      setStep(null);
    }
  };
  return (
    <div className="dispute-form">
      <label htmlFor={`follow-up-${disputeId}`}>Ta réponse</label>
      <textarea
        id={`follow-up-${disputeId}`}
        rows={3}
        maxLength={2000}
        value={answer}
        disabled={sending}
        onChange={(e) => setAnswer(e.target.value)}
      />
      {step && <p className="hint">{step}</p>}
      {error && <p className="error">{error}</p>}
      <div className="actions">
        <button disabled={sending || !answer.trim()} onClick={() => void send()}>
          Répondre
        </button>
      </div>
    </div>
  );
}

function EvidenceList({
  api,
  studentId,
  notionId,
  onChanged,
}: {
  api: Api;
  studentId: string;
  notionId: string;
  onChanged: () => void;
}) {
  const [items, setItems] = useState<Evidence[] | null>(null);
  const [followUps, setFollowUps] = useState<Record<string, DisputeResult>>({});

  const load = useCallback(() => {
    // Les plus récentes d'abord : c'est ce que l'élève vient de faire.
    api.evidence(studentId, notionId).then(
      (list) => setItems([...list].reverse()),
      () => setItems([]),
    );
  }, [api, studentId, notionId]);
  useEffect(load, [load]);

  if (items === null) return <p className="hint">Chargement…</p>;
  if (items.length === 0) return <p className="hint">Aucune preuve pour l'instant.</p>;
  return (
    <ul className="evidence">
      {items.map((item) => (
        <li key={item.id} className={item.disputed ? "disputed" : undefined}>
          <div className="evidence-head">
            <span>{KINDS[item.kind] ?? item.kind}</span>
            {item.outcome && (
              <span className={`badge ${item.outcome}`}>
                {item.outcome === "success" ? "réussi" : "erreur repérée"}
              </span>
            )}
            <time dateTime={item.occurred_at}>
              {new Date(item.occurred_at).toLocaleDateString("fr-FR")}
            </time>
          </div>
          {item.exercise_title && <p>{item.exercise_title}</p>}
          {item.statement && (
            <p className="hint">
              <Tex>{item.statement}</Tex>
            </p>
          )}
          {item.production && (
            <p>
              <Tex>{item.production}</Tex>
            </p>
          )}
          {item.fiche_title && <p className="diagnosis">Erreur repérée : {item.fiche_title}</p>}
          {item.disputed && !followUps[item.id] && (
            <p className="hint">Tu as contesté cette preuve.</p>
          )}
          {followUps[item.id] && (
            <div className="follow-up">
              <p>Merci. Pour mieux comprendre ce que tu as fait :</p>
              <Tex>{followUps[item.id].follow_up}</Tex>
              {followUps[item.id].answerable && followUps[item.id].created && (
                <FollowUpAnswer
                  api={api}
                  studentId={studentId}
                  disputeId={followUps[item.id].dispute_id}
                  onAnswered={onChanged}
                />
              )}
            </div>
          )}
          {item.disputable && !item.disputed && !followUps[item.id] && (
            <DisputeForm
              api={api}
              studentId={studentId}
              item={item}
              onDone={(result) => {
                setFollowUps((f) => ({ ...f, [item.id]: result }));
                setItems((list) =>
                  (list ?? []).map((e) => (e.id === item.id ? { ...e, disputed: true } : e)),
                );
                onChanged();
              }}
            />
          )}
        </li>
      ))}
    </ul>
  );
}

export function TwinView({
  api,
  studentId,
  notions,
}: {
  api: Api;
  studentId: string;
  notions: Notion[];
}) {
  const [mastery, setMastery] = useState<NotionMastery[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [openNotion, setOpenNotion] = useState<string | null>(null);

  const load = useCallback(() => {
    api.twin(studentId).then(
      (twin) => setMastery(twin.notions),
      (err: unknown) => setError(err instanceof ApiError ? err.message : "Chargement impossible."),
    );
  }, [api, studentId]);
  useEffect(load, [load]);

  if (error) return <p className="error">{error}</p>;
  if (mastery === null) return <p className="hint">Chargement…</p>;
  if (mastery.length === 0) {
    return <p className="hint">Rien encore : commence une séance, ton suivi apparaîtra ici.</p>;
  }
  const title = (id: string) => notions.find((n) => n.id === id)?.title ?? id;
  return (
    <div className="twin">
      <p className="hint">
        Deux repères par notion : ce que tu sembles maîtriser, et à quel point on en est sûr.
      </p>
      {mastery.map((m) => (
        <section key={m.notion_id} className="notion-card">
          <h3>{title(m.notion_id)}</h3>
          <Indicators mastery={m} />
          <button
            className="link"
            aria-expanded={openNotion === m.notion_id}
            onClick={() => setOpenNotion(openNotion === m.notion_id ? null : m.notion_id)}
          >
            {openNotion === m.notion_id ? "Masquer les preuves" : `Voir les preuves (${m.evidence.event_count})`}
          </button>
          {openNotion === m.notion_id && (
            <EvidenceList api={api} studentId={studentId} notionId={m.notion_id} onChanged={load} />
          )}
        </section>
      ))}
    </div>
  );
}
