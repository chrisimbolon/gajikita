"use client";
// Worker login: phone number + 6-digit PIN (G2a). G36-7 (21 Des 2026): its address is /karyawan (was /absen/masuk,
// which now forwards here): short to say in an announcement, and "masuk" is also the clock-in button. Already logged
// in on this phone = straight to /absen. "Login" on the page, never "Masuk" (that is clocking in).
// G25-2 (1 Des 2026): the button no longer waits for the page to see 6 digits. On submit it reads the boxes
// themselves (a browser's autofill, or a stale copy of the page, can fill them without telling the page) and
// checks there. method="post": if the page's code ever fails to load, a fallback submit never puts the number
// and PIN in the address bar or the browser history.
import Wordmark from "@/components/Wordmark";
import { errorMessage, workerApi } from "@/lib/api/worker";
import { Loader2, LogIn } from "lucide-react";
import { tokenStorage } from "@/lib/auth";
import { useEffect, useState } from "react";

export default function WorkerLoginPage() {
  const [phone, setPhone] = useState("");
  const [pin, setPin] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {                                                    // G36-7: logged in already = his home
    if (tokenStorage.getAccess("phone")) window.location.replace("/absen");
  }, []);

  const submit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const phoneNow = String(form.get("phone") ?? phone).trim();
    const pinNow = String(form.get("pin") ?? pin).replace(/\D/g, "").slice(0, 6);
    if (!phoneNow) { setError("Isi No. HP Anda."); return; }
    if (phoneNow.includes("@")) {                                       // G36-7: a browser filled in an email
      setError("Isi No. HP Anda di kotak No. HP, bukan email."); setPhone(""); return;
    }
    if (pinNow.length !== 6) { setError("PIN harus 6 angka."); return; }
    setError(null);
    setLoading(true);
    try {
      const { must_change_pin } = await workerApi.login(phoneNow, pinNow);
      // Full page load on purpose, so the app starts fresh with the new login.
      window.location.href = must_change_pin ? "/absen/pin" : "/absen";
    } catch (err) {
      setError(errorMessage(err, "Tidak bisa login. Periksa sinyal lalu coba lagi."));
      setPin("");
      setLoading(false);
    }
  };

  return (
    <div style={{ paddingTop: 40 }}>
      <div style={{ display: "flex", justifyContent: "center", marginBottom: 24 }}><Wordmark size={28} /></div>
      <div className="card">
        <h1 className="display" style={{ fontSize: 26, marginBottom: 6, textTransform: "none" }}>Login Karyawan</h1>
        <p style={{ fontSize: 14, color: "var(--steel)", marginBottom: 22 }}>Pakai No. HP dan PIN Anda.</p>
        {error && (
          <div style={{ background: "var(--danger-light)", color: "var(--danger)", padding: "10px 14px", borderRadius: 5,
                        fontSize: 14, marginBottom: 16 }}>{error}</div>
        )}
        <form method="post" onSubmit={submit} noValidate>
          <div style={{ marginBottom: 16 }}>
            <label className="label" htmlFor="phone">No. HP</label>
            <input id="phone" name="phone" className="input" type="tel" inputMode="tel" autoComplete="tel" required
                   value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="0812 3456 7890"
                   style={{ fontSize: 18, padding: "12px 14px" }} />
          </div>
          <div style={{ marginBottom: 22 }}>
            <label className="label" htmlFor="pin">PIN (6 angka)</label>
            <input id="pin" name="pin" className="input mono" type="password" inputMode="numeric" autoComplete="current-password"
                   pattern="[0-9]{6}" maxLength={6} required value={pin}
                   onChange={(e) => setPin(e.target.value.replace(/\D/g, "").slice(0, 6))} placeholder="••••••"
                   style={{ fontSize: 22, letterSpacing: "0.4em", padding: "12px 14px" }} />
          </div>
          <button className="btn-rust" type="submit" disabled={loading}
                  style={{ width: "100%", justifyContent: "center", padding: "14px 0", fontSize: 16 }}>
            {loading ? <Loader2 size={18} style={{ animation: "spin 1s linear infinite" }} /> : <LogIn size={18} />} Login
          </button>
        </form>
      </div>
      <p style={{ textAlign: "center", fontSize: 13, color: "var(--steel)", marginTop: 18 }}>
        Lupa PIN? Minta HR kirim PIN baru.
      </p>
    </div>
  );
}
