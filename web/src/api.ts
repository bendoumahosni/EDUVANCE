import { readSse } from "./sse";
import type {
  DisputeResult,
  Evidence,
  Mode,
  Notion,
  Progress,
  SessionTurn,
  Twin,
} from "./types";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

// L'interface est servie sous <préfixe>/app/ ; l'API répond sous <préfixe>/.
// En développement (Vite, servi à la racine), cela donne la racine.
const API_BASE = new URL("..", window.location.href);

function url(path: string): string {
  return new URL(path.replace(/^\//, ""), API_BASE).href;
}

const GENERIC = "Le service ne répond pas. Réessaie dans un instant.";

type TokenSource = () => Promise<string>;

async function detail(resp: Response): Promise<string> {
  try {
    const body: unknown = await resp.json();
    if (body && typeof body === "object" && "detail" in body) {
      const value = (body as { detail: unknown }).detail;
      if (typeof value === "string") return value;
    }
  } catch {
    // corps non JSON : message générique
  }
  return GENERIC;
}

export interface StartSession {
  session_id: string;
  student_id: string;
  notion_id: string;
  mode: Mode;
  statement?: string;
  production?: string;
}

export class Api {
  constructor(private readonly token: TokenSource) {}

  private async request(path: string, init: RequestInit = {}): Promise<Response> {
    const headers = new Headers(init.headers);
    headers.set("Authorization", `Bearer ${await this.token()}`);
    if (init.body) headers.set("Content-Type", "application/json");
    let resp: Response;
    try {
      resp = await fetch(url(path), { ...init, headers });
    } catch {
      throw new ApiError(0, GENERIC);
    }
    if (!resp.ok) throw new ApiError(resp.status, await detail(resp));
    return resp;
  }

  private async json<T>(path: string, init?: RequestInit): Promise<T> {
    return (await (await this.request(path, init)).json()) as T;
  }

  notions(): Promise<Notion[]> {
    return this.json("/notions");
  }

  twin(studentId: string): Promise<Twin> {
    return this.json(`/twin/${studentId}`);
  }

  evidence(studentId: string, notionId?: string): Promise<Evidence[]> {
    const query = notionId ? `?notion_id=${encodeURIComponent(notionId)}` : "";
    return this.json(`/twin/${studentId}/evidence${query}`);
  }

  dispute(studentId: string, eventId: string, comment: string): Promise<DisputeResult> {
    return this.json(`/twin/${studentId}/disputes`, {
      method: "POST",
      body: JSON.stringify({ event_id: eventId, comment }),
    });
  }

  startSession(body: StartSession, onProgress: (p: Progress) => void): Promise<SessionTurn> {
    return this.stream("/sessions/stream", body, onProgress);
  }

  /** Réponse à la question supplémentaire d'une contestation : la séance est
   * dérivée de la contestation côté serveur (une seule réponse). */
  answerDispute(
    studentId: string,
    disputeId: string,
    answer: string,
    onProgress: (p: Progress) => void,
  ): Promise<SessionTurn> {
    return this.stream(
      "/sessions/stream",
      { student_id: studentId, mode: "answer_dispute", dispute_id: disputeId, production: answer },
      onProgress,
    );
  }

  answer(
    sessionId: string,
    answer: string,
    onProgress: (p: Progress) => void,
  ): Promise<SessionTurn> {
    return this.stream(`/sessions/${sessionId}/answer/stream`, { answer }, onProgress);
  }

  /** Un tour en SSE : des `progress`, puis `turn` ou `error`. */
  private async stream(
    path: string,
    body: unknown,
    onProgress: (p: Progress) => void,
  ): Promise<SessionTurn> {
    const resp = await this.request(path, {
      method: "POST",
      body: JSON.stringify(body),
      headers: { Accept: "text/event-stream" },
    });
    if (!resp.body) throw new ApiError(0, GENERIC);
    for await (const { event, data } of readSse(resp.body)) {
      if (event === "progress") onProgress(JSON.parse(data) as Progress);
      else if (event === "turn") return JSON.parse(data) as SessionTurn;
      else if (event === "error") {
        const err = JSON.parse(data) as { status: number; detail: string };
        throw new ApiError(err.status, err.detail);
      }
    }
    throw new ApiError(0, GENERIC);
  }
}
