"use client";
// Admin dashboard: overview, all bookings, day planner per hospital, doctors (+ weekly hours, leave, login),
// hospitals, SMS reminders. Needs the admin login (see backend/portal.py).
import { useCallback, useEffect, useMemo, useState } from "react";
import { addDays, api, ApiError, hhmmToMin, loadSession, minToHHMM, niceDate, saveSession, Session, WEEKDAYS, WEEKDAYS_LONG } from "../../components/api";
import * as Ic from "../../components/icons";
import { LoginScreen, Modal, NavItem, Sidebar, StatusPill, useToast } from "../../components/ui";

type Appt = {
  ref: string; doctor: string; doctor_id: number; department: string; department_name: string; hospital: string; day: string; weekday: string;
  start_min: number; time: string; patient: string; phone: string; age?: string | null; reason?: string | null; status: string; source: string; lang?: string | null;
};
type Duty = { weekday: number; start_min: number; end_min: number; label?: string };
type Doctor = {
  id: number; name: string; name_urdu: string; department: string; department_name: string; hospital_id: number; hospital: string;
  rating?: number | null; experience_years?: number | null; fee?: number | null; active: boolean; duty: Duty[]; username?: string | null;
};
type Hospital = { id: number; name_roman: string; name_urdu: string; area: string; area_name: string; address: string; phone: string; rating: number | null; doctors: number; departments: string[] };
type Overview = {
  today: string; now: string;
  totals: { hospitals: number; doctors: number; doctors_off: number; today: number; upcoming: number; cancelled: number; completed: number };
  next_7_days: { day: string; weekday: string; booked: number }[];
  by_department: { key: string; name: string; booked: number }[];
  by_hospital: { name: string; booked: number }[];
  by_source: Record<string, number>;
  recent: Appt[];
};
type SlotRow = { start_min: number; time: string; state: string; appointment: Appt | null };
type DayCol = { doctor: Doctor; on_leave: boolean; leave_note?: string | null; shifts: string[]; slots: SlotRow[]; cancelled: Appt[] };
type Day = { day: string; weekday: string; doctors: DayCol[]; totals: { booked: number; free: number; doctors_on_duty: number } };
type Reminder = { ref: string; kind: string; channel: string; status: string; detail: string | null; message: string; created_at: string };
type Reminders = { provider: string; due_now: { ref: string; kind: string }[]; log: Reminder[] };
type Dept = { key: string; name: string; fee: number };
type Area = { key: string; name: string };
type Call = <T>(path: string, init?: RequestInit) => Promise<T>;
type Toast = (s: string) => void;

export default function AdminPage() {
  const [session, setSession] = useState<Session | null>(null);
  const [ready, setReady] = useState(false);
  useEffect(() => { setSession(loadSession("admin")); setReady(true); }, []);
  if (!ready) return null;
  if (!session) return <LoginScreen role="admin" onLogin={setSession} />;
  return <Dashboard session={session} onLogout={() => { saveSession(null, "admin"); setSession(null); }} />;
}

function Dashboard({ session, onLogout }: { session: Session; onLogout: () => void }) {
  const [view, setView] = useState("overview");
  const [menu, setMenu] = useState(false);
  const [ov, setOv] = useState<Overview | null>(null);
  const [hospitals, setHospitals] = useState<Hospital[]>([]);
  const [depts, setDepts] = useState<Dept[]>([]);
  const [areas, setAreas] = useState<Area[]>([]);
  const [err, setErr] = useState("");
  const [tick, setTick] = useState(0);
  const { toast, node: toastNode } = useToast();

  const call: Call = useCallback(async <T,>(path: string, init?: RequestInit) => {
    try { return await api<T>(path, init, session.token); }
    catch (e) { if (e instanceof ApiError && e.status === 401) onLogout(); throw e; }
  }, [session.token, onLogout]);

  const refresh = useCallback(async () => {
    try {
      const [o, h] = await Promise.all([call<Overview>("/api/admin/overview"), call<Hospital[]>("/api/admin/hospitals")]);
      setOv(o); setHospitals(h); setErr(""); setTick((t) => t + 1);
    } catch (e) { setErr((e as Error).message); }
  }, [call]);
  useEffect(() => {
    refresh();
    call<Dept[]>("/api/admin/departments").then(setDepts).catch(() => {});
    call<Area[]>("/api/admin/areas").then(setAreas).catch(() => {});
  }, [refresh, call]);

  const nav: NavItem[] = [
    { key: "overview", label: "Overview", icon: Ic.Grid },
    { key: "bookings", label: "Bookings", icon: Ic.List, count: ov?.totals.upcoming },
    { key: "planner", label: "Day planner", icon: Ic.Calendar },
    { key: "doctors", label: "Doctors", icon: Ic.Stetho, count: ov?.totals.doctors },
    { key: "hospitals", label: "Hospitals", icon: Ic.Building, count: ov?.totals.hospitals },
    { key: "reminders", label: "SMS reminders", icon: Ic.Bell },
  ];
  const titles: Record<string, [string, string]> = {
    overview: ["Overview", ov ? `${niceDate(ov.today, { weekday: "long", day: "numeric", month: "long", year: "numeric" })} · ${ov.now.slice(11)} PKT` : ""],
    bookings: ["Bookings", "Every appointment across all hospitals"],
    planner: ["Day planner", "Each doctor's 20-minute slots for one day"],
    doctors: ["Doctors", "Profiles, weekly hours, days off and logins"],
    hospitals: ["Hospitals", "The clinic network the assistant searches"],
    reminders: ["SMS reminders", "Reminders sent before each visit"],
  };

  return (
    <div className="shell">
      <Sidebar items={nav} active={view} onPick={(k) => { setView(k); setMenu(false); }} open={menu}
        who="Administrator" sub={`@${session.username}`} onLogout={onLogout} sectionLabel="Admin console" />
      <div className="content" onClick={() => menu && setMenu(false)}>
        <div className="content-h">
          <button className="btn icon sm menu-btn" onClick={(e) => { e.stopPropagation(); setMenu(true); }} aria-label="Menu"><Ic.Menu /></button>
          <div className="grow"><h1>{titles[view][0]}</h1><div className="sub">{titles[view][1]}</div></div>
          <button className="btn sm" onClick={refresh}><Ic.Refresh /><span className="hide-sm">Refresh</span></button>
        </div>
        <div className="content-b">
          {err && <div className="alert bad"><Ic.Alert />{err}</div>}
          {ov && view === "overview" && <OverviewView ov={ov} go={setView} />}
          {view === "bookings" && <Bookings call={call} toast={toast} hospitals={hospitals} onChange={refresh} />}
          {ov && view === "planner" && <Planner call={call} hospitals={hospitals} today={ov.today} tick={tick} />}
          {view === "doctors" && <Doctors call={call} toast={toast} hospitals={hospitals} depts={depts} onChange={refresh} today={ov?.today || ""} />}
          {view === "hospitals" && <Hospitals call={call} toast={toast} hospitals={hospitals} areas={areas} depts={depts} onChange={refresh} />}
          {view === "reminders" && <RemindersView call={call} toast={toast} onChange={refresh} />}
        </div>
      </div>
      {toastNode}
    </div>
  );
}

function Stat({ icon: Icon, tone, v, l }: { icon: typeof Ic.Grid; tone: string; v: React.ReactNode; l: string }) {
  return <div className="card stat"><span className={`ic ${tone}`}><Icon /></span><div><div className="v">{v}</div><div className="l">{l}</div></div></div>;
}

// ------------------------------------------------------------------------------------------- overview
function OverviewView({ ov, go }: { ov: Overview; go: (v: string) => void }) {
  const max = Math.max(1, ...ov.next_7_days.map((d) => d.booked));
  const maxDept = Math.max(1, ...ov.by_department.map((d) => d.booked));
  const chat = ov.by_source.chat || 0;
  const seed = ov.by_source.seed || 0;
  return (
    <>
      <div className="stats">
        <Stat icon={Ic.Calendar} tone="brand" v={ov.totals.today} l="Booked for today" />
        <Stat icon={Ic.Clock} tone="blue" v={ov.totals.upcoming} l="Upcoming bookings" />
        <Stat icon={Ic.Stetho} tone="violet" v={ov.totals.doctors} l={`Active doctors${ov.totals.doctors_off ? ` · ${ov.totals.doctors_off} off` : ""}`} />
        <Stat icon={Ic.Building} tone="warn" v={ov.totals.hospitals} l="Hospitals" />
      </div>
      <div className="grid-2">
        <div className="card">
          <div className="card-h"><h3 className="grow">Bookings, next 7 days</h3><span className="pill brand">{ov.next_7_days.reduce((a, b) => a + b.booked, 0)} total</span></div>
          <div className="card-b">
            <div className="bars">
              {ov.next_7_days.map((d, i) => (
                <div key={d.day} className={`b ${i === 0 ? "today" : ""}`}>
                  <em>{d.booked}</em>
                  <i style={{ height: `${(d.booked / max) * 100}%` }} />
                  <span>{i === 0 ? "Today" : d.weekday}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
        <div className="card">
          <div className="card-h"><h3 className="grow">Upcoming by department</h3></div>
          <div className="card-b">
            {ov.by_department.length === 0 ? <div className="muted">No upcoming bookings.</div> : ov.by_department.map((d) => (
              <div className="hbar" key={d.key}><span>{d.name}</span><span className="track"><i style={{ width: `${(d.booked / maxDept) * 100}%` }} /></span><b>{d.booked}</b></div>
            ))}
            <div className="row" style={{ marginTop: 16, gap: 8 }}>
              <span className="pill brand">{chat} via chat assistant</span>
              <span className="pill">{seed} demo seed</span>
            </div>
          </div>
        </div>
      </div>
      <div className="grid-2">
        <div className="card">
          <div className="card-h"><h3 className="grow">Latest bookings from the chat</h3><button className="btn sm ghost" onClick={() => go("bookings")}>All bookings <Ic.Chevron /></button></div>
          {ov.recent.length === 0 ? <div className="empty-state"><Ic.Chat /><div>No chat bookings yet. Try the patient chat.</div></div> : (
            <div className="table-wrap"><table className="t">
              <tbody>{ov.recent.map((a) => (
                <tr key={a.ref}><td><span className="ref">{a.ref}</span></td><td className="who"><b dir="auto">{a.patient}</b><small>{a.doctor}</small></td><td className="who"><b>{niceDate(a.day)}</b><small>{a.time}</small></td><td><StatusPill s={a.status} /></td></tr>
              ))}</tbody>
            </table></div>
          )}
        </div>
        <div className="card">
          <div className="card-h"><h3 className="grow">Status of all bookings</h3></div>
          <div className="card-b" style={{ display: "grid", gap: 12 }}>
            <div className="row"><StatusPill s="booked" /><span className="grow" /><b>{ov.totals.upcoming}</b><span className="muted small">upcoming</span></div>
            <div className="row"><StatusPill s="completed" /><span className="grow" /><b>{ov.totals.completed}</b></div>
            <div className="row"><StatusPill s="cancelled" /><span className="grow" /><b>{ov.totals.cancelled}</b></div>
            <hr style={{ border: 0, borderTop: "1px solid var(--line)", margin: "4px 0" }} />
            {ov.by_hospital.slice(0, 4).map((h) => <div className="row small" key={h.name}><Ic.Building width={16} height={16} className="muted" /><span className="grow">{h.name}</span><b>{h.booked}</b></div>)}
          </div>
        </div>
      </div>
    </>
  );
}

// ------------------------------------------------------------------------------------------- bookings
function Bookings({ call, toast, hospitals, onChange }: { call: Call; toast: Toast; hospitals: Hospital[]; onChange: () => void }) {
  const [rows, setRows] = useState<Appt[] | null>(null);
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const [hid, setHid] = useState("");
  const [range, setRange] = useState("upcoming");
  const [today, setToday] = useState("");
  const [confirm, setConfirm] = useState<Appt | null>(null);

  const load = useCallback(async () => {
    const t = today || (await call<{ today: string }>("/api/admin/overview")).today;
    if (!today) setToday(t);
    const p = new URLSearchParams();
    if (q) p.set("q", q);
    if (status) p.set("status", status);
    if (hid) p.set("hospital_id", hid);
    if (range === "upcoming") p.set("day_from", t);
    if (range === "today") { p.set("day_from", t); p.set("day_to", t); }
    if (range === "past") p.set("day_to", addDays(t, -1));
    try { setRows(await call<Appt[]>(`/api/admin/bookings?${p}`)); } catch (e) { toast((e as Error).message); setRows([]); }
  }, [call, q, status, hid, range, today, toast]);
  useEffect(() => { const t = setTimeout(load, 200); return () => clearTimeout(t); }, [load]);

  const setSt = async (a: Appt, s: string) => {
    try { await call(`/api/admin/appointments/${a.ref}/status`, { method: "POST", body: JSON.stringify({ status: s }) }); toast(`${a.ref}: ${s.replace("_", "-")}`); setConfirm(null); load(); onChange(); }
    catch (e) { toast((e as Error).message); }
  };

  return (
    <div className="card">
      <div className="filters">
        <div className="tabs">
          {["today", "upcoming", "past", "all"].map((r) => <button key={r} className={range === r ? "on" : ""} onClick={() => setRange(r)}>{r[0].toUpperCase() + r.slice(1)}</button>)}
        </div>
        <div className="search"><Ic.Search /><input className="input" placeholder="Search MB number, patient, phone or doctor" value={q} onChange={(e) => setQ(e.target.value)} /></div>
        <select className="input" value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Status">
          <option value="">All statuses</option><option value="booked">Booked</option><option value="completed">Visit done</option><option value="no_show">No-show</option><option value="cancelled">Cancelled</option>
        </select>
        <select className="input" value={hid} onChange={(e) => setHid(e.target.value)} aria-label="Hospital" style={{ maxWidth: 220 }}>
          <option value="">All hospitals</option>{hospitals.map((h) => <option key={h.id} value={h.id}>{h.name_roman}</option>)}
        </select>
      </div>
      <div className="table-wrap">
        {rows === null ? <div className="empty-state">Loading…</div> : rows.length === 0 ? <div className="empty-state"><Ic.List /><div>No bookings match.</div></div> : (
          <table className="t">
            <thead><tr><th>Booking</th><th>Patient</th><th>Doctor</th><th>Date &amp; time</th><th>Status</th><th></th></tr></thead>
            <tbody>
              {rows.map((a) => (
                <tr key={a.ref} className={a.status === "cancelled" ? "dim" : ""}>
                  <td><span className="ref">{a.ref}</span><div className="tiny muted">{a.source === "chat" ? `chat · ${a.lang || ""}` : "seed"}</div></td>
                  <td className="who"><b dir="auto">{a.patient}</b><small>{a.phone}{a.age ? ` · ${a.age} y` : ""}</small></td>
                  <td className="who"><b>{a.doctor}</b><small>{a.department_name} · {a.hospital}</small></td>
                  <td className="who"><b>{niceDate(a.day)}</b><small>{a.time}</small></td>
                  <td><StatusPill s={a.status} /></td>
                  <td>
                    <div className="actions">
                      {a.status === "booked" && a.day <= today && <button className="btn sm" onClick={() => setSt(a, "completed")}><Ic.Check />Done</button>}
                      {a.status === "booked" && <button className="btn sm danger" onClick={() => setConfirm(a)}>Cancel</button>}
                      {(a.status === "completed" || a.status === "no_show") && <button className="btn sm ghost" onClick={() => setSt(a, "booked")}>Undo</button>}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      {confirm && (
        <Modal title={`Cancel ${confirm.ref}?`} onClose={() => setConfirm(null)}
          footer={<><button className="btn" onClick={() => setConfirm(null)}>Keep it</button><button className="btn primary" style={{ background: "var(--bad)", borderColor: "var(--bad)" }} onClick={() => setSt(confirm, "cancelled")}>Cancel booking</button></>}>
          <p style={{ margin: 0 }}><b dir="auto">{confirm.patient}</b> with <b>{confirm.doctor}</b> on {niceDate(confirm.day, { weekday: "long", day: "numeric", month: "long" })} at {confirm.time}.</p>
          <p className="muted small" style={{ margin: 0 }}>The slot opens again for other patients. Please call the patient on {confirm.phone}.</p>
        </Modal>
      )}
    </div>
  );
}

// ------------------------------------------------------------------------------------------- planner
function Planner({ call, hospitals, today, tick }: { call: Call; hospitals: Hospital[]; today: string; tick: number }) {
  const [day, setDay] = useState(today);
  const [hid, setHid] = useState(1);
  const [data, setData] = useState<Day | null>(null);
  const [onlyBooked, setOnlyBooked] = useState(false);
  useEffect(() => { call<Day>(`/api/admin/day?day=${day}&hospital_id=${hid}`).then(setData).catch(() => setData(null)); }, [call, day, hid, tick]);
  return (
    <>
      <div className="card">
        <div className="filters" style={{ borderBottom: 0 }}>
          <select className="input" value={hid} onChange={(e) => setHid(Number(e.target.value))} aria-label="Hospital" style={{ minWidth: 220 }}>
            {hospitals.map((h) => <option key={h.id} value={h.id}>{h.name_roman}</option>)}
          </select>
          <button className="btn sm icon" onClick={() => setDay(addDays(day, -1))} aria-label="Previous day"><Ic.ChevronL /></button>
          <input className="input" type="date" value={day} onChange={(e) => e.target.value && setDay(e.target.value)} />
          <button className="btn sm icon" onClick={() => setDay(addDays(day, 1))} aria-label="Next day"><Ic.Chevron /></button>
          <button className="btn sm" onClick={() => setDay(today)}>Today</button>
          <label className="row small" style={{ gap: 8, cursor: "pointer" }}><span className="switch"><input type="checkbox" checked={onlyBooked} onChange={(e) => setOnlyBooked(e.target.checked)} /><span /></span>Booked only</label>
          <span className="grow" />
          {data && <><span className="pill brand">{data.totals.booked} booked</span><span className="pill">{data.totals.free} free</span><span className="pill info">{data.totals.doctors_on_duty} on duty</span></>}
        </div>
      </div>
      {data && data.doctors.length === 0 && <div className="card empty-state"><Ic.Beach /><div>No doctor on duty on {data.weekday}.</div></div>}
      <div className="planner">
        {data?.doctors.map((c) => {
          const slots = c.slots.filter((s) => !onlyBooked || s.appointment);
          return (
            <div className="card pcol" key={c.doctor.id}>
              <div className="pcol-h">
                <div className="row"><b className="grow">{c.doctor.name}</b>{c.on_leave && <span className="pill leave">Leave</span>}</div>
                <small>{c.doctor.department_name} · {c.shifts.join(", ")}</small>
              </div>
              <div className="pcol-b">
                {slots.length === 0 && <div className="muted small" style={{ padding: 8 }}>No bookings.</div>}
                {slots.map((s) => (
                  <div key={s.start_min} className={`sl ${s.state}`} title={s.appointment ? `${s.appointment.ref} · ${s.appointment.phone}` : ""}>
                    <span className="tm">{s.time}</span>
                    <span className="nm" dir="auto">{s.appointment ? s.appointment.patient : s.state === "free" ? "Free" : s.state === "leave" ? "Leave" : "—"}</span>
                    {s.appointment && <span className="ref tiny">{s.appointment.ref}</span>}
                  </div>
                ))}
                {c.cancelled.map((a) => <div key={a.ref} className="sl past" style={{ textDecoration: "line-through" }}><span className="tm">{a.time}</span><span className="nm">{a.patient}</span><span className="ref tiny">{a.ref}</span></div>)}
              </div>
            </div>
          );
        })}
      </div>
    </>
  );
}

// ------------------------------------------------------------------------------------------- doctors
function Doctors({ call, toast, hospitals, depts, onChange, today }: { call: Call; toast: Toast; hospitals: Hospital[]; depts: Dept[]; onChange: () => void; today: string }) {
  const [rows, setRows] = useState<Doctor[] | null>(null);
  const [hid, setHid] = useState("1");
  const [dept, setDept] = useState("");
  const [q, setQ] = useState("");
  const [edit, setEdit] = useState<Doctor | "new" | null>(null);
  const [hours, setHours] = useState<Doctor | null>(null);
  const [leave, setLeave] = useState<Doctor | null>(null);
  const [pw, setPw] = useState<Doctor | null>(null);
  const load = useCallback(() => call<Doctor[]>(`/api/admin/doctors${hid ? `?hospital_id=${hid}` : ""}`).then(setRows).catch(() => setRows([])), [call, hid]);
  useEffect(() => { load(); }, [load]);
  const shown = useMemo(() => (rows || []).filter((d) => (!dept || d.department === dept) && (!q || `${d.name} ${d.username}`.toLowerCase().includes(q.toLowerCase()))), [rows, dept, q]);
  const done = () => { load(); onChange(); };

  return (
    <div className="card">
      <div className="filters">
        <div className="search"><Ic.Search /><input className="input" placeholder="Search doctor or login" value={q} onChange={(e) => setQ(e.target.value)} /></div>
        <select className="input" value={hid} onChange={(e) => setHid(e.target.value)} aria-label="Hospital" style={{ maxWidth: 240 }}>
          <option value="">All hospitals</option>{hospitals.map((h) => <option key={h.id} value={h.id}>{h.name_roman}</option>)}
        </select>
        <select className="input" value={dept} onChange={(e) => setDept(e.target.value)} aria-label="Department">
          <option value="">All departments</option>{depts.map((d) => <option key={d.key} value={d.key}>{d.name}</option>)}
        </select>
        <button className="btn primary sm" onClick={() => setEdit("new")}><Ic.Plus />Add doctor</button>
      </div>
      <div className="table-wrap">
        {rows === null ? <div className="empty-state">Loading…</div> : shown.length === 0 ? <div className="empty-state"><Ic.Stetho /><div>No doctors match.</div></div> : (
          <table className="t">
            <thead><tr><th>Doctor</th><th>Department</th><th>Weekly hours</th><th>Fee</th><th>Login</th><th></th></tr></thead>
            <tbody>
              {shown.map((d) => (
                <tr key={d.id} className={d.active ? "" : "dim"}>
                  <td className="who"><b>{d.name} {!d.active && <span className="pill bad" style={{ marginLeft: 6 }}>Off</span>}</b><small>{d.hospital}{d.rating ? ` · ★ ${d.rating}` : ""}{d.experience_years ? ` · ${d.experience_years} yrs` : ""}</small></td>
                  <td>{d.department_name}</td>
                  <td className="small">{d.duty.length === 0 ? <span className="muted">No hours</span> : <DutySummary duty={d.duty} />}</td>
                  <td>Rs {d.fee?.toLocaleString() ?? "—"}</td>
                  <td><code className="small">{d.username}</code></td>
                  <td>
                    <div className="actions">
                      <button className="btn sm icon" title="Edit profile" aria-label="Edit" onClick={() => setEdit(d)}><Ic.Edit /></button>
                      <button className="btn sm icon" title="Weekly hours" aria-label="Hours" onClick={() => setHours(d)}><Ic.Clock /></button>
                      <button className="btn sm icon" title="Days off" aria-label="Days off" onClick={() => setLeave(d)}><Ic.Beach /></button>
                      <button className="btn sm icon" title="Reset password" aria-label="Password" onClick={() => setPw(d)}><Ic.Key /></button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      {edit && <DoctorForm doc={edit === "new" ? null : edit} defaultHospital={Number(hid) || 1} hospitals={hospitals} depts={depts} call={call}
        onClose={() => setEdit(null)} onSaved={(d, isNew) => { setEdit(null); done(); toast(isNew ? `${d.name} added · login: ${d.username} / doctor123` : `${d.name} saved`); if (isNew) setHours(d); }} />}
      {hours && <HoursForm doc={hours} call={call} onClose={() => setHours(null)} onSaved={() => { setHours(null); done(); toast("Hours saved"); }} />}
      {leave && <LeaveForm doc={leave} call={call} today={today} toast={toast} onClose={() => setLeave(null)} />}
      {pw && <PasswordForm doc={pw} call={call} onClose={() => setPw(null)} onSaved={() => { setPw(null); toast("Password changed"); }} />}
    </div>
  );
}

function DutySummary({ duty }: { duty: Duty[] }) {
  const groups: Record<string, number[]> = {};
  duty.forEach((d) => { const k = `${minToHHMM(d.start_min)}–${minToHHMM(d.end_min)}`; (groups[k] ||= []).push(d.weekday); });
  return <>{Object.entries(groups).map(([k, days]) => <div key={k}><b>{days.map((x) => WEEKDAYS[x]).join(", ")}</b> <span className="muted">{k}</span></div>)}</>;
}

function DoctorForm({ doc, defaultHospital, hospitals, depts, call, onClose, onSaved }: {
  doc: Doctor | null; defaultHospital: number; hospitals: Hospital[]; depts: Dept[]; call: Call; onClose: () => void; onSaved: (d: Doctor, isNew: boolean) => void;
}) {
  const [f, setF] = useState({
    name_roman: doc?.name || "", name_urdu: doc?.name_urdu || "", department: doc?.department || depts[0]?.key || "general_physician",
    hospital_id: doc?.hospital_id || defaultHospital, fee: doc?.fee ?? "", experience_years: doc?.experience_years ?? "", rating: doc?.rating ?? "", active: doc ? doc.active : true,
  });
  const [err, setErr] = useState("");
  const up = (k: string, v: unknown) => setF((x) => ({ ...x, [k]: v }));
  const num = (v: unknown) => (v === "" || v === null ? null : Number(v));
  const save = async () => {
    try {
      const body = { ...f, fee: num(f.fee), experience_years: num(f.experience_years), rating: num(f.rating) };
      const d = await call<Doctor>(doc ? `/api/admin/doctors/${doc.id}` : "/api/admin/doctors", { method: doc ? "PUT" : "POST", body: JSON.stringify(body) });
      onSaved(d, !doc);
    } catch (e) { setErr((e as Error).message); }
  };
  return (
    <Modal title={doc ? `Edit ${doc.name}` : "Add a doctor"} onClose={onClose}
      footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn primary" onClick={save} disabled={f.name_roman.trim().length < 3}>{doc ? "Save" : "Add doctor"}</button></>}>
      <div className="form-grid">
        <label className="field"><span>Name (English / Roman)</span><input className="input" value={f.name_roman} onChange={(e) => up("name_roman", e.target.value)} placeholder="Dr. Zainab Ali" /></label>
        <label className="field"><span>Name in Urdu</span><input className="input ur" dir="rtl" value={f.name_urdu} onChange={(e) => up("name_urdu", e.target.value)} placeholder="ڈاکٹر زینب علی" /></label>
        <label className="field"><span>Department</span><select className="input" value={f.department} onChange={(e) => up("department", e.target.value)}>{depts.map((d) => <option key={d.key} value={d.key}>{d.name}</option>)}</select></label>
        <label className="field"><span>Hospital</span><select className="input" value={f.hospital_id} onChange={(e) => up("hospital_id", Number(e.target.value))}>{hospitals.map((h) => <option key={h.id} value={h.id}>{h.name_roman}</option>)}</select></label>
        <label className="field"><span>Fee (Rs, blank = department fee)</span><input className="input" type="number" min={0} value={f.fee as number | string} onChange={(e) => up("fee", e.target.value)} /></label>
        <label className="field"><span>Experience (years)</span><input className="input" type="number" min={0} value={f.experience_years as number | string} onChange={(e) => up("experience_years", e.target.value)} /></label>
        <label className="field"><span>Rating (0–5)</span><input className="input" type="number" min={0} max={5} step={0.1} value={f.rating as number | string} onChange={(e) => up("rating", e.target.value)} /></label>
        <label className="field"><span>Taking patients</span><span className="row" style={{ height: 40 }}><span className="switch"><input type="checkbox" checked={f.active} onChange={(e) => up("active", e.target.checked)} /><span /></span><span className="small muted">{f.active ? "Active: the assistant can book" : "Off: hidden from the assistant"}</span></span></label>
      </div>
      {!doc && <p className="small muted" style={{ margin: 0 }}>A login is created automatically (first.last, password doctor123). Set weekly hours next.</p>}
      {err && <div className="alert bad"><Ic.Alert />{err}</div>}
    </Modal>
  );
}

function HoursForm({ doc, call, onClose, onSaved }: { doc: Doctor; call: Call; onClose: () => void; onSaved: () => void }) {
  const [rows, setRows] = useState<Duty[]>(doc.duty.map(({ weekday, start_min, end_min }) => ({ weekday, start_min, end_min })));
  const [err, setErr] = useState("");
  const up = (i: number, k: keyof Duty, v: number) => setRows((r) => r.map((x, j) => (j === i ? { ...x, [k]: v } : x)));
  const preset = (days: number[], a: number, b: number) => setRows(days.map((w) => ({ weekday: w, start_min: a * 60, end_min: b * 60 })));
  const save = async () => {
    try { await call(`/api/admin/doctors/${doc.id}/duty`, { method: "PUT", body: JSON.stringify({ duty: rows }) }); onSaved(); }
    catch (e) { setErr((e as Error).message); }
  };
  return (
    <Modal title={`Weekly hours · ${doc.name}`} onClose={onClose} wide
      footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn primary" onClick={save}>Save hours</button></>}>
      <div className="row wrap small" style={{ gap: 6 }}>
        <span className="muted">Quick fill:</span>
        <button className="btn sm" onClick={() => preset([0, 1, 2, 3, 4, 5], 10, 14)}>Mon–Sat 10–2</button>
        <button className="btn sm" onClick={() => preset([0, 2, 4], 17, 21)}>Mon/Wed/Fri 5–9 pm</button>
        <button className="btn sm" onClick={() => preset([1, 3, 5], 16, 20)}>Tue/Thu/Sat 4–8 pm</button>
        <button className="btn sm ghost" onClick={() => setRows([])}>Clear</button>
      </div>
      {rows.length === 0 && <div className="muted small">No hours: patients cannot book this doctor.</div>}
      {rows.map((r, i) => (
        <div className="duty-row" key={i}>
          <select className="input" value={r.weekday} onChange={(e) => up(i, "weekday", Number(e.target.value))}>{WEEKDAYS_LONG.map((w, k) => <option key={w} value={k}>{w}</option>)}</select>
          <input className="input" type="time" step={1200} value={minToHHMM(r.start_min)} onChange={(e) => up(i, "start_min", hhmmToMin(e.target.value))} aria-label="Start" />
          <input className="input" type="time" step={1200} value={minToHHMM(r.end_min)} onChange={(e) => up(i, "end_min", hhmmToMin(e.target.value))} aria-label="End" />
          <button className="btn icon sm danger" onClick={() => setRows((x) => x.filter((_, j) => j !== i))} aria-label="Remove"><Ic.Trash /></button>
        </div>
      ))}
      <button className="btn sm" style={{ alignSelf: "flex-start" }} onClick={() => setRows((x) => [...x, { weekday: x.length ? Math.min(6, x[x.length - 1].weekday + 1) : 0, start_min: 600, end_min: 840 }])}><Ic.Plus />Add shift</button>
      <p className="small muted" style={{ margin: 0 }}>Slots are 20 minutes. Existing bookings are kept even if they fall outside the new hours. Sunday is normally closed.</p>
      {err && <div className="alert bad"><Ic.Alert />{err}</div>}
    </Modal>
  );
}

function LeaveForm({ doc, call, today, toast, onClose }: { doc: Doctor; call: Call; today: string; toast: Toast; onClose: () => void }) {
  const [list, setList] = useState<{ day: string; note: string | null }[]>([]);
  const [day, setDay] = useState(addDays(today, 1));
  const [note, setNote] = useState("");
  const [affected, setAffected] = useState<Appt[]>([]);
  const load = useCallback(() => call<{ day: string; note: string | null }[]>(`/api/admin/doctors/${doc.id}/leave`).then(setList).catch(() => {}), [call, doc.id]);
  useEffect(() => { load(); }, [load]);
  const add = async () => {
    try { const r = await call<{ affected: Appt[] }>(`/api/admin/doctors/${doc.id}/leave`, { method: "POST", body: JSON.stringify({ day, note }) }); setAffected(r.affected); setNote(""); load(); toast(`${niceDate(day)} blocked`); }
    catch (e) { toast((e as Error).message); }
  };
  const del = async (d: string) => { await call(`/api/admin/doctors/${doc.id}/leave/${d}`, { method: "DELETE" }).catch(() => {}); load(); };
  return (
    <Modal title={`Days off · ${doc.name}`} onClose={onClose}>
      <div className="row wrap">
        <input className="input" type="date" min={today} value={day} onChange={(e) => setDay(e.target.value)} />
        <input className="input grow" placeholder="Note (optional)" value={note} onChange={(e) => setNote(e.target.value)} />
        <button className="btn primary" onClick={add}><Ic.Plus />Block</button>
      </div>
      {affected.length > 0 && <div className="alert warn"><Ic.Alert /><div>Already booked that day: {affected.map((a) => `${a.time} ${a.patient} (${a.ref}, ${a.phone})`).join("; ")}. Cancel or move them from Bookings.</div></div>}
      {list.length === 0 ? <div className="muted small">No upcoming days off.</div> : list.map((l) => (
        <div className="row" key={l.day}><span className="pill leave">{niceDate(l.day)}</span><span className="grow small muted">{l.note || ""}</span><button className="btn sm danger" onClick={() => del(l.day)}><Ic.Trash /></button></div>
      ))}
    </Modal>
  );
}

function PasswordForm({ doc, call, onClose, onSaved }: { doc: Doctor; call: Call; onClose: () => void; onSaved: () => void }) {
  const [pw, setPw] = useState("");
  const [err, setErr] = useState("");
  const save = async () => {
    try { await call(`/api/admin/doctors/${doc.id}/password`, { method: "POST", body: JSON.stringify({ password: pw }) }); onSaved(); }
    catch (e) { setErr((e as Error).message); }
  };
  return (
    <Modal title={`Reset password · ${doc.name}`} onClose={onClose} footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn primary" disabled={pw.length < 6} onClick={save}>Set password</button></>}>
      <p className="small muted" style={{ margin: 0 }}>Login: <code>{doc.username}</code></p>
      <label className="field"><span>New password (6+ characters)</span><input className="input" type="text" value={pw} onChange={(e) => setPw(e.target.value)} /></label>
      {err && <div className="alert bad"><Ic.Alert />{err}</div>}
    </Modal>
  );
}

// ------------------------------------------------------------------------------------------- hospitals
function Hospitals({ call, toast, hospitals, areas, depts, onChange }: { call: Call; toast: Toast; hospitals: Hospital[]; areas: Area[]; depts: Dept[]; onChange: () => void }) {
  const [edit, setEdit] = useState<Hospital | "new" | null>(null);
  const [q, setQ] = useState("");
  const deptName = (k: string) => depts.find((d) => d.key === k)?.name || k;
  const shown = hospitals.filter((h) => !q || `${h.name_roman} ${h.area_name}`.toLowerCase().includes(q.toLowerCase()));
  const del = async (h: Hospital) => {
    try { await call(`/api/admin/hospitals/${h.id}`, { method: "DELETE" }); toast(`${h.name_roman} removed`); onChange(); } catch (e) { toast((e as Error).message); }
  };
  return (
    <>
      <div className="card">
        <div className="filters" style={{ borderBottom: 0 }}>
          <div className="search"><Ic.Search /><input className="input" placeholder="Search hospital or area" value={q} onChange={(e) => setQ(e.target.value)} /></div>
          <button className="btn primary sm" onClick={() => setEdit("new")}><Ic.Plus />Add hospital</button>
        </div>
      </div>
      <div className="planner" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(300px, 1fr))" }}>
        {shown.map((h) => (
          <div className="card" key={h.id}>
            <div className="card-b" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              <div className="row" style={{ alignItems: "flex-start" }}>
                <span className={`ic ${h.id === 1 ? "brand" : "blue"}`} style={{ width: 42, height: 42, borderRadius: 12, display: "grid", placeItems: "center", flex: "none" }}><Ic.Building width={22} height={22} /></span>
                <div className="grow" style={{ minWidth: 0 }}>
                  <b style={{ display: "block" }}>{h.name_roman}</b>
                  <div className="ur small muted" style={{ lineHeight: 1.8 }}>{h.name_urdu}</div>
                </div>
                {h.rating && <span className="pill warn"><Ic.Star width={12} height={12} />{h.rating}</span>}
              </div>
              <div className="small muted row" style={{ gap: 6 }}><Ic.Pin width={15} height={15} />{h.area_name} · {h.phone}</div>
              <div className="row wrap" style={{ gap: 4 }}>{h.departments.map((d) => <span key={d} className="pill" style={{ height: 22, fontSize: 11 }}>{deptName(d)}</span>)}</div>
              <div className="row" style={{ marginTop: 4 }}>
                <span className="pill brand"><Ic.Stetho width={13} height={13} />{h.doctors} doctors</span>
                <span className="grow" />
                <button className="btn sm icon" onClick={() => setEdit(h)} aria-label="Edit"><Ic.Edit /></button>
                {h.id !== 1 && h.doctors === 0 && <button className="btn sm icon danger" onClick={() => del(h)} aria-label="Remove"><Ic.Trash /></button>}
              </div>
            </div>
          </div>
        ))}
      </div>
      {edit && <HospitalForm h={edit === "new" ? null : edit} areas={areas} call={call} onClose={() => setEdit(null)} onSaved={(x) => { setEdit(null); toast(`${x.name_roman} saved`); onChange(); }} />}
    </>
  );
}

function HospitalForm({ h, areas, call, onClose, onSaved }: { h: Hospital | null; areas: Area[]; call: Call; onClose: () => void; onSaved: (h: Hospital) => void }) {
  const [f, setF] = useState({ name_roman: h?.name_roman || "", name_urdu: h?.name_urdu || "", area: h?.area || areas[0]?.key || "gulberg", address: h?.address || "", phone: h?.phone || "", rating: h?.rating ?? "" });
  const [err, setErr] = useState("");
  const up = (k: string, v: unknown) => setF((x) => ({ ...x, [k]: v }));
  const save = async () => {
    try {
      const body = { ...f, rating: f.rating === "" ? null : Number(f.rating), address: f.address || null, phone: f.phone || null };
      onSaved(await call<Hospital>(h ? `/api/admin/hospitals/${h.id}` : "/api/admin/hospitals", { method: h ? "PUT" : "POST", body: JSON.stringify(body) }));
    } catch (e) { setErr((e as Error).message); }
  };
  return (
    <Modal title={h ? `Edit ${h.name_roman}` : "Add a hospital"} onClose={onClose}
      footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn primary" onClick={save} disabled={f.name_roman.trim().length < 2}>{h ? "Save" : "Add hospital"}</button></>}>
      <div className="form-grid">
        <label className="field"><span>Name</span><input className="input" value={f.name_roman} onChange={(e) => up("name_roman", e.target.value)} placeholder="Shadman Care Hospital" /></label>
        <label className="field"><span>Name in Urdu</span><input className="input ur" dir="rtl" value={f.name_urdu} onChange={(e) => up("name_urdu", e.target.value)} /></label>
        <label className="field"><span>Area (sets the map location)</span><select className="input" value={f.area} onChange={(e) => up("area", e.target.value)}>{areas.map((a) => <option key={a.key} value={a.key}>{a.name}</option>)}</select></label>
        <label className="field"><span>Rating (0–5)</span><input className="input" type="number" min={0} max={5} step={0.1} value={f.rating as string | number} onChange={(e) => up("rating", e.target.value)} /></label>
        <label className="field full"><span>Address</span><input className="input" value={f.address} onChange={(e) => up("address", e.target.value)} placeholder="Blank = name, area, Lahore" /></label>
        <label className="field full"><span>Phone</span><input className="input" value={f.phone} onChange={(e) => up("phone", e.target.value)} /></label>
      </div>
      {!h && <p className="small muted" style={{ margin: 0 }}>Then add its doctors under <b>Doctors</b>. The assistant finds them through &ldquo;doctor near me&rdquo; search.</p>}
      {err && <div className="alert bad"><Ic.Alert />{err}</div>}
    </Modal>
  );
}

// ------------------------------------------------------------------------------------------- reminders
function RemindersView({ call, toast, onChange }: { call: Call; toast: Toast; onChange: () => void }) {
  const [rem, setRem] = useState<Reminders | null>(null);
  const [busy, setBusy] = useState(false);
  const [resetAsk, setResetAsk] = useState(false);
  const load = useCallback(() => call<Reminders>("/api/admin/reminders?limit=50").then(setRem).catch(() => {}), [call]);
  useEffect(() => { load(); }, [load]);
  const run = async () => {
    setBusy(true);
    try { const r = await call<{ sent: unknown[] }>("/api/admin/reminders/run", { method: "POST" }); toast(r.sent.length ? `${r.sent.length} reminder(s) sent` : "No reminders were due"); load(); }
    catch (e) { toast((e as Error).message); } finally { setBusy(false); }
  };
  const reset = async () => {
    try { await call("/api/admin/reset-db", { method: "POST" }); toast("Demo database rebuilt"); setResetAsk(false); load(); onChange(); } catch (e) { toast((e as Error).message); }
  };
  return (
    <>
      <div className="stats" style={{ gridTemplateColumns: "repeat(3, 1fr)" }}>
        <Stat icon={Ic.Bell} tone="brand" v={rem?.provider || "…"} l="SMS provider" />
        <Stat icon={Ic.Clock} tone="warn" v={rem?.due_now.length ?? "…"} l="Due right now" />
        <Stat icon={Ic.CheckCircle} tone="ok" v={rem?.log.length ?? "…"} l="Recent log entries" />
      </div>
      <div className="card">
        <div className="card-h"><h3 className="grow">Reminder log</h3><button className="btn sm primary" onClick={run} disabled={busy}><Ic.Send />Send due reminders now</button></div>
        {!rem || rem.log.length === 0 ? <div className="empty-state"><Ic.Bell /><div>No reminders sent yet.</div></div> : (
          <div className="table-wrap"><table className="t">
            <thead><tr><th>Booking</th><th>Kind</th><th>Channel</th><th>Status</th><th>Message</th><th>Sent</th></tr></thead>
            <tbody>{rem.log.map((r, i) => (
              <tr key={i}><td className="ref">{r.ref}</td><td>{r.kind}</td><td>{r.channel}</td><td><span className={`pill ${r.status === "sent" ? "ok" : "bad"}`}>{r.status}</span></td><td dir="auto" className="small" style={{ maxWidth: 360 }}>{r.message}</td><td className="small muted">{r.created_at?.slice(0, 16).replace("T", " ")}</td></tr>
            ))}</tbody>
          </table></div>
        )}
      </div>
      <div className="card">
        <div className="card-b row wrap">
          <div className="grow"><b>Reset demo data</b><div className="small muted">Rebuild hospitals, doctors, hours and the six seed bookings (MB-1042, MB-7781, …). Chat bookings are removed.</div></div>
          <button className="btn danger" onClick={() => setResetAsk(true)}><Ic.Refresh />Reset database</button>
        </div>
      </div>
      {resetAsk && (
        <Modal title="Reset the demo database?" onClose={() => setResetAsk(false)} footer={<><button className="btn" onClick={() => setResetAsk(false)}>Cancel</button><button className="btn primary" style={{ background: "var(--bad)", borderColor: "var(--bad)" }} onClick={reset}>Reset</button></>}>
          <p style={{ margin: 0 }}>All bookings made in the demo, new doctors, hours, days off and changed passwords will be lost.</p>
        </Modal>
      )}
    </>
  );
}
