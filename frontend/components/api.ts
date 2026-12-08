// Fetch helpers shared by the three pages. Staff pages keep their login token in localStorage.
export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

export async function api<T>(path: string, init?: RequestInit, token?: string | null): Promise<T> {
  const headers: Record<string, string> = { ...((init?.headers as Record<string, string>) || {}) };
  if (init?.body && typeof init.body === "string") headers["Content-Type"] = "application/json";
  if (token) headers["Authorization"] = `Bearer ${token}`;
  const r = await fetch(path, { ...init, headers });
  if (!r.ok) {
    let detail = `${r.status}`;
    try {
      const j = await r.json();
      detail = typeof j.detail === "string" ? j.detail : Array.isArray(j.detail) ? j.detail.map((d: { msg: string }) => d.msg).join("; ") : detail;
    } catch { /* not json */ }
    throw new ApiError(r.status, detail);
  }
  return r.json();
}

export type Session = { token: string; role: "admin" | "doctor"; username: string; doctor_id?: number | null };

export function loadSession(role: Session["role"]): Session | null {
  try {
    const s = JSON.parse(localStorage.getItem(`medbook-${role}`) || "null") as Session | null;
    return s && s.role === role ? s : null;
  } catch { return null; }
}

export function saveSession(s: Session | null, role: Session["role"]) {
  try {
    if (s) localStorage.setItem(`medbook-${role}`, JSON.stringify(s));
    else localStorage.removeItem(`medbook-${role}`);
  } catch { /* private mode */ }
}

export const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
export const WEEKDAYS_LONG = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

export function addDays(day: string, n: number) {
  const d = new Date(day + "T12:00:00");
  d.setDate(d.getDate() + n);
  return d.toISOString().slice(0, 10);
}

export function niceDate(day: string, opts: Intl.DateTimeFormatOptions = { weekday: "short", day: "numeric", month: "short" }) {
  return new Date(day + "T12:00:00").toLocaleDateString("en-GB", opts);
}

/** JS getDay() is Sun=0; the backend uses Mon=0. */
export function weekdayIdx(day: string) {
  return (new Date(day + "T12:00:00").getDay() + 6) % 7;
}

export function minToHHMM(m: number) {
  return `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;
}

export function hhmmToMin(s: string) {
  const [h, m] = s.split(":").map(Number);
  return h * 60 + (m || 0);
}

export const STATUS_LABEL: Record<string, string> = {
  booked: "Booked", cancelled: "Cancelled", completed: "Visit done", no_show: "No-show",
};

export function initials(name: string) {
  return name.replace(/^Dr\.?\s*/i, "").split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]?.toUpperCase()).join("");
}
