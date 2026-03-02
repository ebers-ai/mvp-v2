export type AppUser = {
  id: string;
  name: string;
  crm: string;
  email: string;
  password: string;
  photoDataUrl?: string | null;
};

const AUTH_SESSION_KEY = "ebers.auth.session.v1";
const AUTH_PROFILE_KEY = "ebers.auth.profiles.v1";
const AUTH_EVENT = "ebers-auth-updated";

const BASE_USERS: AppUser[] = [
  {
    id: "ana",
    name: "Dra. Ana Beatriz Silva",
    crm: "CRM-SP 123456",
    email: "ana.silva@hospital.com",
    password: "ana123",
    photoDataUrl: null,
  },
  {
    id: "bruno",
    name: "Dr. Bruno Carvalho",
    crm: "CRM-RJ 334455",
    email: "bruno.carvalho@hospital.com",
    password: "bruno123",
    photoDataUrl: null,
  },
  {
    id: "luiza",
    name: "Dra. Luiza Prado",
    crm: "CRM-MG 778899",
    email: "luiza.prado@hospital.com",
    password: "luiza123",
    photoDataUrl: null,
  },
];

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
  const store = loadProfileStore();
  return BASE_USERS.map((user) => ({
    ...user,
    photoDataUrl: store[user.id]?.photoDataUrl ?? user.photoDataUrl ?? null,
  }));
};

export const authenticate = (email: string, password: string): AppUser | null => {
  const normalized = email.trim().toLowerCase();
  const user = getAllUsers().find((item) => item.email.toLowerCase() === normalized && item.password === password);
  if (!user) return null;

  if (typeof window !== "undefined") {
    window.localStorage.setItem(AUTH_SESSION_KEY, user.id);
    emitAuthUpdate();
  }

  return user;
};

export const getCurrentUser = (): AppUser | null => {
  if (typeof window === "undefined") return null;
  const userId = window.localStorage.getItem(AUTH_SESSION_KEY);
  if (!userId) return null;
  return getAllUsers().find((user) => user.id === userId) || null;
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
