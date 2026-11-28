/** The logged-in user and JWT, shared across every page AND every tab of the browser.
 *
 * One sign-in per browser, like most sites: it lives in localStorage, so every tab is the same
 * person. Signing in, switching account or signing out in one tab reloads the other open tabs,
 * so no tab keeps showing (or acting as) the previous person. To try two roles side by side,
 * use a second browser or a private window.
 * (Until Nov 2026 each tab kept its own session in sessionStorage; `migrateOldSession` carries
 * the most recent of those over once, so nobody is signed out by the change.) */
import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";

import apiFetch from "../api/client";
import type { LoginResponse, User } from "../api/types";

const AUTH_KEY = "helpdesk.auth";
/** Left by the old per-tab version: the most recent login, used to start new tabs. */
const OLD_LAST_LOGIN_KEY = "helpdesk.auth.last";

function migrateOldSession() {
  try {
    const last = window.localStorage.getItem(OLD_LAST_LOGIN_KEY);
    if (last) {
      window.localStorage.setItem(AUTH_KEY, last);
      window.localStorage.removeItem(OLD_LAST_LOGIN_KEY);
    }
    window.sessionStorage.removeItem(AUTH_KEY);
  } catch {
    // storage unavailable (private mode etc.): nothing to migrate
  }
}
migrateOldSession();

type AuthState = {
  token: string | null;
  user: User | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  error: string | null;
  login: (email: string, password: string) => Promise<void>;
  logout: () => void;
  /** Signing out on purpose (the Sign out button): tells the server first, for the audit log,
   * then drops the session. Automatic sign-outs (an expired session) use `logout`. */
  signOut: () => void;
  refreshMe: () => Promise<void>;
  /** Chooses a new password (required after signing in with a temporary one); the server
   * returns a normal session, which replaces the limited one. */
  changePassword: (currentPassword: string, newPassword: string) => Promise<void>;
};

export const useAuthStore = create<AuthState>()(
  persist(
    (set, get) => ({
      token: null,
      user: null,
      isAuthenticated: false,
      isLoading: false,
      error: null,

      login: async (email: string, password: string) => {
        set({ isLoading: true, error: null });
        try {
          const res = await apiFetch<LoginResponse>("/auth/login", {
            method: "POST",
            body: JSON.stringify({ email, password }),
          });
          set({ token: res.access_token, user: res.user, isAuthenticated: true, isLoading: false });
        } catch (err) {
          set({ isLoading: false, error: err instanceof Error ? err.message : "Login failed" });
          throw err;
        }
      },

      logout: () => {
        set({ token: null, user: null, isAuthenticated: false, error: null });
      },

      signOut: () => {
        const token = get().token;
        if (token) {
          // Fire and forget (keepalive survives the page changing); a failure never blocks signing out.
          fetch("/api/auth/logout", { method: "POST", headers: { Authorization: `Bearer ${token}` }, keepalive: true })
            .catch(() => {});
        }
        get().logout();
      },

      changePassword: async (currentPassword: string, newPassword: string) => {
        const res = await apiFetch<LoginResponse>("/auth/change-password", {
          method: "POST",
          body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
        });
        set({ token: res.access_token, user: res.user, isAuthenticated: true, error: null });
      },

      refreshMe: async () => {
        if (!get().token) return;
        try {
          const user = await apiFetch<User>("/auth/me");
          set({ user, isAuthenticated: true });
        } catch {
          get().logout();
        }
      },
    }),
    {
      name: AUTH_KEY,
      storage: createJSONStorage(() => window.localStorage),
      partialize: (state) => ({ token: state.token, user: state.user }),
      onRehydrateStorage: () => (state) => {
        if (state) state.isAuthenticated = Boolean(state.token);
      },
    },
  ),
);

/** Keeps every open tab on the same sign-in. The browser tells the other tabs when this tab
 * changes the saved session: a different token (signed in, switched account, signed out) reloads
 * the page, so its data, live streams and polling restart as the right person (or land on
 * /login); the same token with updated user details just refreshes the store. */
function tokenOf(raw: string | null): string | null {
  try {
    return raw ? (JSON.parse(raw)?.state?.token ?? null) : null;
  } catch {
    return null;
  }
}

window.addEventListener("storage", (event) => {
  if (event.storageArea !== window.localStorage) return;
  // event.key is null when all of localStorage was cleared (e.g. "Clear site data").
  if (event.key !== AUTH_KEY && event.key !== null) return;
  if (tokenOf(event.newValue) !== useAuthStore.getState().token) {
    window.location.reload();
  } else {
    void useAuthStore.persist.rehydrate();
  }
});
