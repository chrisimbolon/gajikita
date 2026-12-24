// =============================================================================
// === frontend/context/AuthContext.tsx ===
// The office user on this page. G33-4 (16 Des 2026): the worker pages (/absen/…) have their own login and load their
// own data, so nothing is fetched for them here. No signal is not "logged out": unreachable says so, retry() asks again.
// =============================================================================
"use client";

import { authApi, RegisterPayload, User } from "@/lib/api/auth";
import { Organization, organizationsApi } from "@/lib/api/organizations";
import { areaOf, tokenStorage, watchLogin } from "@/lib/auth";
import { Levels, setStaffAccess } from "@/lib/staff";                                       // G39-2
import { usePathname, useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useState } from "react";

interface AuthContextValue {
  user:      User | null;
  organization: Organization | null;                     // fetched together with user, never later
  orgRole:   string | null;                              // G22-1: owner / admin / hr in the active company
  access:    Levels | null;                              // G39-2: a staff login's levels per area (null: HR)
  accessRole: string | null;                             // G39-2: the name of that role
  loading:   boolean;
  unreachable: boolean;                                  // G33-4: logged in, but the server doesn't answer now
  retry:     () => void;
  login:     (email: string, password: string) => Promise<void>;
  register:  (payload: RegisterPayload) => Promise<void>;
  logout:    () => void;
  refreshOrganization: () => Promise<void>;
  updateUser: (user: User) => void;                      // G22-1: after "Ubah password"
  updateOrganization: (organization: Organization) => void;   // G33-1: after "Profil perusahaan", so the menu follows
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser]               = useState<User | null>(null);
  const [organization, setOrganization] = useState<Organization | null>(null);
  const [orgRole, setOrgRole]         = useState<string | null>(null);
  const [access, setAccess]           = useState<Levels | null>(null);             // G39-2
  const [accessRole, setAccessRole]   = useState<string | null>(null);
  const [ready, setReady]             = useState(false);             // the office login has been looked up
  const [unreachable, setUnreachable] = useState(false);
  const router = useRouter();
  const area = areaOf(usePathname() ?? "/");

  useEffect(() => watchLogin(area), [area]);

  // Fetched together: the dashboard never shows before both are known.
  const load = useCallback(async () => {
    const [me, orgResult] = await Promise.all([authApi.me(), organizationsApi.mine()]);
    if (me.role === "employee") tokenStorage.moveToPhone();          // a worker's login from before G33-4
    setUser(me);
    setOrganization(orgResult?.organization ?? null);
    setStaffAccess(orgResult?.access);                                     // G39-2: before the role, so menus agree
    setAccess(orgResult?.access ?? null);
    setAccessRole(orgResult?.access_role ?? null);
    setOrgRole(orgResult?.role ?? null);
    setUnreachable(false);
    return me;
  }, []);

  const lookUp = useCallback(() => {
    setReady(false);
    setUnreachable(false);
    if (!tokenStorage.getAccess("office")) { setReady(true); return; }
    load()
      .catch(() => setUnreachable(!!tokenStorage.getAccess("office")))      // gone = the login is over (lib/api.ts)
      .finally(() => setReady(true));
  }, [load]);

  useEffect(() => { if (area === "office") lookUp(); }, [area, lookUp]);

  const login = async (email: string, password: string) => {
    await authApi.login(email, password);
    const me = await load();
    router.push(me.must_change_password ? "/dashboard/akun" : "/dashboard");
  };

  const register = async (payload: RegisterPayload) => {
    await authApi.register(payload);
    await load();
    router.push("/dashboard");
  };

  const logout = () => {
    authApi.logout();
    setUser(null);
    setOrganization(null);
    setOrgRole(null);
    setStaffAccess(null);
    setAccess(null);
    setAccessRole(null);
    router.push("/login");
  };

  const refreshOrganization = async () => {
    const orgResult = await organizationsApi.mine();
    setOrganization(orgResult?.organization ?? null);
    setStaffAccess(orgResult?.access);
    setAccess(orgResult?.access ?? null);
    setAccessRole(orgResult?.access_role ?? null);
    setOrgRole(orgResult?.role ?? null);
  };

  const updateUser = (next: User) => setUser(next);
  const updateOrganization = (next: Organization) => setOrganization(next);

  return (
    <AuthContext.Provider value={{ user, organization, orgRole, access, accessRole, loading: !ready, unreachable, retry: lookUp, login, register,
                                   logout, refreshOrganization, updateUser, updateOrganization }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}
