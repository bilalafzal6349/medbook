"use client";
// Doctor portal: each doctor logs in and sees only their own bookings, schedule and days off.
import { useCallback, useEffect, useMemo, useState } from "react";
import { addDays, api, ApiError, loadSession, niceDate, saveSession, Session, WEEKDAYS, weekdayIdx } from "../../components/api";
import * as Ic from "../../components/icons";
import { LoginScreen, Modal, NavItem, Sidebar, StatusPill, useToast } from "../../components/ui";

type Appt = {
  ref: string; doctor: string; department_name: string; hospital: string; day: string; weekday: string; start_min: number;
  time: string; patient: string; phone: string; age?: string | null; reason?: string | null; status: string; source: string; lang?: string | null;
};
type Duty = { weekday: number; start_min: number; end_min: number; label: string };
type Doctor = { id: number; name: string; name_urdu: string; department: string; department_name: string; hospital: string; fee: number; rating?: number; experience_years?: number; duty: Duty[]; username: string };
type Overview = { doctor: Doctor; today: string; now: string; counts: { today: number; week: number; upcoming: number; completed: number }; next: Appt | null; leave: { day: string; note: string | null }[] };
type SlotRow = { start_min: number; time: string; state: string; appointment: Appt | null };
type DaySched = { day: string; weekday: string; on_leave: boolean; leave_note?: string | null; shifts: string[]; slots: SlotRow[]; cancelled: Appt[] };

const NAV: NavItem[] = [
  { key: "today", label: "Today", icon: Ic.Grid },
  { key: "appointments", label: "Appointments", icon: Ic.List },
  { key: "schedule", label: "Weekly schedule", icon: Ic.Calendar },
  { key: "leave", label: "Days off (chutti)", icon: Ic.Beach },
  { key: "profile", label: "Profile & hours", icon: Ic.User },
];

export default function DoctorPortal() {
  const [session, setSession] = useState<Session | null>(null);
  const [ready, setReady] = useState(false);
  useEffect(() => { setSession(loadSession("doctor")); setReady(true); }, []);
  if (!ready) return null;
  if (!session) return <LoginScreen role="doctor" onLogin={setSession} />;
  return <Portal session={session} onLogout={() => { saveSession(null, "doctor"); setSession(null); }} />;
}

function Portal({ session, onLogout }: { session: Session; onLogout: () => void }) {
  const [view, setView] = useState("today");
  const [ov, setOv] = useState<Overview | null>(null);
  const [err, setErr] = useState("");
  const [menu, setMenu] = useState(false);
  const { toast, node: toastNode } = useToast();

  const call = useCallback(async <T,>(path: string, init?: RequestInit) => {
    try { return await api<T>(path, init, session.token); }
    catch (e) { if (e instanceof ApiError && e.status === 401) onLogout(); throw e; }
  }, [session.token, onLogout]);

  const refresh = useCallback(() => call<Overview>("/api/doctor/overview").then((o) => { setOv(o); setErr(""); }).catch((e) => setErr(e.message)), [call]);
  useEffect(() => { refresh(); }, [refresh]);

  const titles: Record<string, [string, string]> = {
    today: ["Today", ov ? niceDate(ov.today, { weekday: "long", day: "numeric", month: "long", year: "numeric" }) : ""],
    appointments: ["Appointments", "Every booking with you, from the chat assistant and the front desk"],
    schedule: ["Weekly schedule", "Your 20-minute slots, day by day"],
    leave: ["Days off", "Block a day: the assistant stops offering it to patients"],
    profile: ["Profile & hours", "Your details as patients see them"],
  };

  return (
    <div className="shell">
      <Sidebar items={NAV} active={view} onPick={(k) => { setView(k); setMenu(false); }} open={menu}
        who={ov?.doctor.name || session.username} sub={ov ? `${ov.doctor.department_name} · ${ov.doctor.hospital}` : "Doctor"}
        onLogout={onLogout} sectionLabel="Doctor portal" />
      <div className="content" onClick={() => menu && setMenu(false)}>
        <div className="content-h">
          <button className="btn icon sm menu-btn" onClick={(e) => { e.stopPropagation(); setMenu(true); }} aria-label="Menu"><Ic.Menu /></button>
          <div className="grow"><h1>{titles[view][0]}</h1><div className="sub">{titles[view][1]}</div></div>
          <button className="btn sm" onClick={refresh}><Ic.Refresh /><span className="hide-sm">Refresh</span></button>
        </div>
        <div className="content-b">
          {err && <div className="alert bad"><Ic.Alert />{err}</div>}
          {ov && view === "today" && <Today ov={ov} call={call} toast={toast} onChange={refresh} go={setView} />}
          {ov && view === "appointments" && <Appointments call={call} toast={toast} onChange={refresh} />}
          {ov && view === "schedule" && <Week ov={ov} call={call} />}
          {ov && view === "leave" && <Leave ov={ov} call={call} toast={toast} onChange={refresh} />}
          {ov && view === "profile" && <Profile ov={ov} call={call} toast={toast} />}
        </div>
      </div>
      {toastNode}
    </div>
  );
}

type Call = <T>(path: string, init?: RequestInit) => Promise<T>;

function Stat({ icon: Icon, tone, v, l }: { icon: typeof Ic.Grid; tone: string; v: React.ReactNode; l: string }) {
  return <div className="card stat"><span className={`ic ${tone}`}><Icon /></span><div><div className="v">{v}</div><div className="l">{l}</div></div></div>;
}

function VisitActions({ a, call, toast, onChange }: { a: Appt; call: Call; toast: (s: string) => void; onChange: () => void }) {
  const set = async (status: string) => {
    try { await call(`/api/doctor/appointments/${a.ref}/status`, { method: "POST", body: JSON.stringify({ status }) }); toast(`${a.ref}: ${status === "completed" ? "visit done" : status === "no_show" ? "marked no-show" : "back to booked"}`); onChange(); }
    catch (e) { toast((e as Error).message); }
  };
  if (a.status === "booked") return (
    <div className="actions">
      <button className="btn sm" onClick={() => set("completed")} title="Mark visit done"><Ic.Check />Done</button>
      <button className="btn sm ghost" onClick={() => set("no_show")} title="Patient did not come">No-show</button>
    </div>
  );
  if (a.status === "completed" || a.status === "no_show") return <div className="actions"><button className="btn sm ghost" onClick={() => set("booked")}>Undo</button></div>;
  return null;
}

function Today({ ov, call, toast, onChange, go }: { ov: Overview; call: Call; toast: (s: string) => void; onChange: () => void; go: (v: string) => void }) {
  const [sched, setSched] = useState<DaySched | null>(null);
  const load = useCallback(() => call<DaySched[]>(`/api/doctor/schedule?day=${ov.today}`).then((d) => setSched(d[0])).catch(() => {}), [call, ov.today]);
  useEffect(() => { load(); }, [load, ov]);
  const visits = (sched?.slots || []).filter((s) => s.appointment).map((s) => s.appointment!) ;
  const free = (sched?.slots || []).filter((s) => s.state === "free").length;
  const first = ov.doctor.name.replace(/^Dr\.?\s*/, "").split(" ")[0];

  return (
    <>
      <div className="card" style={{ padding: "22px 24px", background: "linear-gradient(120deg, #0f9384, #0b6f66)", color: "#fff", border: 0 }}>
        <div className="row wrap" style={{ gap: 20 }}>
          <div className="grow">
            <div style={{ opacity: .8, fontSize: 13 }}>Assalam o Alaikum</div>
            <h2 style={{ fontSize: 24, marginTop: 2 }}>Dr. {first}, {ov.counts.today ? `aaj ${ov.counts.today} patient${ov.counts.today > 1 ? "s" : ""} hain` : "aaj koi booking nahi"}.</h2>
            <div style={{ opacity: .85, marginTop: 6, fontSize: 14 }}>{sched?.on_leave ? "Aaj aap ki chutti hai." : sched?.shifts.length ? `Duty: ${sched.shifts.join(", ")} · ${free} free slot${free === 1 ? "" : "s"} left` : "Aaj aap ki duty nahi hai."}</div>
          </div>
          {ov.next && (
            <div style={{ background: "rgba(255,255,255,.12)", borderRadius: 14, padding: "12px 16px", minWidth: 220 }}>
              <div style={{ fontSize: 12, opacity: .8, textTransform: "uppercase", letterSpacing: ".06em" }}>Next patient</div>
              <div style={{ fontWeight: 700, fontSize: 17, marginTop: 4 }}>{ov.next.patient}</div>
              <div style={{ fontSize: 13.5, opacity: .9 }}>{ov.next.day === ov.today ? "Today" : niceDate(ov.next.day)} · {ov.next.time} · {ov.next.ref}</div>
            </div>
          )}
        </div>
      </div>
      <div className="stats">
        <Stat icon={Ic.Calendar} tone="brand" v={ov.counts.today} l="Patients today" />
        <Stat icon={Ic.Clock} tone="blue" v={ov.counts.week} l="Next 7 days" />
        <Stat icon={Ic.List} tone="violet" v={ov.counts.upcoming} l="All upcoming" />
        <Stat icon={Ic.CheckCircle} tone="ok" v={ov.counts.completed} l="Visits done" />
      </div>
      <div className="grid-2">
        <div className="card">
          <div className="card-h"><h3 className="grow">Today&apos;s patients</h3><span className="pill">{visits.length}</span></div>
          {visits.length === 0 ? (
            <div className="empty-state"><Ic.Calendar /><div>No patients booked for today.</div></div>
          ) : (
            <div className="list">
              {visits.map((a) => (
                <div className="li" key={a.ref}>
                  <div className="time-box"><b>{a.time.split(" ")[0]}</b><small>{a.time.split(" ")[1]}</small></div>
                  <div className="grow who"><b dir="auto">{a.patient}</b><small>{a.ref} · {a.phone}{a.age ? ` · age ${a.age}` : ""}{a.reason ? ` · ${a.reason}` : ""}</small></div>
                  <StatusPill s={a.status} />
                  <VisitActions a={a} call={call} toast={toast} onChange={() => { load(); onChange(); }} />
                </div>
              ))}
            </div>
          )}
        </div>
        <div className="card">
          <div className="card-h"><h3 className="grow">Coming up</h3><button className="btn sm ghost" onClick={() => go("appointments")}>All <Ic.Chevron /></button></div>
          <UpcomingMini call={call} today={ov.today} />
        </div>
      </div>
    </>
  );
}

function UpcomingMini({ call, today }: { call: Call; today: string }) {
  const [rows, setRows] = useState<Appt[]>([]);
  useEffect(() => { call<Appt[]>("/api/doctor/appointments").then((r) => setRows(r.filter((a) => a.day > today && a.status === "booked").slice(0, 6))).catch(() => {}); }, [call, today]);
  if (!rows.length) return <div className="empty-state"><Ic.Clock /><div>Nothing else booked yet.</div></div>;
  return (
    <div className="list">
      {rows.map((a) => (
        <div className="li" key={a.ref}>
          <div className="time-box" style={{ background: "var(--accent-50)", color: "var(--accent)" }}><b>{new Date(a.day + "T12:00:00").getDate()}</b><small>{a.weekday}</small></div>
          <div className="grow who"><b dir="auto">{a.patient}</b><small>{a.time} · {a.ref}</small></div>
        </div>
      ))}
    </div>
  );
}

function Appointments({ call, toast, onChange }: { call: Call; toast: (s: string) => void; onChange: () => void }) {
  const [scope, setScope] = useState<"upcoming" | "past" | "all">("upcoming");
  const [rows, setRows] = useState<Appt[] | null>(null);
  const [q, setQ] = useState("");
  const load = useCallback(() => call<Appt[]>(`/api/doctor/appointments?scope=${scope}`).then(setRows).catch(() => setRows([])), [call, scope]);
  useEffect(() => { setRows(null); load(); }, [load]);
  const shown = useMemo(() => (rows || []).filter((a) => !q || `${a.ref} ${a.patient} ${a.phone}`.toLowerCase().includes(q.toLowerCase())), [rows, q]);
  return (
    <div className="card">
      <div className="filters">
        <div className="tabs">
          {(["upcoming", "past", "all"] as const).map((s) => <button key={s} className={scope === s ? "on" : ""} onClick={() => setScope(s)}>{s[0].toUpperCase() + s.slice(1)}</button>)}
        </div>
        <div className="search"><Ic.Search /><input className="input" placeholder="Search patient, MB number or phone" value={q} onChange={(e) => setQ(e.target.value)} /></div>
      </div>
      <div className="table-wrap">
        {rows === null ? <div className="empty-state">Loading…</div> : shown.length === 0 ? <div className="empty-state"><Ic.List /><div>No appointments here.</div></div> : (
          <table className="t">
            <thead><tr><th>Booking</th><th>Date &amp; time</th><th>Patient</th><th>Reason</th><th>Status</th><th></th></tr></thead>
            <tbody>
              {shown.map((a) => (
                <tr key={a.ref} className={a.status === "cancelled" ? "dim" : ""}>
                  <td><span className="ref">{a.ref}</span><div className="tiny muted">{a.source === "chat" ? "via chat" : "front desk"}</div></td>
                  <td className="who"><b>{niceDate(a.day)}</b><small>{a.time}</small></td>
                  <td className="who"><b dir="auto">{a.patient}</b><small>{a.phone}{a.age ? ` · age ${a.age}` : ""}</small></td>
                  <td dir="auto" className="small">{a.reason || <span className="muted">—</span>}</td>
                  <td><StatusPill s={a.status} /></td>
                  <td><VisitActions a={a} call={call} toast={toast} onChange={() => { load(); onChange(); }} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}

function Week({ ov, call }: { ov: Overview; call: Call }) {
  const [start, setStart] = useState(ov.today);
  const [days, setDays] = useState<DaySched[]>([]);
  const [pick, setPick] = useState(0);
  useEffect(() => { call<DaySched[]>(`/api/doctor/schedule?day=${start}&days=7`).then(setDays).catch(() => {}); }, [call, start]);
  const d = days[pick];
  return (
    <>
      <div className="row">
        <button className="btn sm icon" onClick={() => { setStart(addDays(start, -7)); setPick(0); }} aria-label="Previous week"><Ic.ChevronL /></button>
        <b className="grow" style={{ textAlign: "center" }}>{days.length ? `${niceDate(days[0].day)} – ${niceDate(days[days.length - 1].day)}` : ""}</b>
        <button className="btn sm" onClick={() => { setStart(ov.today); setPick(0); }}>This week</button>
        <button className="btn sm icon" onClick={() => { setStart(addDays(start, 7)); setPick(0); }} aria-label="Next week"><Ic.Chevron /></button>
      </div>
      <div className="week">
        {days.map((x, i) => {
          const n = x.slots.filter((s) => s.appointment && s.appointment.status !== "cancelled").length;
          return (
            <button key={x.day} className={`wd ${i === pick ? "on" : x.on_leave ? "leave" : x.shifts.length ? "" : "off"}`} onClick={() => setPick(i)}>
              <small>{WEEKDAYS[weekdayIdx(x.day)]}</small><b>{new Date(x.day + "T12:00:00").getDate()}</b>
              <em>{x.on_leave ? "Chutti" : x.shifts.length ? `${n} booked` : "Off"}</em>
            </button>
          );
        })}
      </div>
      {d && (
        <div className="card">
          <div className="card-h">
            <h3 className="grow">{niceDate(d.day, { weekday: "long", day: "numeric", month: "long" })}</h3>
            {d.on_leave ? <span className="pill leave">On leave{d.leave_note ? `: ${d.leave_note}` : ""}</span> : d.shifts.map((s) => <span key={s} className="pill brand"><Ic.Clock width={13} height={13} />{s}</span>)}
          </div>
          {!d.slots.length ? <div className="empty-state"><Ic.Beach /><div>No duty this day.</div></div> : (
            <div className="pcol-b" style={{ maxHeight: "none", display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(220px, 1fr))", padding: 16 }}>
              {d.slots.map((s) => (
                <div key={s.start_min} className={`sl ${s.state}`}>
                  <span className="tm">{s.time}</span>
                  <span className="nm" dir="auto">{s.appointment ? s.appointment.patient : s.state === "free" ? "Free" : s.state === "leave" ? "Leave" : "—"}</span>
                  {s.appointment && <span className="ref tiny">{s.appointment.ref}</span>}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </>
  );
}

function Leave({ ov, call, toast, onChange }: { ov: Overview; call: Call; toast: (s: string) => void; onChange: () => void }) {
  const [day, setDay] = useState(addDays(ov.today, 1));
  const [note, setNote] = useState("");
  const [affected, setAffected] = useState<Appt[] | null>(null);
  const add = async () => {
    try {
      const r = await call<{ affected: Appt[] }>("/api/doctor/leave", { method: "POST", body: JSON.stringify({ day, note }) });
      setAffected(r.affected); setNote(""); toast(`${niceDate(day)} blocked`); onChange();
    } catch (e) { toast((e as Error).message); }
  };
  const remove = async (d: string) => {
    try { await call(`/api/doctor/leave/${d}`, { method: "DELETE" }); toast(`${niceDate(d)} open again`); onChange(); } catch (e) { toast((e as Error).message); }
  };
  return (
    <div className="grid-2e">
      <div className="card">
        <div className="card-h"><Ic.Beach width={20} height={20} /><h3>Take a day off</h3></div>
        <div className="card-b" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
          <label className="field"><span>Date</span><input className="input" type="date" min={ov.today} value={day} onChange={(e) => setDay(e.target.value)} /></label>
          <label className="field"><span>Note (optional)</span><input className="input" placeholder="e.g. conference, family" value={note} onChange={(e) => setNote(e.target.value)} maxLength={120} /></label>
          <button className="btn primary" onClick={add} disabled={!day}><Ic.Plus />Block this day</button>
          <p className="small muted" style={{ margin: 0 }}>New patients cannot book you on this day. Bookings already made stay; the clinic will call those patients.</p>
          {affected && affected.length > 0 && (
            <div className="alert warn"><Ic.Alert /><div><b>{affected.length} patient(s) already booked that day:</b><br />{affected.map((a) => `${a.time} ${a.patient} (${a.ref}, ${a.phone})`).join("; ")}</div></div>
          )}
        </div>
      </div>
      <div className="card">
        <div className="card-h"><h3 className="grow">Upcoming days off</h3><span className="pill">{ov.leave.length}</span></div>
        {ov.leave.length === 0 ? <div className="empty-state"><Ic.Calendar /><div>No days off planned.</div></div> : (
          <div className="list">
            {ov.leave.map((l) => (
              <div className="li" key={l.day}>
                <div className="time-box" style={{ background: "var(--violet-50)", color: "var(--violet)" }}><b>{new Date(l.day + "T12:00:00").getDate()}</b><small>{WEEKDAYS[weekdayIdx(l.day)]}</small></div>
                <div className="grow who"><b>{niceDate(l.day, { weekday: "long", day: "numeric", month: "long" })}</b><small>{l.note || "No note"}</small></div>
                <button className="btn sm danger" onClick={() => remove(l.day)}><Ic.Trash />Remove</button>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

function Profile({ ov, call, toast }: { ov: Overview; call: Call; toast: (s: string) => void }) {
  const d = ov.doctor;
  const [pw, setPw] = useState(false);
  const [oldPw, setOldPw] = useState("");
  const [newPw, setNewPw] = useState("");
  const save = async () => {
    try { await call("/api/auth/password", { method: "POST", body: JSON.stringify({ old_password: oldPw, new_password: newPw }) }); toast("Password changed"); setPw(false); setOldPw(""); setNewPw(""); }
    catch (e) { toast((e as Error).message); }
  };
  return (
    <div className="grid-2e">
      <div className="card">
        <div className="card-b row" style={{ gap: 18, alignItems: "center" }}>
          <span className="logo" style={{ width: 64, height: 64, borderRadius: 18, fontSize: 22, fontWeight: 700 }}>{d.name.replace(/^Dr\.?\s*/, "").split(" ").map((w) => w[0]).join("").slice(0, 2)}</span>
          <div className="grow">
            <h2 style={{ fontSize: 20 }}>{d.name}</h2>
            <div className="ur" style={{ color: "var(--ink-2)" }}>{d.name_urdu}</div>
            <div className="row wrap" style={{ gap: 6, marginTop: 6 }}>
              <span className="pill brand">{d.department_name}</span>
              <span className="pill"><Ic.Building width={13} height={13} />{d.hospital}</span>
              {d.rating && <span className="pill warn"><Ic.Star width={13} height={13} />{d.rating}</span>}
            </div>
          </div>
        </div>
        <div className="card-b" style={{ borderTop: "1px solid var(--line)" }}>
          <div className="kv" style={{ gridTemplateColumns: "140px 1fr", fontSize: 14 }}>
            <span>Consultation fee</span><span>Rs {d.fee?.toLocaleString()}</span>
            <span>Experience</span><span>{d.experience_years ? `${d.experience_years} years` : "—"}</span>
            <span>Login</span><span><code>{d.username}</code></span>
          </div>
          <button className="btn sm" style={{ marginTop: 16 }} onClick={() => setPw(true)}><Ic.Key />Change password</button>
        </div>
      </div>
      <div className="card">
        <div className="card-h"><Ic.Clock width={20} height={20} /><h3 className="grow">Weekly duty hours</h3></div>
        <div className="card-b">
          <div className="hours">
            {WEEKDAYS.map((w, i) => {
              const s = d.duty.filter((x) => x.weekday === i);
              return <div key={w} className={s.length ? "on" : ""}><b>{w}</b>{s.length ? s.map((x) => <div key={x.start_min} style={{ padding: 0, border: 0, background: "none", color: "inherit" }}>{x.label}</div>) : "Off"}</div>;
            })}
          </div>
          <p className="small muted" style={{ marginBottom: 0 }}>Hours are set by the clinic admin. For a single day off, use <b>Days off</b>.</p>
        </div>
      </div>
      {pw && (
        <Modal title="Change password" onClose={() => setPw(false)} footer={<><button className="btn" onClick={() => setPw(false)}>Cancel</button><button className="btn primary" onClick={save} disabled={newPw.length < 6}>Save</button></>}>
          <label className="field"><span>Current password</span><input className="input" type="password" value={oldPw} onChange={(e) => setOldPw(e.target.value)} /></label>
          <label className="field"><span>New password (6+ characters)</span><input className="input" type="password" value={newPw} onChange={(e) => setNewPw(e.target.value)} /></label>
        </Modal>
      )}
    </div>
  );
}
