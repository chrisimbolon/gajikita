// =============================================================================
// === frontend/lib/api/invite.ts ===
// G37-1 (21 Des 2026): the public invitation page /undangan. Mirrors backend/apps/authentication/links.py.
// No login: the one-time token in the e-mail is the key, so this never sends a saved office token.
// =============================================================================
import axios from "axios";

const BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8002";                // same as lib/api.ts

export interface InviteInfo { full_name: string; email: string; organization: string; role_label: string; expires_at: string }

export const inviteApi = {
  async info(t: string): Promise<InviteInfo> {
    const { data } = await axios.get(`${BASE}/api/auth/invite/`, { params: { t } });
    return data;
  },
  async accept(t: string, password: string): Promise<{ email: string }> {
    const { data } = await axios.post(`${BASE}/api/auth/invite/`, { t, password });
    return data;
  },
};
