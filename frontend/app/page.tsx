"use client";
// Patient chat: code-switched (Urdu script / Roman Urdu / English) booking assistant, voice in and out,
// and an "Under the hood" drawer for the FYP demo (XLM-R output, Claude tool calls, guards, state).
import Link from "next/link";
import { Fragment, useCallback, useEffect, useRef, useState } from "react";
import { api } from "../components/api";
import * as Ic from "../components/icons";

type Slot = { label: string; value: string };
type NLU = {
  intent: string; intent_conf: number; department?: string; department_conf?: number;
  slots: Slot[]; rules: Record<string, unknown>; engine: string; ms: number;
};
type ToolCall = { name: string; input: Record<string, unknown>; output: unknown; error?: boolean };
type ChatResponse = {
  session_id: string; reply: string; nlu: NLU; state: Record<string, unknown>; trace: string[];
  tool_calls?: ToolCall[]; mode?: "llm"; transcript?: string; asr?: { model: string; audio_s: number; asr_ms: number };
};
type Appt = { ref: string; doctor: string; department: string; day: string; time: string; patient: string; phone: string; status: string; source: string };
type Done = { action: "book" | "cancel" | "reschedule"; ref: string; appt?: Appt };
type Msg = { who: "user" | "bot"; text: string; meta?: string; emergency?: boolean; voice?: boolean; done?: Done; ask?: boolean };
type Health = { nlu_engine: string; dm?: string; dm_error?: string | null; llm_model?: string | null; voice: boolean; tts?: boolean; whisper_model?: string; now: string };

const MAX_REC_S = 30;

const QUICK = [
  { c: "c1", icon: Ic.CalPlus, t: "Appointment book karein", s: "Kisi bhi doctor ke saath", msg: "salam, mujhe appointment book karni hai" },
  { c: "c3", icon: Ic.Stetho, t: "Symptoms batayein", s: "Sahi department tak pohanchein", msg: "mere bete ko 3 din se bukhar hai" },
  { c: "c4", icon: Ic.Pin, t: "Qareeb doctor", s: "Area ya location se", msg: "Johar Town ke qareeb achha dil ka doctor" },
  { c: "c5", icon: Ic.Repeat, t: "Reschedule", s: "Booking ka waqt badlein", msg: "MB-7781 ko agle somwar shift kar dein" },
  { c: "c2", icon: Ic.CalX, t: "Cancel booking", s: "MB number ke saath", msg: "MB-1042 cancel karni hai" },
  { c: "c6", icon: Ic.Info, t: "Fees aur timing", s: "Clinic ki maloomat", msg: "کلینک کی fee کتنی ہے؟" },
];

const EXAMPLES = [
  "kal skin specialist ko dikhana hai",
  "مجھے کل دل کے ڈاکٹر سے ملنا ہے",
  "Dr Kamran kab baithte hain?",
  "Defence Family Hospital mein kaun kaun se doctor hain?",
  "I need an ENT appointment on Friday evening",
  "abbu behosh ho gaye hain",
];

const isRtl = (t: string) => (t.match(/[؀-ۿ]/g) || []).length > (t.match(/[A-Za-z]/g) || []).length;

function summarizeTool(c: ToolCall): string {
  const o = c.output as Record<string, unknown> | null;
  if (!o || typeof o !== "object") return String(o);
  if (typeof o.error === "string") return o.error;
  if (Array.isArray(o.slots)) return `${o.slots.length} slot(s): ` +
    (o.slots as { slot_id: string; day: string; time: string }[]).map((s) => `${s.slot_id} ${s.day} ${s.time}`).join("; ");
  if (Array.isArray(o.appointments)) return `${o.appointments.length} booking(s)`;
  if (Array.isArray(o.doctors)) return `${o.doctors.length} doctor(s)`;
  if (typeof o.ref === "string") return `ok, ${o.ref}`;
  if (o.ok) return "ok";
  return JSON.stringify(o).slice(0, 120);
}

function DoneCard({ d }: { d: Done }) {
  const title = { book: "Appointment confirmed", cancel: "Appointment cancelled", reschedule: "Appointment moved" }[d.action];
  return (
    <div className={`confirm-card ${d.action === "cancel" ? "cancel" : ""}`}>
      <div className="hd">{d.action === "cancel" ? <Ic.CalX /> : <Ic.CheckCircle />}{title}</div>
      <div className="ref">{d.ref}</div>
      {d.appt && d.action !== "cancel" && (
        <dl>
          <dt>Doctor</dt><dd>{d.appt.doctor}</dd>
          <dt>Date</dt><dd>{new Date(d.appt.day + "T12:00:00").toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" })}</dd>
          <dt>Time</dt><dd>{d.appt.time}</dd>
          <dt>Patient</dt><dd>{d.appt.patient}</dd>
        </dl>
      )}
      <div className="tiny muted" style={{ marginTop: 8 }}>Yeh number sambhal kar rakhein: cancel ya reschedule ke liye zaroori hai.</div>
    </div>
  );
}

export default function Home() {
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [sid, setSid] = useState<string | null>(null);
  const [last, setLast] = useState<ChatResponse | null>(null);
  const [drawer, setDrawer] = useState(false);
  const [tab, setTab] = useState<"nlu" | "appts">("nlu");
  const [appts, setAppts] = useState<Appt[]>([]);
  const [seen, setSeen] = useState<Set<string>>(new Set());
  const [health, setHealth] = useState<Health | null>(null);
  const [rec, setRec] = useState<MediaRecorder | null>(null);
  const [recS, setRecS] = useState(0);
  const [speakReplies, setSpeakReplies] = useState(true);
  const [playing, setPlaying] = useState<number | null>(null);
  const [loc, setLoc] = useState<{ lat: number; lon: number } | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const stopAudio = () => { audioRef.current?.pause(); audioRef.current = null; setPlaying(null); };

  const speak = useCallback(async (t: string, idx: number) => {
    stopAudio();
    try {
      const r = await fetch("/api/tts", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: t }) });
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || `${r.status}`);
      const url = URL.createObjectURL(await r.blob());
      const a = new Audio(url);
      audioRef.current = a;
      setPlaying(idx);
      a.onended = () => { URL.revokeObjectURL(url); setPlaying((p) => (p === idx ? null : p)); };
      await a.play();
    } catch (e) {
      setPlaying(null);
      setErr(`Speech: ${(e as Error).message}`);
    }
  }, []);

  const loadAppts = useCallback(async () => {
    try { const a = await api<Appt[]>("/api/appointments"); setAppts(a); return a; } catch { return [] as Appt[]; }
  }, []);

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>;
    const ping = () => api<Health>("/api/health")
      .then((h) => { setHealth(h); setErr(h.dm_error ? `Chat abhi band hai: ${h.dm_error}` : ""); })
      .catch(() => { setErr("Server se raabta nahi ho raha. Backend chalayein: uvicorn main:app --port 8000"); timer = setTimeout(ping, 3000); });
    ping();
    api<Appt[]>("/api/appointments").then((a) => { setAppts(a); setSeen(new Set(a.map((x) => x.ref))); }).catch(() => {});
    return () => clearTimeout(timer);
  }, []);

  useEffect(() => {
    const t = setTimeout(() => box.current?.scrollTo({ top: box.current.scrollHeight, behavior: "smooth" }), 60);
    return () => clearTimeout(t);
  }, [msgs, busy]);

  const handle = async (r: ChatResponse, voice = false) => {
    setSid(r.session_id);
    setLast(r);
    const n = r.nlu;
    const conf = (r.tool_calls || []).find((c) => c.name === "confirm_pending" && !c.error && (c.output as { ok?: boolean })?.ok);
    let done: Done | undefined;
    const fresh = await loadAppts();
    if (conf) {
      const ref = (conf.output as { ref: string }).ref;
      const pend = (last?.state?.pending as { action?: Done["action"] } | null) || null;
      const action: Done["action"] = pend?.action || (fresh.find((a) => a.ref === ref)?.status === "cancelled" ? "cancel" : "book");
      done = { action, ref, appt: fresh.find((a) => a.ref === ref) };
    }
    const asking = (r.state as { awaiting?: string })?.awaiting === "confirm";
    let botIdx = 0;
    setMsgs((m) => {
      const out: Msg[] = m.map((x) => ({ ...x, ask: false }));
      if (voice && r.transcript) {
        const a = r.asr;
        out.push({ who: "user", text: r.transcript, voice: true, meta: a ? `Voice · ${a.audio_s.toFixed(1)}s` : "Voice" });
      }
      out.push({ who: "bot", text: r.reply, emergency: n.intent === "emergency" || /1122/.test(r.reply), done, ask: asking,
        meta: `${n.intent.replace(/_/g, " ")}${n.department ? " · " + n.department.replace(/_/g, " ") : ""}` });
      botIdx = out.length - 1;
      return out;
    });
    if (voice && speakReplies && health?.tts && isRtl(r.reply)) setTimeout(() => speak(r.reply, botIdx), 0);
  };

  const send = async (t: string) => {
    const msg = t.trim();
    if (!msg || busy) return;
    setText("");
    setErr("");
    setMsgs((m) => [...m.map((x) => ({ ...x, ask: false })), { who: "user", text: msg }]);
    setBusy(true);
    try {
      await handle(await api<ChatResponse>("/api/chat", {
        method: "POST", body: JSON.stringify({ text: msg, session_id: sid, ...(loc ? { lat: loc.lat, lon: loc.lon } : {}) }),
      }));
    } catch (e) {
      setErr(`Masla: ${(e as Error).message}`);
    } finally {
      setBusy(false);
      inputRef.current?.focus();
    }
  };

  const reset = async () => {
    if (sid) await api("/api/reset", { method: "POST", body: JSON.stringify({ session_id: sid }) }).catch(() => {});
    stopAudio();
    setMsgs([]); setLast(null); setSid(null); setErr(""); setLoc(null);
  };

  useEffect(() => {
    if (!rec) return;
    const t0 = Date.now();
    setRecS(0);
    const id = setInterval(() => {
      const s = Math.floor((Date.now() - t0) / 1000);
      setRecS(s);
      if (s >= MAX_REC_S && rec.state === "recording") rec.stop();
    }, 250);
    return () => clearInterval(id);
  }, [rec]);

  const toggleRec = async () => {
    if (rec) { rec.stop(); return; }
    stopAudio();
    setErr("");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
      const mr = new MediaRecorder(stream);
      const chunks: Blob[] = [];
      const started = Date.now();
      mr.ondataavailable = (e) => chunks.push(e.data);
      mr.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        setRec(null);
        if (Date.now() - started < 600) { setErr("Thora lamba bolein: Mic dabayein, bolein, phir Stop."); return; }
        const fd = new FormData();
        const ext = mr.mimeType.includes("mp4") ? "m4a" : mr.mimeType.includes("ogg") ? "ogg" : "webm";
        fd.append("audio", new Blob(chunks, { type: mr.mimeType }), `voice.${ext}`);
        if (sid) fd.append("session_id", sid);
        setBusy(true);
        try { await handle(await api<ChatResponse>("/api/voice", { method: "POST", body: fd }), true); }
        catch (e) { setErr(`Voice: ${(e as Error).message}`); }
        finally { setBusy(false); }
      };
      mr.start();
      setRec(mr);
    } catch {
      setErr("Is browser mein microphone nahi mil raha.");
    }
  };

  const toggleLoc = () => {
    if (loc) { setLoc(null); return; }
    if (!navigator.geolocation) { setErr("Yeh browser location share nahi kar sakta."); return; }
    navigator.geolocation.getCurrentPosition(
      (p) => setLoc({ lat: p.coords.latitude, lon: p.coords.longitude }),
      (e) => setErr(`Location: ${e.message}`), { timeout: 10000 });
  };

  const n = last?.nlu;
  const st = last?.state as Record<string, unknown> | undefined;
  const online = health && health.dm === "llm";
  const lastLang = (st?.lang as string) || "roman";

  return (
    <div className="chat-page">
      <header className="topbar">
        <Link href="/" className="brand">
          <span className="logo"><Ic.Cross /></span>
          <span><b>MedBook</b><small>Appointment assistant · Lahore</small></span>
        </Link>
        <span className={`pill ${online ? "ok" : health ? "warn" : ""} hide-sm`}>
          <span className="dot" />{online ? "Assistant online" : health ? "Assistant off" : "Connecting…"}
        </span>
        <nav className="topnav">
          <a href="/" className="on"><Ic.Chat width={16} height={16} style={{ verticalAlign: -3 }} /> <span>Chat</span></a>
          <Link href="/doctor"><Ic.Stetho width={16} height={16} style={{ verticalAlign: -3 }} /> <span>Doctors</span></Link>
          <Link href="/admin"><Ic.Shield width={16} height={16} style={{ verticalAlign: -3 }} /> <span>Admin</span></Link>
        </nav>
        <button className={`btn icon sm ${drawer ? "on" : "ghost"}`} title="Under the hood (NLU, tool calls)" aria-label="Under the hood" onClick={() => setDrawer((d) => !d)}><Ic.Bug /></button>
        <button className="btn sm" onClick={reset} title="Start a new chat"><Ic.Refresh /><span className="hide-sm">New chat</span></button>
      </header>

      <div className="chat-layout">
        <main className="chat-main">
          <div className="chat-scroll" ref={box}>
            <div className="chat-inner">
              <div className="sos" role="note">
                <Ic.Alert />
                <span><b>Emergency?</b> Seene mein dard, saans ki takleef ya behoshi ho to foran <b>1122</b> par call karein.</span>
              </div>

              {msgs.length === 0 && (
                <section className="welcome">
                  <div className="avatar-lg"><Ic.Stetho /></div>
                  <h1>Assalam o Alaikum!</h1>
                  <div className="ur">میں آپ کی اپائنٹمنٹ میں مدد کر سکتا ہوں</div>
                  <p>Urdu, Roman Urdu ya English mein likhein ya bolein. Appointment book, cancel ya reschedule karein, ya apni takleef batayein aur hum sahi doctor tak pohancha denge.</p>
                  <div className="langs">
                    <span className="pill brand"><Ic.Globe width={13} height={13} />Roman Urdu</span>
                    <span className="pill brand" style={{ fontFamily: "var(--urdu)", lineHeight: 1, paddingBottom: 4 }}>اردو</span>
                    <span className="pill brand">English</span>
                    {health?.voice && <span className="pill info"><Ic.Mic width={13} height={13} />Voice</span>}
                  </div>
                  <div className="quick">
                    {QUICK.map((q) => (
                      <button key={q.t} className={`qa ${q.c}`} onClick={() => send(q.msg)} disabled={busy || !online}>
                        <span className="ic"><q.icon /></span>
                        <b>{q.t}</b>
                        <span>{q.s}</span>
                      </button>
                    ))}
                  </div>
                </section>
              )}

              {msgs.map((m, i) => (
                <Fragment key={i}>
                  <div className={`msg-row ${m.who}${m.emergency ? " emergency" : ""}`}>
                    {m.who === "bot" && <span className="bot-av"><Ic.Cross /></span>}
                    <div className="bubble-wrap">
                      <div className="bubble" dir={isRtl(m.text) ? "rtl" : "ltr"}>{m.text}</div>
                      {m.done && <DoneCard d={m.done} />}
                      <div className="msg-meta">
                        {m.voice && <><Ic.Mic />{m.meta}</>}
                        {m.who === "bot" && m.meta && drawer && <span>{m.meta}</span>}
                        {m.who === "bot" && health?.tts && isRtl(m.text) && (
                          <button type="button" onClick={() => (playing === i ? stopAudio() : speak(m.text, i))}>
                            {playing === i ? <><Ic.Stop />Stop</> : <><Ic.Speaker />Sunein</>}
                          </button>
                        )}
                      </div>
                    </div>
                  </div>
                  {m.ask && !busy && (
                    <div className="suggest">
                      <button className="btn primary" onClick={() => send(lastLang === "urdu" ? "جی ہاں، ٹھیک ہے" : "Haan ji, confirm")}><Ic.Check />{lastLang === "urdu" ? "جی ہاں" : "Haan, confirm"}</button>
                      <button className="btn" onClick={() => send(lastLang === "urdu" ? "نہیں" : "Nahi, kuch badalna hai")}><Ic.X />{lastLang === "urdu" ? "نہیں" : "Nahi"}</button>
                    </div>
                  )}
                </Fragment>
              ))}
              {rec && (
                <div className="msg-row user"><div className="bubble-wrap"><div className="bubble"><Ic.Mic width={15} height={15} style={{ verticalAlign: -2 }} /> Sun raha hoon… {recS}s</div></div></div>
              )}
              {busy && !rec && (
                <div className="msg-row bot"><span className="bot-av"><Ic.Cross /></span><div className="bubble typing" aria-label="typing"><i /><i /><i /></div></div>
              )}
            </div>
          </div>

          <div className="composer-wrap">
            <div className="composer-inner">
              {err && <div className="alert bad err-line"><Ic.Alert />{err}</div>}
              {msgs.length > 0 && (
                <div className="chips">
                  {EXAMPLES.map((e) => <button key={e} className="chip" dir={isRtl(e) ? "rtl" : "ltr"} onClick={() => send(e)} disabled={busy}>{e}</button>)}
                </div>
              )}
              <form className="composer" onSubmit={(e) => { e.preventDefault(); send(text); }}>
                <button type="button" className={`btn icon ${loc ? "on" : "ghost"}`} onClick={toggleLoc}
                  title={loc ? "Location shared (click to stop)" : "Share location to find doctors near you"} aria-label="Location"><Ic.Pin /></button>
                {rec ? (
                  <div className="rec-bar"><span className="wave">{Array.from({ length: 8 }).map((_, k) => <i key={k} />)}</span>Recording {recS}s / {MAX_REC_S}s</div>
                ) : (
                  <input ref={inputRef} value={text} onChange={(e) => setText(e.target.value)} dir={isRtl(text) ? "rtl" : "ltr"}
                    placeholder="Apna message likhein… / یہاں لکھیں…" autoFocus aria-label="Message" />
                )}
                <button type="button" className={`btn icon ${rec ? "rec" : "ghost"}`} onClick={toggleRec}
                  disabled={!health?.voice || (busy && !rec)}
                  title={health?.voice ? (rec ? "Stop and send" : "Voice message (Urdu)") : "Voice is off on the server"} aria-label="Voice">
                  {rec ? <Ic.Stop /> : <Ic.Mic />}
                </button>
                {!rec && <button className="btn primary send" disabled={busy || !text.trim()} aria-label="Send"><Ic.Send /></button>}
              </form>
              <div className="composer-foot">
                <span>{loc ? "📍 Location shared for nearby doctors" : "Fees, doctors and slots come from the clinic database."}</span>
                {health?.tts && (
                  <label className="row hide-sm" style={{ gap: 6, cursor: "pointer" }}>
                    <input type="checkbox" checked={speakReplies} onChange={(e) => { setSpeakReplies(e.target.checked); if (!e.target.checked) stopAudio(); }} />
                    Voice replies
                  </label>
                )}
              </div>
            </div>
          </div>
        </main>

        {drawer && (
          <aside className="drawer">
            <div className="drawer-h">
              <h3>Under the hood</h3>
              <div className="tabs">
                <button className={tab === "nlu" ? "on" : ""} onClick={() => setTab("nlu")}>This turn</button>
                <button className={tab === "appts" ? "on" : ""} onClick={() => { setTab("appts"); loadAppts(); }}>Bookings ({appts.filter((a) => a.status === "booked").length})</button>
              </div>
              <button className="btn ghost icon sm" onClick={() => setDrawer(false)} aria-label="Close"><Ic.X /></button>
            </div>
            <div className="drawer-b">
              {health && (
                <div className="row wrap" style={{ gap: 6, marginBottom: 14 }}>
                  <span className="pill">NLU: {health.nlu_engine}</span>
                  <span className={`pill ${online ? "ok" : "warn"}`}>Agent: {online ? health.llm_model : "no API key"}</span>
                  <span className={`pill ${health.voice ? "ok" : ""}`}>Voice {health.voice ? "on" : "off"}</span>
                </div>
              )}
              {tab === "nlu" ? (!n ? <p className="muted">Send a message to see what XLM-R understood and which tools the Claude agent called.</p> : (
                <>
                  <h4>XLM-R hint ({n.engine}, {n.ms} ms)</h4>
                  <div className="kv">
                    <span>intent</span>
                    <span>{n.intent} · {Math.round(n.intent_conf * 100)}%<div className="bar"><i style={{ width: `${n.intent_conf * 100}%` }} /></div></span>
                    {n.department && (<><span>department</span><span>{n.department} · {Math.round((n.department_conf || 0) * 100)}%<div className="bar"><i style={{ width: `${(n.department_conf || 0) * 100}%` }} /></div></span></>)}
                    <span>slots</span>
                    <span>{n.slots.length === 0 ? "none" : n.slots.map((s, i) => <span key={i} className="slot" dir="auto"><b>{s.label}</b>{s.value}</span>)}</span>
                    {Object.keys(n.rules).length > 0 && (<><span>rules</span><span>{JSON.stringify(n.rules)}</span></>)}
                  </div>
                  {last.tool_calls && last.tool_calls.length > 0 && (<>
                    <h4>Claude tool calls</h4>
                    <ol className="trace">{last.tool_calls.map((c, i) => (
                      <li key={i} dir="auto" title={JSON.stringify(c.output, null, 1)}>
                        <b>{c.name}</b>({JSON.stringify(c.input)}){c.error ? " ✗ " : " → "}{summarizeTool(c)}
                      </li>))}</ol>
                  </>)}
                  <h4>Guards and decisions</h4>
                  {last.trace.length ? <ol className="trace">{last.trace.map((t, i) => <li key={i} dir="auto">{t}</li>)}</ol> : <p className="muted">No decisions this turn.</p>}
                  <h4>Dialogue state</h4>
                  <div className="kv">
                    {st && Object.entries(st).filter(([, v]) => v !== null && v !== "" && !(typeof v === "object" && Object.keys(v as object).length === 0) && v !== 0)
                      .map(([k, v]) => <Fragment key={k}><span>{k}</span><span dir="auto">{typeof v === "object" ? JSON.stringify(v) : String(v)}</span></Fragment>)}
                  </div>
                </>
              )) : (
                <>
                  <table className="mini-table">
                    <thead><tr><th>Ref</th><th>When</th><th>Doctor</th><th>Patient</th></tr></thead>
                    <tbody>
                      {appts.map((a) => (
                        <tr key={a.ref} className={`${a.status}${seen.has(a.ref) ? "" : " new"}`}>
                          <td className="ref">{a.ref}</td><td>{a.day}<br />{a.time}</td><td>{a.doctor}</td><td dir="auto">{a.patient}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  <p className="muted tiny">Green = booked in this demo. Struck through = cancelled. Phones are masked here; staff see them in the admin page.</p>
                </>
              )}
            </div>
          </aside>
        )}
      </div>
    </div>
  );
}
