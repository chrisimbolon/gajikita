// =============================================================================
// === frontend/lib/api/users.ts ===
// G22-1 (28 Nov 2026): the company's office users ("Pengguna"). Mirrors backend/apps/organizations/members.py.
// =============================================================================
import api from "@/lib/api";

export type MemberRole = "owner" | "admin" | "hr" | "staff";                             // G38-1: + Staf HR
export type MemberAction = "deactivate" | "activate" | "reset_password" | "set_role"
  | "resend_invite" | "edit" | "make_owner"                                               // G37-1
  | "change_email" | "cancel_email"                                                      // G37-2
  | "set_employee"                                                                       // G38-1
  | "set_access_role";                                                                   // G39-1

export interface Member {
  id: string;
  role: MemberRole;
  role_label: string;
  is_active: boolean;
  is_me: boolean;
  user: { id: string; email: string; full_name: string; phone: string; last_login: string | null;
          must_change_password: boolean };
  /** G37-1: null = has a password; otherwise the invitation (open = the link still works). */
  invite?: { open: boolean; expires_at: string | null } | null;
  /** G37-2: a new login e-mail waiting for its confirmation link (the old one works until then). */
  email_change?: { new_email: string; expires_at: string } | null;
  /** G38-1: a Staf HR's own employee record (whatever is about them is decided by HR). */
  employee?: EmployeeOption | null;
  /** G39-1: a Staf HR's role from Pengaturan → Akses pengguna ("bawaan" = Staf HR (tanpa uang)). */
  access_role?: AccessRoleOption | null;
}
export interface AccessRoleOption { key: string; name: string }                           // G39-1
export interface EmployeeOption { id: string; full_name: string; employee_no: string }      // G38-1
export interface InviteSent { email: string; expires_at: string }                         // G37-1

export interface MemberList { my_role: MemberRole; can_assign: MemberRole[]; members: Member[];
                              employee_options?: EmployeeOption[];                          // G38-1
                              access_roles?: AccessRoleOption[] }                           // G39-1

export const ROLE_LABELS: Record<MemberRole, string> = { owner: "Pemilik", admin: "Admin", hr: "HR", staff: "Staf HR" };

export const usersApi = {
  async list(): Promise<MemberList> {
    const { data } = await api.get("/api/organizations/members/");
    return data;
  },
  async add(body: { email: string; full_name: string; phone?: string; role: MemberRole; invite?: boolean;
                    employee?: string }):                                                  // G38-1: Staf HR
      Promise<{ member: Member; temp_password?: string; invite?: InviteSent }> {
    const { data } = await api.post("/api/organizations/members/", body);
    return data;
  },
  async act(id: string, action: MemberAction, role?: MemberRole, extra?: Record<string, string>):
      Promise<{ member: Member; temp_password?: string; invite?: InviteSent; my_role?: MemberRole;
                email_change?: { new_email: string; expires_at: string } }> {
    const { data } = await api.patch(`/api/organizations/members/${id}/`, { action, role, ...(extra ?? {}) });
    return data;
  },
};
