"use client";
// seegaji.com/ — the public landing page. Logged in: its buttons say "Buka SeeGaji" and go to the app
// (HR → /dashboard, karyawan → /absen). Logged out: "Masuk" → /login.
// G33-4: office and worker logins are separate; with both in one browser the office one decides.
import Landing from "@/components/landing/Landing";
import { useAuth } from "@/context/AuthContext";
import { tokenStorage } from "@/lib/auth";
import { useEffect, useState } from "react";

export default function Home() {
  const { user, loading } = useAuth();
  const [worker, setWorker] = useState(false);
  useEffect(() => setWorker(!!tokenStorage.getAccess("phone")), []);
  const appHref = loading ? null : !user ? (worker ? "/absen" : null) : user.role === "employee" ? "/absen" : "/dashboard";
  return <Landing appHref={appHref} />;
}
