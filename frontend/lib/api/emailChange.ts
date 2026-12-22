// =============================================================================
// === frontend/lib/api/emailChange.ts ===
// G37-2 (21 Des 2026): changing a login e-mail safely. Mirrors backend/apps/authentication/email_change.py.
// The e-mail changes only when the NEW address confirms a one-time link; until then the old one keeps working.
//   Akun saya: myEmailApi (logged in).  The page /email-baru: confirmApi (public, the token is the key, so it
//   never sends a saved office token).
// =============================================================================
import api from "@/lib/api";
import axios from "axios";

const BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8002";                // same as lib/api.ts

export interface PendingEmail { new_email: string; expires_at: string }
export interface MyEmail { email: string; pending: PendingEmail | null }
export interface ConfirmInfo { full_name: string; old_email: string; new_email: string; organization: string; expires_at: string }

export const myEmailApi = {
  async get(): Promise<MyEmail> {
    const { data } = await api.get("/api/auth/email/");
    return { email: data.email, pending: data.pending ?? null };
  },
  /** Sends the link to the new address; needs the person's own password. */
  async request(newEmail: string, password: string): Promise<MyEmail> {
    const { data } = await api.post("/api/auth/email/", { new_email: newEmail, password });
    return { email: data.email, pending: data.pending ?? null };
  },
  async cancel(): Promise<MyEmail> {
    const { data } = await api.delete("/api/auth/email/");
    return { email: data.email, pending: null };
  },
};

export const confirmApi = {
  async info(t: string): Promise<ConfirmInfo> {
    const { data } = await axios.get(`${BASE}/api/auth/email/confirm/`, { params: { t } });
    return data;
  },
  async confirm(t: string): Promise<{ email: string }> {
    const { data } = await axios.post(`${BASE}/api/auth/email/confirm/`, { t });
    return data;
  },
};
