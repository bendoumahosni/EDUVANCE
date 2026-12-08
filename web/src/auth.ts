// Connexion OIDC (Keycloak), code d'autorisation + PKCE, client public : aucun
// secret dans le navigateur. Le jeton reste en mémoire de session.
import { UserManager, WebStorageStateStore, type User } from "oidc-client-ts";

const authority = import.meta.env.VITE_OIDC_AUTHORITY as string | undefined;
const clientId = import.meta.env.VITE_OIDC_CLIENT_ID as string | undefined;

export const authConfigured = Boolean(authority && clientId);

// Adresse de l'interface elle-même (sans requête), où revient la connexion.
const base = new URL(".", window.location.href).href;

export const userManager = authConfigured
  ? new UserManager({
      authority: authority!,
      client_id: clientId!,
      redirect_uri: base,
      post_logout_redirect_uri: base,
      response_type: "code",
      scope: "openid",
      automaticSilentRenew: true,
      userStore: new WebStorageStateStore({ store: window.sessionStorage }),
    })
  : null;

/** Termine la redirection de connexion si l'URL en revient. */
export async function currentUser(): Promise<User | null> {
  if (!userManager) return null;
  const params = new URLSearchParams(window.location.search);
  if (params.has("code") && params.has("state")) {
    const user = await userManager.signinRedirectCallback();
    window.history.replaceState({}, "", base);
    return user;
  }
  const user = await userManager.getUser();
  return user && !user.expired ? user : null;
}

export async function accessToken(): Promise<string> {
  const user = await userManager?.getUser();
  if (!user || user.expired) {
    await userManager?.signinRedirect();
    throw new Error("Reconnexion nécessaire.");
  }
  return user.access_token;
}
