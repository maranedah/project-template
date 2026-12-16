// Mirrors the auth HTTP contract 1:1 (backend/app/infrastructure/auth/routes.py).
// Change this file only when that contract changes, in the same task.

export interface Me {
  id: number;
  email: string;
  name: string;
  auth_method: "password" | "entra" | "google" | "claveunica";
  roles: string[];
  permissions: string[];
}

export interface Providers {
  password: boolean;
  entra: boolean;
  google: boolean;
  claveunica: boolean;
}

export interface LogoutResult {
  /** ClaveÚnica requires the browser to pass through its logout; null otherwise. */
  logout_url: string | null;
}
