"use client";
// Pieces shared by the doctor portal and the admin dashboard: login screen, sidebar, modal, toast.
import Link from "next/link";
import { useEffect, useState } from "react";
import { api, saveSession, Session } from "./api";
import * as Ic from "./icons";

export function Brand({ sub = "Clinic assistant" }: { sub?: string }) {
  return (
    <Link href="/" className="brand">
      <span className="logo"><Ic.Cross /></span>
      <span><b>MedBook</b><small>{sub}</small></span>
    </Link>
  );
}

export function LoginScreen({ role, onLogin }: { role: Session["role"]; onLogin: (s: Session) => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const isAdmin = role === "admin";

  const submit = async (u = username, p = password) => {
    setBusy(true); setErr("");
    try {
      const s = await api<Session>("/api/auth/login", { method: "POST", body: JSON.stringify({ username: u, password: p, role }) });
      saveSession(s, role);
      onLogin(s);
    } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };

  return (
    <div className="auth">
      <div className={`auth-art ${isAdmin ? "admin" : ""}`}>
        <Brand sub={isAdmin ? "Admin console" : "Doctor portal"} />
        <div>
          <h2>{isAdmin ? "Run the whole clinic network from one screen." : "Aap ke mareez, aap ka schedule, ek jagah."}</h2>
          <p>{isAdmin
            ? "Hospitals, doctors, duty hours, leave and every booking the chat assistant makes."
            : "See today's patients, mark visits done, and block days off so the assistant stops booking them."}</p>
          <ul>
            {(isAdmin
              ? [[Ic.Grid, "Live overview of bookings"], [Ic.Building, "Add and edit hospitals"], [Ic.Users, "Doctors, fees and weekly hours"], [Ic.Calendar, "Day planner for every hospital"]]
              : [[Ic.Calendar, "Today and this week at a glance"], [Ic.CheckCircle, "Mark visit done or no-show"], [Ic.Beach, "Take a day off (chutti)"], [Ic.Phone, "Patient phone and reason"]]
            ).map(([Icon, t], i) => { const C = Icon as typeof Ic.Grid; return <li key={i}><C />{t as string}</li>; })}
          </ul>
        </div>
        <small style={{ opacity: .7 }}>Final-year project demo · data is synthetic</small>
        <div className="ring" />
      </div>
      <div className="auth-form">
        <form onSubmit={(e) => { e.preventDefault(); submit(); }}>
          <div>
            <span className={`pill ${isAdmin ? "info" : "brand"}`}><Ic.Lock width={13} height={13} />{isAdmin ? "Admin" : "Doctor"} login</span>
            <h1 style={{ marginTop: 12 }}>{isAdmin ? "Welcome back" : "Salam, Doctor sahab"}</h1>
            <p className="muted" style={{ margin: "6px 0 0" }}>Sign in to continue.</p>
          </div>
          <label className="field"><span>Username</span>
            <input className="input" value={username} onChange={(e) => setUsername(e.target.value)} placeholder={isAdmin ? "admin" : "e.g. ahmed.raza"} autoComplete="username" autoFocus />
          </label>
          <label className="field"><span>Password</span>
            <input className="input" type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" />
          </label>
          {err && <div className="alert bad"><Ic.Alert />{err}</div>}
          <button className="btn primary" disabled={busy || !username || !password}>{busy ? "Signing in…" : "Sign in"}</button>
          <div className="demo-box">
            <b>Demo login</b><br />
            {isAdmin
              ? <>Username <code>admin</code>, password <code>admin123</code>. <button type="button" onClick={() => { setUsername("admin"); setPassword("admin123"); submit("admin", "admin123"); }}>Use it</button></>
              : <>Any doctor: first and last name with a dot, e.g. <code>ahmed.raza</code> or <code>kamran.shah</code>, password <code>doctor123</code>. <button type="button" onClick={() => { setUsername("ahmed.raza"); setPassword("doctor123"); submit("ahmed.raza", "doctor123"); }}>Try Dr. Ahmed Raza</button></>}
          </div>
          <p className="small muted" style={{ textAlign: "center", margin: 0 }}>
            <Link href="/">Patient chat</Link> · {isAdmin ? <Link href="/doctor">Doctor login</Link> : <Link href="/admin">Admin login</Link>}
          </p>
        </form>
      </div>
    </div>
  );
}

export type NavItem = { key: string; label: string; icon: (p: React.SVGProps<SVGSVGElement>) => React.ReactElement; count?: number };

export function Sidebar({ items, active, onPick, who, sub, onLogout, open, sectionLabel }: {
  items: NavItem[]; active: string; onPick: (k: string) => void; who: string; sub: string; onLogout: () => void;
  open: boolean; sectionLabel: string;
}) {
  return (
    <aside className={`side ${open ? "open" : ""}`}>
      <Brand sub={sectionLabel} />
      <nav>
        {items.map((it) => (
          <button key={it.key} className={active === it.key ? "on" : ""} onClick={() => onPick(it.key)}>
            <it.icon />{it.label}{it.count !== undefined && <span className="count">{it.count}</span>}
          </button>
        ))}
        <div className="sec">Go to</div>
        <Link href="/"><Ic.Chat />Patient chat</Link>
      </nav>
      <div className="me">
        <span className="av">{who.replace(/^Dr\.?\s*/i, "").split(/\s+/).slice(0, 2).map((w) => w[0]).join("").toUpperCase()}</span>
        <span style={{ minWidth: 0 }}><b>{who}</b><small>{sub}</small></span>
        <button onClick={onLogout} title="Sign out" aria-label="Sign out"><Ic.Logout /></button>
      </div>
    </aside>
  );
}

export function Modal({ title, onClose, children, footer, wide }: { title: string; onClose: () => void; children: React.ReactNode; footer?: React.ReactNode; wide?: boolean }) {
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);
  return (
    <div className="overlay" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="modal" style={wide ? { maxWidth: 720 } : undefined} role="dialog" aria-label={title}>
        <div className="modal-h"><h3>{title}</h3><button className="btn ghost icon sm" onClick={onClose} aria-label="Close"><Ic.X /></button></div>
        <div className="modal-b">{children}</div>
        {footer && <div className="modal-f">{footer}</div>}
      </div>
    </div>
  );
}

export function useToast() {
  const [msg, setMsg] = useState<string | null>(null);
  useEffect(() => {
    if (!msg) return;
    const t = setTimeout(() => setMsg(null), 2800);
    return () => clearTimeout(t);
  }, [msg]);
  return { toast: setMsg, node: msg ? <div className="toast" role="status">{msg}</div> : null };
}

export function StatusPill({ s }: { s: string }) {
  const label: Record<string, string> = { booked: "Booked", cancelled: "Cancelled", completed: "Visit done", no_show: "No-show" };
  return <span className={`pill ${s}`}><span className="dot" />{label[s] || s}</span>;
}
