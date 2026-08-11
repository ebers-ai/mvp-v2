"use client";

export type AppUser = {
  id: string;
  username: string;
  name: string;
  email: string;
  crm: string;
  is_staff?: boolean;
  is_superuser?: boolean;
  photoDataUrl?: string | null;
};

type AuthSession = {
  access: string;
  refresh: string;
  token_type: "Bearer";
  expires_at: number;
  user: AppUser;
};

type JwtResponse = {
  ok: boolean;
  access?: string;
  refresh?: string;
  token_type?: "Bearer";
  expires_in?: number;
  user?: AppUser;
  error?: string;
  details?: string[];
};

const API_BASE = process.env.NEXT_PUBLIC_DJANGO_API_BASE || "http://127.0.0.1:8000";
const AUTH_SESSION_KEY = "ebers.next.auth.jwt.v1";
const AUTH_EVENT = "ebers-next-auth-updated";
const EXPIRY_SKEW_MS = 30_000;

const emitAuthUpdate = () => {
  if (typeof window === "undefined") return;
  window.dispatchEvent(new Event(AUTH_EVENT));
};

const readSession = (): AuthSession | null => {
  if (typeof window === "undefined") return null;
  const raw = window.localStorage.getItem(AUTH_SESSION_KEY);
  if (!raw) return null;
  try {
    const parsed = JSON.parse(raw) as AuthSession;
    if (!parsed?.access || !parsed?.refresh || !parsed?.user) return null;
    return parsed;
  } catch {
    return null;
  }
};

const writeSession = (session: AuthSession) => {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(AUTH_SESSION_KEY, JSON.stringify(session));
  emitAuthUpdate();
};

const clearSession = () => {
  if (typeof window === "undefined") return;
  window.localStorage.removeItem(AUTH_SESSION_KEY);
  emitAuthUpdate();
};

const sessionFromPayload = (payload: JwtResponse): AuthSession | null => {
  if (!payload.ok || !payload.access || !payload.refresh || !payload.user) return null;
  return {
    access: payload.access,
    refresh: payload.refresh,
    token_type: payload.token_type || "Bearer",
    expires_at: Date.now() + (payload.expires_in || 900) * 1000,
    user: payload.user,
  };
};

const readJwtResponse = async (response: Response): Promise<JwtResponse | null> => {
  try {
    return (await response.json()) as JwtResponse;
  } catch {
    return null;
  }
};

const authErrorMessage = (payload: JwtResponse | null, fallback: string): string => {
  if (!payload?.error) return fallback;
  if (payload.error === "email_already_exists") return "Este email já está cadastrado.";
  if (payload.error === "username_already_exists") return "Este usuário já existe.";
  if (payload.error === "email_required") return "Informe um email.";
  if (payload.error === "password_required") return "Informe uma senha.";
  if (payload.error === "password_invalid" && payload.details?.length) return payload.details.join(" ");
  if (payload.error === "invalid_credentials") return "Credenciais inválidas.";
  return payload.error;
};

export const getCurrentUser = (): AppUser | null => readSession()?.user || null;

export const subscribeAuth = (listener: () => void): (() => void) => {
  if (typeof window === "undefined") return () => undefined;
  window.addEventListener(AUTH_EVENT, listener);
  return () => window.removeEventListener(AUTH_EVENT, listener);
};

export const authenticate = async (email: string, password: string): Promise<AppUser | null> => {
  const response = await fetch(`${API_BASE}/auth/jwt/`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      email: email.trim().toLowerCase(),
      password,
    }),
  });
  if (!response.ok) return null;
  const payload = (await response.json()) as JwtResponse;
  const session = sessionFromPayload(payload);
  if (!session) return null;
  writeSession(session);
  return session.user;
};

export const registerUser = async ({
  name,
  email,
  password,
}: {
  name: string;
  email: string;
  password: string;
}): Promise<AppUser | null> => {
  const response = await fetch(`${API_BASE}/auth/register/`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      name: name.trim(),
      email: email.trim().toLowerCase(),
      password,
    }),
  });
  const payload = await readJwtResponse(response);
  if (!response.ok || !payload?.ok || !payload.user) {
    throw new Error(authErrorMessage(payload, `Falha no registro (${response.status}).`));
  }
  return payload.user;
};

export const logout = (): void => clearSession();

export const refreshAuthSession = async (): Promise<AuthSession | null> => {
  const current = readSession();
  if (!current?.refresh) return null;

  const response = await fetch(`${API_BASE}/auth/jwt/refresh/`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh: current.refresh }),
  });
  if (!response.ok) {
    clearSession();
    return null;
  }

  const payload = (await response.json()) as JwtResponse;
  const nextSession = sessionFromPayload(payload);
  if (!nextSession) {
    clearSession();
    return null;
  }
  writeSession(nextSession);
  return nextSession;
};

export const getAccessToken = async (): Promise<string | null> => {
  const session = readSession();
  if (!session) return null;
  if (session.expires_at > Date.now() + EXPIRY_SKEW_MS) return session.access;
  const refreshed = await refreshAuthSession();
  return refreshed?.access || null;
};

export const authFetch = async (input: RequestInfo | URL, init: RequestInit = {}): Promise<Response> => {
  const token = await getAccessToken();
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(input, { ...init, headers });
  if (response.status !== 401) return response;

  const refreshed = await refreshAuthSession();
  if (!refreshed?.access) return response;
  const retryHeaders = new Headers(init.headers);
  retryHeaders.set("Authorization", `Bearer ${refreshed.access}`);
  return fetch(input, { ...init, headers: retryHeaders });
};
