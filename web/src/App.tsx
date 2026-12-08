import type { User } from "oidc-client-ts";
import { useEffect, useMemo, useState } from "react";
import { Api, ApiError } from "./api";
import { accessToken, authConfigured, currentUser, userManager } from "./auth";
import type { Mode, Notion } from "./types";
import { MODES, Session } from "./views/Session";
import { TwinView } from "./views/TwinView";

type View = { name: "home" } | { name: "session"; mode: Mode } | { name: "twin" };

function Home({ onPick }: { onPick: (view: View) => void }) {
  return (
    <div className="home">
      <div className="modes">
        {(Object.keys(MODES) as Mode[]).map((mode) => (
          <button key={mode} className="mode-card" onClick={() => onPick({ name: "session", mode })}>
            <strong>{MODES[mode].title}</strong>
            <span>{MODES[mode].summary}</span>
          </button>
        ))}
      </div>
    </div>
  );
}

export function App() {
  const [user, setUser] = useState<User | null | undefined>(undefined);
  const [notions, setNotions] = useState<Notion[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [view, setView] = useState<View>({ name: "home" });
  const api = useMemo(() => new Api(accessToken), []);

  useEffect(() => {
    currentUser().then(setUser, () => setUser(null));
  }, []);

  useEffect(() => {
    if (!user) return;
    api.notions().then(setNotions, (err: unknown) =>
      setError(err instanceof ApiError ? err.message : "Le service ne répond pas."),
    );
  }, [api, user]);

  if (!authConfigured) {
    return (
      <main className="shell">
        <p className="error">
          Connexion non configurée : renseigner VITE_OIDC_AUTHORITY et VITE_OIDC_CLIENT_ID.
        </p>
      </main>
    );
  }
  if (user === undefined) return <main className="shell" />;
  if (user === null) {
    return (
      <main className="shell welcome">
        <h1>EDUVANCE</h1>
        <p>Dérivabilité et étude de fonctions — on cherche d'où viennent tes erreurs.</p>
        <button onClick={() => void userManager?.signinRedirect()}>Se connecter</button>
      </main>
    );
  }

  const studentId = user.profile.sub;
  return (
    <div className="shell">
      <header>
        <button className="brand" onClick={() => setView({ name: "home" })}>
          EDUVANCE
        </button>
        <nav>
          <button
            className={view.name === "home" || view.name === "session" ? "active" : ""}
            onClick={() => setView({ name: "home" })}
          >
            Séances
          </button>
          <button className={view.name === "twin" ? "active" : ""} onClick={() => setView({ name: "twin" })}>
            Mon suivi
          </button>
          <button className="secondary" onClick={() => void userManager?.signoutRedirect()}>
            Se déconnecter
          </button>
        </nav>
      </header>
      <main>
        {error && <p className="error">{error}</p>}
        {!error && notions === null && <p className="hint">Chargement…</p>}
        {notions !== null && view.name === "home" && <Home onPick={setView} />}
        {notions !== null && view.name === "session" && (
          <Session
            key={view.mode}
            api={api}
            studentId={studentId}
            mode={view.mode}
            notions={notions}
            onLeave={() => setView({ name: "home" })}
          />
        )}
        {notions !== null && view.name === "twin" && (
          <TwinView api={api} studentId={studentId} notions={notions} />
        )}
      </main>
    </div>
  );
}
