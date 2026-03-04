export type AppUser = {
  id: string;
  name: string;
  crm: string;
  email: string;
  photoDataUrl?: string | null;
};

const AUTH_SESSION_KEY = "ebers.auth.session.v1";
const AUTH_PROFILE_KEY = "ebers.auth.profiles.v1";
const AUTH_EVENT = "ebers-auth-updated";
const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

type LoginResponse = {
  ok: boolean;
  user?: AppUser;
};

const emitAuthUpdate = () => {
  if (typeof window === "undefined") return;
  window.dispatchEvent(new Event(AUTH_EVENT));
};

const loadProfileStore = (): Record<string, { photoDataUrl?: string | null }> => {
  if (typeof window === "undefined") return {};
  const raw = window.localStorage.getItem(AUTH_PROFILE_KEY);
  if (!raw) return {};
  try {
    const parsed = JSON.parse(raw) as Record<string, { photoDataUrl?: string | null }>;
    if (parsed && typeof parsed === "object") return parsed;
    return {};
  } catch {
    return {};
  }
};

const saveProfileStore = (store: Record<string, { photoDataUrl?: string | null }>) => {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(AUTH_PROFILE_KEY, JSON.stringify(store));
  emitAuthUpdate();
};

export const getAllUsers = (): AppUser[] => {
  const current = getCurrentUser();
  if (!current) return [];
  const store = loadProfileStore();
  return [
    {
      ...current,
      photoDataUrl: store[current.id]?.photoDataUrl ?? current.photoDataUrl ?? null,
    },
  ];
};

export const authenticate = async (email: string, password: string): Promise<AppUser | null> => {
  const response = await fetch(`${API_BASE_URL}/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      email: email.trim().toLowerCase(),
      password,
    }),
  });

  if (!response.ok) return null;

  const payload = (await response.json()) as LoginResponse;
  const user = payload.user;
  if (!payload.ok || !user) return null;

  if (typeof window !== "undefined") {
    window.localStorage.setItem(AUTH_SESSION_KEY, JSON.stringify(user));
    emitAuthUpdate();
  }

  return user;
};

export const getCurrentUser = (): AppUser | null => {
  if (typeof window === "undefined") return null;
  const raw = window.localStorage.getItem(AUTH_SESSION_KEY);
  if (!raw) return null;
  try {
    const parsed = JSON.parse(raw) as AppUser;
    if (!parsed || typeof parsed !== "object") return null;
    return {
      id: String(parsed.id || ""),
      name: String(parsed.name || ""),
      crm: String(parsed.crm || ""),
      email: String(parsed.email || ""),
      photoDataUrl: parsed.photoDataUrl || null,
    };
  } catch {
    return null;
  }
};

export const logout = (): void => {
  if (typeof window === "undefined") return;
  window.localStorage.removeItem(AUTH_SESSION_KEY);
  emitAuthUpdate();
};

export const setUserPhoto = (userId: string, photoDataUrl: string | null): void => {
  const store = loadProfileStore();
  store[userId] = {
    ...(store[userId] || {}),
    photoDataUrl,
  };
  saveProfileStore(store);
};

export const subscribeAuth = (listener: () => void): (() => void) => {
  if (typeof window === "undefined") return () => undefined;
  window.addEventListener(AUTH_EVENT, listener);
  return () => window.removeEventListener(AUTH_EVENT, listener);
};
