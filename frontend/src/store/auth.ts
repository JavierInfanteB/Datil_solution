import { create } from "zustand";

/** Role codes match the backend `RoleCode` enum exactly. */
export type UserRole =
  | "CLIENT"
  | "ADVISOR"
  | "OPERATIONS"
  | "RISK_COMPLIANCE"
  | "PORTFOLIO_MANAGER"
  | "AUDITOR"
  | "SYSTEM_ADMIN";

export interface AuthUser {
  id: string;
  email: string;
  fullName: string;
  role: UserRole;
}

interface AuthState {
  user: AuthUser | null;
  /** Kept in memory only (never localStorage) to limit XSS token theft. */
  accessToken: string | null;
  setSession: (user: AuthUser, accessToken: string) => void;
  clearSession: () => void;
}

export const useAuthStore = create<AuthState>((set) => ({
  user: null,
  accessToken: null,
  setSession: (user, accessToken) => set({ user, accessToken }),
  clearSession: () => set({ user: null, accessToken: null }),
}));
