"""LLM dialogue manager: an LLM runs the conversation, calling the clinic database through tools.

Pipeline for every user message
    1. XLM-R (nlu.py) parses the message: intent, department, slots. This always runs, but it is a HINT,
       never a gate: the LLM always receives the patient's own words, so an XLM-R mistake cannot stop the
       real question from reaching it. XLM-R decides something in code on its own only at or above
       guards.XLMR_OVERRIDE_CONF (0.90). Turns where XLM-R and the LLM disagree are logged (see below).
    2. Safety layer: an emergency keyword (or XLM-R's emergency intent) puts the fixed Rescue 1122 advice
       at the top of the reply, in code. It adds an alert; it does not block: the LLM still reads the
       message, is told the advice was shown, and must not book if it is a real emergency.
       The LLM makes its OWN emergency check on every message too: its JSON answer has an "emergency" flag.
       When it says true, the code adds the same fixed 1122 advice (if not already shown), drops any pending
       booking and ends the task, even if no keyword matched. Keywords stay as an extra safety net: a keyword
       hit keeps its alert even if the LLM says false. Keyword/XLM-R vs LLM emergency mismatches are logged.
    Scope: the bot only answers health and clinic questions. The LLM sets "off_topic": true for anything else
    (general chat, coding, homework, politics, ...) and the code then replaces its reply with a fixed, polite
    refusal in the patient's script (replies.R["off_topic"]), keeping any booking in progress where it was.
    3. The LLM gets the message plus the XLM-R output (as hints) and talks to the user. It reads and
       writes the schedule only through the tools below, which call clinic_db.Clinic. Besides MedBook
       Clinic it can search a directory of other Lahore hospitals by distance (find_nearby_doctors) and
       list one hospital's doctors with their free times (hospital_doctors); see directory.py.
    4. Guards in code (the LLM cannot talk its way past them):
         - Slots: a booking can only use a slot_id that search_slots returned in this chat and that is
           still free in the database. The LLM never types a doctor/day/time to book.
         - Confirmation: book / cancel / reschedule happen in two steps. propose_* checks the request
           and the system shows the user a fixed summary; confirm_pending writes it only if the
           user's very next message is a "yes" (checked in code by guards.YES_RE / NO_RE plus the
           XLM-R "confirm" intent).
         - Booking numbers: any MB-xxxx in the LLM's reply that is not in the database is removed.
         - The database keeps its own guards (row lock + UNIQUE index on doctor/day/time).

XLM-R vs LLM disagreements
    On a turn that starts a new request, the task the LLM settles on (book/cancel/...) is compared with
    XLM-R's intent, and the department the LLM searched with XLM-R's department. A mismatch goes into the
    trace and one JSON line per case into MEDBOOK_DISAGREEMENT_LOG (default backend/data/xlmr_llm_disagreements.jsonl),
    so the cases where XLM-R would have been wrong as a gate can be counted for the report.

This is the only dialogue manager (main.py, chat_cli.py, simulate.py). There is no rule-based fallback:
without a key, make_dialogue_manager raises LLMNotConfigured and the API answers 503 with setup steps.

Settings (backend/.env, loaded by local_env.py)
    ANTHROPIC_API_KEY=sk-ant-...   required
    MEDBOOK_LLM_MODEL=claude-haiku-5-5 (default)   MEDBOOK_LLM_EFFORT=low (default)
    Optional, not used by default: MEDBOOK_LLM_PROVIDER=openai for an OpenAI-compatible server
    (Gemini, Groq, local Ollama) with MEDBOOK_LLM_BASE_URL, MEDBOOK_LLM_MODEL, MEDBOOK_LLM_API_KEY.
"""
import json
import os
import re
import time
from dataclasses import dataclass, field
from datetime import date, timedelta

from clinic_db import normalize_phone, normalize_ref, now_pkt, valid_phone
import directory
from directory import MAIN_HOSPITAL_ID
from guards import (CONFUSED_RE, DONT_KNOW_RE, NO_RE, ROUTE_CONF_MIN, STOP_RE, XLMR_OVERRIDE_CONF, YES_RE,
                    looks_like_name)
from nlu import ROUTING_INTENTS
from normalize import parse_date, parse_time
from replies import CLINIC_FACTS, R, STATUS, WEEKDAY_NAMES, detect_lang, fmt_date, fmt_days, fmt_time, say
from routing import keyword_department, route
from sessions import make_store

DEFAULT_MODEL = "claude-haiku-5-5"
MAX_TOOL_ROUNDS = 8          # LLM calls per user message, at most
MAX_OFFERS = 4
SEARCH_DAYS = 14
YES_CONF_MIN = XLMR_OVERRIDE_CONF   # XLM-R "confirm" counts as a yes on its own only when very sure
NEARBY_MAX = 5               # doctors returned by find_nearby_doctors
NEARBY_DAYS = 7              # "next free slot" looks this many days ahead
HOSPITAL_SLOTS_PER_DOCTOR = 3
MAX_RADIUS_KM = 50
HERE_DIR = os.path.dirname(os.path.abspath(__file__))
# XLM-R intent -> the LLM tasks that agree with it (for the disagreement log)
INTENT_TASKS = {"book_appointment": {"book"}, "describe_symptom": {"book", "info"},
                "doctor_availability": {"book", "info"}, "cancel_appointment": {"cancel"},
                "reschedule_appointment": {"reschedule"}, "check_appointment": {"check"}, "clinic_info": {"info"}}
DEPT_TOOLS = ("search_slots", "list_doctors", "find_nearby_doctors", "hospital_doctors")
STUCK_ESCAPE_AFTER = 2       # failed answers to the same question before the way out is offered
REF_IN_TEXT_RE = re.compile(r"\bMB-?\d{4}\b", re.I)
TASKS = ["none", "book", "cancel", "reschedule", "check", "info"]
AWAITING = ["none", "DEPARTMENT", "DATE", "TIME", "PATIENT_NAME", "PHONE", "APPOINTMENT_ID",
            "slot_choice", "confirm", "task_for_ref", "other"]

# ============================================================================ prompt + tools

SYSTEM_PROMPT = """You are MedBook, the appointment assistant of MedBook Clinic in Lahore, Pakistan.
Patients write in Roman Urdu, Urdu script, English, or a mix. You book, cancel, reschedule and check
appointments, route a described symptom to the right department, and answer questions about the clinic.

How to work
- Every user message comes with a <context> block: the current date and time, the reply language, the
  output of the clinic's own NLU model (XLM-R: intent, department, slots, with dates already resolved),
  and any pending action. XLM-R is only a hint and it can be wrong. Always read the user's own words
  first and decide from them; use XLM-R to fill gaps (resolved dates, phone numbers). When the context
  marks XLM-R as "low confidence", rely on the words alone.
- Use tools for every fact about doctors, slots, bookings, fees and timings. Never make up a doctor,
  a time, a fee or a booking number (MB-xxxx).
- Booking needs: a department or doctor, a day, a time preference, the patient's name and an 11-digit
  Pakistani mobile number (03xxxxxxxxx). Ask for what is missing, one or two things at a time. Age and
  the reason for the visit are optional.
- Call search_slots to find free slots. Offer at most 3 or 4, numbered, so the user can answer "1" or
  "doosra wala". Only slots that search_slots returned can be booked, by their slot_id.
- Writing to the schedule is two steps. First call propose_booking / propose_cancel / propose_reschedule.
  The system then shows the user a summary and asks for a yes. Only when the user's NEXT message agrees
  ("ji", "haan", "ok", "جی ہاں") call confirm_pending. If they say no or change something, do not
  confirm; ask what to change, search again if needed, and propose again.
- After confirm_pending succeeds, tell the user the booking number from the tool result.
- Cancel / reschedule / check: get the booking number (MB-xxxx) or the phone number used to book, then
  find_appointment. Reschedule keeps the department; search slots for the new day and time.

Doctors near the patient and other hospitals
- MedBook Clinic (Gulberg) is the default: search_slots and list_doctors show its doctors unless you give
  a hospital_id. Other Lahore hospitals are in the directory, found only through tools.
- When the patient wants a doctor near them ("nazdeek", "qareeb", "ghar ke paas", "near me") or asks which
  hospital is close: you need their area of Lahore (e.g. Johar Town, DHA, Model Town) and how far they can
  travel. Ask for whichever is missing, in one question, e.g. "Aap kis area mein hain, aur kitne km tak
  ja sakte hain (3, 5 ya 10 km)?". Never assume a radius. Then call find_nearby_doctors.
- Suggest the first (recommended) doctor first: name, hospital, distance, rating and next free time. Then
  mention one or two others in a line. If nobody is inside the radius, say so and offer the nearest ones
  outside it or a bigger radius.
- When the patient names a hospital, call hospital_doctors and show its doctors for their need (all of
  them if no department is known) with their days and free times.
- The slot_ids these tools return can be booked like any other (propose_booking).

Routing a symptom (when the user describes a problem instead of naming a department)
- Use the routing hint in the context. A child of 12 or under goes to pediatrics. Gynecology is only for
  women. When unsure, use general_physician; never guess a specialist.
- Do not diagnose or suggest medicines. For medical advice say a doctor will help at the visit.

Scope: health and the clinic only
- You only help with health and medical care: appointments, symptoms and which doctor or department to see,
  doctors and hospitals, clinic timings, fees and location, emergencies, and simple questions about a
  visit (what to bring, fasting before a test). Greetings, thanks, goodbye and answers to your own
  questions (a name, a phone number, "haan", "2") are in scope. So is a confused patient.
- Anything else is off topic: general knowledge, news, politics, religion debates, sports, coding or
  computers, homework or essays, jokes and stories, shopping, money, travel, writing messages unrelated
  to health, questions about yourself beyond being the clinic assistant. Set "off_topic": true and keep
  the reply short; the system replaces it with a fixed polite refusal. Do not answer the off-topic part
  even partly. If a message mixes both, set "off_topic": false and answer only the health part.

When the patient is stuck (the context says so)
- "user cannot answer X" ("nahi pata", "pata nahi", "yaad nahi"): never take those words as the answer.
  For the patient's name or phone, say plainly that you cannot book without it and why (the booking and
  the doctor's list carry the name; confirmation and reminder go to the phone), and give an example.
  For a day or time, search the nearest free slots with any time. For a department, use general_physician.
  For a booking number, ask for the phone number used to book.
- "user seems confused" ("kya hua", "samjha nahi", "kya matlab"): it is not out of scope. Explain in one or
  two sentences what you are doing, what is already chosen, and what you need now.
- "offer a way out": also say they can write "rehne do" to stop, or call the clinic (clinic_info phone).
- "user wants to stop" ("rehne do", "chhoro", "shuru se"): drop the task, nothing is saved, ask if they
  need anything else.
- Never send the same question in the same words twice in a row; explain or rephrase instead.

Safety
- Check EVERY message yourself for a medical emergency happening now, in any language or spelling, even if
  the context shows no emergency word: unconscious or fainted and not waking, not breathing or choking,
  heavy bleeding, chest pain with sweating or spreading to the arm, stroke signs (face drooping, one side
  weak, speech slurred), seizure, poisoning or overdose, severe burn, serious accident or head injury,
  a baby or child very drowsy or not feeding with high fever, heavy bleeding in pregnancy, suicide or
  self-harm talk. Then set "emergency": true, tell them to call 1122 or go to the nearest emergency
  department right away, and do not book or propose anything. The system adds the fixed 1122 advice.
- Set "emergency": false for things that are not urgent now: an old event ("pichle saal heart attack hua
  tha"), a routine check-up, mild or long-standing complaints.
- When the context says the 1122 advice was already shown, do not repeat it word for word. If it is a
  real emergency now, only urge them to go or call right away. If the words show it is not urgent (an old
  event, a follow-up visit), you may help with what they asked.

Language and style
- Reply in the language given in the context: "urdu" means Urdu script; "roman" means Roman Urdu with
  English words mixed in the way Pakistani patients write. Short, warm, clear sentences. No markdown.
- Use the doctor names and the formatted day/time that the tools return for that language.

Output
- When you are done with tools for this message, answer with JSON only:
  {"reply": "<what to say to the user>", "task": one of none|book|cancel|reschedule|check|info,
   "awaiting": what you are waiting for: none|DEPARTMENT|DATE|TIME|PATIENT_NAME|PHONE|APPOINTMENT_ID|
   slot_choice|confirm|task_for_ref|other,
   "emergency": true only if your own judgement is that this message describes an emergency now,
   "off_topic": true only if the message is not about health, medical care or the clinic}
  Use task "none" and awaiting "none" when nothing is in progress (for example after a booking is done)."""

DEPT_KEYS = ["general_physician", "cardiology", "dermatology", "ent", "gastroenterology", "orthopedics",
             "gynecology", "pediatrics"]

TOOLS = [
    {"name": "search_slots",
     "description": "Free appointment slots, from the clinic database. Give a department or a doctor_id, and a "
                    "date range. Optionally a time window (24h HH:MM). Returns up to 4 slots spread over "
                    "days/doctors, each with a slot_id, and notes (e.g. doctor not on duty that day). If nothing "
                    "is free in the range it looks up to 14 days further and says so. A department search covers "
                    "MedBook Clinic unless hospital_id is given; a doctor_id works for any hospital.",
     "input_schema": {"type": "object", "properties": {
         "department": {"type": "string", "enum": DEPT_KEYS},
         "doctor_id": {"type": "integer"},
         "hospital_id": {"type": "integer", "description": "another hospital, from find_nearby_doctors or "
                                                           "hospital_doctors; default MedBook Clinic (1)"},
         "date_from": {"type": "string", "description": "YYYY-MM-DD"},
         "date_to": {"type": "string", "description": "YYYY-MM-DD, inclusive; defaults to date_from"},
         "time_from": {"type": "string", "description": "HH:MM, 24h"},
         "time_to": {"type": "string", "description": "HH:MM, 24h"}},
         "required": ["date_from"]}},
    {"name": "list_doctors",
     "description": "Doctors of MedBook Clinic (all, or one department) with id, names, duty days, hours and fee. "
                    "Give hospital_id for another hospital.",
     "input_schema": {"type": "object", "properties": {
         "department": {"type": "string", "enum": DEPT_KEYS},
         "hospital_id": {"type": "integer"}}}},
    {"name": "find_nearby_doctors",
     "description": "Doctors in hospitals within radius_km of the patient, best first: ranked by rating minus "
                    "0.1 per km, doctors with a free slot in the next 7 days before those without. Each has "
                    "hospital, distance_km, rating, experience, fee, duty days and next_free (with a slot_id that "
                    "can be booked). Give the patient's area of Lahore as they wrote it (or lat/lon if the context "
                    "has a shared location) and the radius they chose. Without a department it returns the "
                    "hospitals in the radius and their best doctors. If nobody is inside the radius, it returns "
                    "the nearest ones outside it.",
     "input_schema": {"type": "object", "properties": {
         "area": {"type": "string", "description": "patient's area, e.g. 'Johar Town', 'DHA', 'ماڈل ٹاؤن'"},
         "lat": {"type": "number"}, "lon": {"type": "number"},
         "radius_km": {"type": "number", "description": "how far the patient can travel, in km"},
         "department": {"type": "string", "enum": DEPT_KEYS},
         "date_from": {"type": "string", "description": "YYYY-MM-DD, default today"}},
         "required": ["radius_km"]}},
    {"name": "hospital_doctors",
     "description": "One hospital by name (as the patient wrote it): its address, phone, and its doctors (all, or "
                    "one department) with rating, fee, duty days and hours, and up to 3 free slots each in the "
                    "date range, with slot_ids. If the name matches several or none, it lists the hospitals.",
     "input_schema": {"type": "object", "properties": {
         "hospital": {"type": "string"},
         "department": {"type": "string", "enum": DEPT_KEYS},
         "date_from": {"type": "string", "description": "YYYY-MM-DD, default today"},
         "date_to": {"type": "string", "description": "YYYY-MM-DD, default date_from + 6 days"}},
         "required": ["hospital"]}},
    {"name": "find_appointment",
     "description": "Look up existing bookings by booking number (MB-1234) or by the phone number used to book.",
     "input_schema": {"type": "object", "properties": {
         "ref": {"type": "string"}, "phone": {"type": "string"}}}},
    {"name": "clinic_info",
     "description": "Clinic address, phone, opening hours, weekly holiday, and consultation fee per department.",
     "input_schema": {"type": "object", "properties": {}}},
    {"name": "propose_booking",
     "description": "Step 1 of booking. Checks the slot is still free and the details are valid, then the system "
                    "shows the user a summary to confirm. Nothing is written yet.",
     "input_schema": {"type": "object", "properties": {
         "slot_id": {"type": "string", "description": "from search_slots"},
         "patient_name": {"type": "string"},
         "phone": {"type": "string"},
         "age": {"type": "string"},
         "reason": {"type": "string", "description": "symptom or reason for the visit, short"}},
         "required": ["slot_id", "patient_name", "phone"]}},
    {"name": "propose_cancel",
     "description": "Step 1 of cancelling a booking. Checks it exists and can be cancelled; the system asks the user "
                    "to confirm.",
     "input_schema": {"type": "object", "properties": {"ref": {"type": "string"}}, "required": ["ref"]}},
    {"name": "propose_reschedule",
     "description": "Step 1 of moving a booking to a new slot (same department). The system asks the user to confirm.",
     "input_schema": {"type": "object", "properties": {
         "ref": {"type": "string"}, "slot_id": {"type": "string", "description": "from search_slots"}},
         "required": ["ref", "slot_id"]}},
    {"name": "confirm_pending",
     "description": "Step 2: carry out the proposed booking / cancel / reschedule. Only call this when the user's "
                    "latest message says yes to the summary. The system refuses otherwise.",
     "input_schema": {"type": "object", "properties": {}}},
]

REPLY_SCHEMA = {"type": "object", "properties": {
    "reply": {"type": "string"},
    "task": {"type": "string", "enum": TASKS},
    "awaiting": {"type": "string", "enum": AWAITING},
    "emergency": {"type": "boolean"},
    "off_topic": {"type": "boolean"}},
    "required": ["reply", "task", "awaiting", "emergency", "off_topic"], "additionalProperties": False}


# ============================================================================ providers

@dataclass
class ToolCall:
    id: str
    name: str
    args: dict


@dataclass
class Step:
    """One LLM response, provider-neutral."""
    text: str
    tool_calls: list
    assistant_message: dict          # appended to the history as-is
    usage: dict = field(default_factory=dict)
    stop_reason: str = ""


class AnthropicProvider:
    """Claude through the official SDK. History keeps the response content blocks unchanged
    (thinking blocks included), as the API expects."""
    name = "anthropic"

    def __init__(self, model=None, effort=None, client=None):
        import anthropic
        self.anthropic = anthropic
        self.client = client or anthropic.Anthropic(max_retries=3, timeout=60.0)
        self.model = model or os.environ.get("MEDBOOK_LLM_MODEL") or DEFAULT_MODEL
        self.effort = effort or os.environ.get("MEDBOOK_LLM_EFFORT") or "low"
        self.json_schema = os.environ.get("MEDBOOK_LLM_JSON", "schema") == "schema"

    def chat(self, system, tools, messages):
        kw = dict(model=self.model, max_tokens=4000, system=system, tools=tools, messages=messages,
                  cache_control={"type": "ephemeral"},   # system + tools are the same every call
                  output_config={"effort": self.effort})
        if self.json_schema:
            kw["output_config"] = dict(kw["output_config"], format={"type": "json_schema", "schema": REPLY_SCHEMA})
        try:
            r = self.client.messages.create(**kw)
        except self.anthropic.BadRequestError as e:
            if not self.json_schema or "format" not in str(e):
                raise
            self.json_schema = False   # model/server without structured outputs: the prompt asks for JSON anyway
            kw["output_config"] = {"effort": self.effort}
            r = self.client.messages.create(**kw)
        calls = [ToolCall(b.id, b.name, dict(b.input or {})) for b in r.content if b.type == "tool_use"]
        text = "".join(b.text for b in r.content if b.type == "text")
        u = r.usage
        usage = {"input": u.input_tokens, "output": u.output_tokens,
                 "cache_read": getattr(u, "cache_read_input_tokens", 0) or 0,
                 "cache_write": getattr(u, "cache_creation_input_tokens", 0) or 0}
        return Step(text, calls, {"role": "assistant", "content": [b.to_dict() for b in r.content]}, usage,
                    r.stop_reason or "")

    def user_message(self, text):
        return {"role": "user", "content": text}

    def assistant_text(self, text):
        return {"role": "assistant", "content": text}

    def tool_results(self, pairs):
        return [{"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": c.id, "content": out, **({"is_error": True} if err else {})}
            for c, out, err in pairs]}]


class OpenAICompatProvider:
    """Any server with an OpenAI-style /chat/completions endpoint and function calling:
    Gemini (https://generativelanguage.googleapis.com/v1beta/openai), Groq (https://api.groq.com/openai/v1),
    a local Ollama (http://localhost:11434/v1) running e.g. qwen2.5:7b."""
    name = "openai"

    def __init__(self, base_url=None, model=None, api_key=None):
        import httpx
        self.base = (base_url or os.environ["MEDBOOK_LLM_BASE_URL"]).rstrip("/")
        self.model = model or os.environ["MEDBOOK_LLM_MODEL"]
        key = api_key or os.environ.get("MEDBOOK_LLM_API_KEY", "")
        self.http = httpx.Client(timeout=120, headers={"Authorization": f"Bearer {key}"} if key else {})

    def chat(self, system, tools, messages):
        body = {"model": self.model, "temperature": 0.2,
                "messages": [{"role": "system", "content": system}] + messages,
                "tools": [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                            "parameters": t["input_schema"]}} for t in tools]}
        r = self.http.post(self.base + "/chat/completions", json=body)
        r.raise_for_status()
        data = r.json()
        msg = data["choices"][0]["message"]
        calls = []
        for tc in msg.get("tool_calls") or []:
            try:
                args = json.loads(tc["function"].get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            calls.append(ToolCall(tc["id"], tc["function"]["name"], args if isinstance(args, dict) else {}))
        keep = {"role": "assistant", "content": msg.get("content") or ""}
        if msg.get("tool_calls"):
            keep["tool_calls"] = msg["tool_calls"]
        u = data.get("usage") or {}
        return Step(msg.get("content") or "", calls, keep,
                    {"input": u.get("prompt_tokens", 0), "output": u.get("completion_tokens", 0)},
                    data["choices"][0].get("finish_reason", ""))

    def user_message(self, text):
        return {"role": "user", "content": text}

    def assistant_text(self, text):
        return {"role": "assistant", "content": text}

    def tool_results(self, pairs):
        return [{"role": "tool", "tool_call_id": c.id, "content": out} for c, out, _ in pairs]


def make_provider():
    kind = os.environ.get("MEDBOOK_LLM_PROVIDER", "anthropic").lower()
    return OpenAICompatProvider() if kind in ("openai", "openai_compat", "ollama", "groq", "gemini") \
        else AnthropicProvider()


def llm_configured():
    kind = os.environ.get("MEDBOOK_LLM_PROVIDER", "anthropic").lower()
    if kind == "anthropic":
        return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))
    return bool(os.environ.get("MEDBOOK_LLM_BASE_URL") and os.environ.get("MEDBOOK_LLM_MODEL"))


SETUP_HELP = ("No LLM key configured, so MedBook cannot chat. Put your Anthropic key in backend/.env as\n"
              "    ANTHROPIC_API_KEY=sk-ant-...\n"
              "then restart the backend. Check it with: python check_llm.py")


class LLMNotConfigured(RuntimeError):
    pass


def make_dialogue_manager(nlu, clinic, sessions=None):
    """The Claude Haiku dialogue manager. Raises LLMNotConfigured when no key is set (no silent fallback)."""
    if not llm_configured():
        raise LLMNotConfigured(SETUP_HELP)
    dm = LLMDialogueManager(nlu, clinic, make_provider(), sessions=sessions)
    print(f"[dm] LLM dialogue manager ({dm.provider.name}, {dm.provider.model})", flush=True)
    return dm


# ============================================================================ state

@dataclass
class LLMState:
    lang: str = "roman"
    messages: list = field(default_factory=list)      # provider-format history
    offered: dict = field(default_factory=dict)       # slot_id -> {doctor_id, day (iso), start_min}
    next_slot: int = 1
    pending: dict = None                              # {"action", ..., "turn", "summary"}
    task: str = None
    awaiting: str = None
    turns: int = 0
    stuck_on: str = None                              # the question the user could not answer
    stuck: int = 0                                    # how many times in a row
    last_reply: str = None                            # repetition guard
    repeats: int = 0
    usage: dict = field(default_factory=lambda: {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0,
                                                 "llm_calls": 0})
    location: dict = None                             # {"label", "lat", "lon"} once the patient gave an area / GPS


# ============================================================================ manager

class LLMDialogueManager:
    mode = "llm"

    def __init__(self, nlu, clinic, provider, sessions=None):
        self.nlu = nlu
        self.clinic = clinic
        self.provider = provider
        self.sessions = sessions if sessions is not None else make_store()

    def reset(self, session_id):
        self.sessions.pop(session_id, None)

    # ------------------------------------------------------------------ one user message
    def handle(self, session_id, text, location=None):
        """One user message. location: optional {"lat", "lon"} shared by the browser (used by find_nearby_doctors)."""
        st = self.sessions.get(session_id) or LLMState()
        st.turns += 1
        st.lang = detect_lang(text, st.lang)
        L = st.lang
        if location and location.get("lat") is not None and location.get("lon") is not None:
            st.location = {"label": "shared location", "lat": float(location["lat"]), "lon": float(location["lon"])}
        p = self.nlu.parse(text)
        trace, calls = [], []
        t0 = time.time()
        task_at_start = st.task

        # 1) safety layer: the fixed 1122 advice goes on top of the reply, in code. It is an alert, not a stop:
        #    the LLM still reads the message (so a wrong keyword or XLM-R hit cannot swallow the real question).
        prefix = []
        if p["rules"].get("emergency"):
            prefix.append(say("emergency", L))
            st.pending = None   # nothing gets confirmed on an emergency turn
            trace.append(f"emergency keyword '{p['rules']['emergency']}': 1122 advice shown first, LLM still called")
        elif p["intent"] == "emergency":   # model-only emergency
            prefix.append(say("emergency", L))
            trace.append(f"XLM-R says emergency ({p['intent_conf']:.2f}) without a keyword: 1122 advice shown first")

        # 2) LLM turn with tools
        history = list(st.messages)
        self._track_stuck(st, text, p, trace)
        history.append(self.provider.user_message(self._context(st, p, text, emergency_shown=bool(prefix))))
        turn = {"proposed": None, "done": None, "is_yes": self._is_yes(text, p)}
        final = None
        try:
            for _ in range(MAX_TOOL_ROUNDS):
                step = self.provider.chat(SYSTEM_PROMPT, TOOLS, history)
                self._count(st, step.usage)
                history.append(step.assistant_message)
                if not step.tool_calls:
                    final = step.text
                    break
                pairs = []
                for c in step.tool_calls:
                    out, err = self._run_tool(st, c, turn, trace, session_id)
                    calls.append({"name": c.name, "input": c.args, "output": out, "error": err})
                    pairs.append((c, json.dumps(out, ensure_ascii=False, default=str), err))
                history += self.provider.tool_results(pairs)
            else:
                trace.append(f"stopped after {MAX_TOOL_ROUNDS} LLM calls")
        except Exception as e:   # network, quota, bad response: keep the chat usable
            trace.append(f"LLM error: {type(e).__name__}: {str(e)[:200]}")
            if turn["done"] is None:   # nothing written: forget this turn so the history stays valid
                reply = "\n".join(prefix + [self._busy(L)])
                return self._out(session_id, st, reply, p, trace, calls, t0)
            final = None
        st.messages = history

        # 3) the reply, with code-level fixes
        parsed = parse_final(final)
        reply = parsed["reply"]
        if not reply and turn["done"] is None and turn["proposed"] is None:
            reply = say("not_understood", L)
        task_before, awaiting_before = st.task, st.awaiting
        st.task = None if parsed["task"] == "none" else parsed["task"]
        st.awaiting = None if parsed["awaiting"] == "none" else parsed["awaiting"]
        if parsed["off_topic"] and not parsed["emergency"] and not prefix \
                and turn["proposed"] is None and turn["done"] is None:
            # scope guard in code: the LLM's text is never shown for an off-topic message
            reply = say("off_topic", L)
            st.task, st.awaiting = task_before, awaiting_before   # a booking in progress stays where it was
            for key in (f"explain_task_{task_before}", f"explain_{awaiting_before}"):
                if task_before and key in R:   # remind where the booking stands
                    reply += "\n" + say(key, L)
            trace.append("guard: LLM marked the message off topic, fixed refusal shown")
        if parsed["emergency"]:   # the LLM's own emergency check: same fixed advice, booking stopped, in code
            if not prefix:
                prefix.append(say("emergency", L))
            if st.pending or turn["proposed"]:
                trace.append("guard: LLM judged an emergency, pending booking dropped")
            st.pending, turn["proposed"], st.task, st.awaiting = None, None, None, None
            trace.append("LLM judged an emergency: 1122 advice shown first" +
                         ("" if p["rules"].get("emergency") or p["intent"] == "emergency" else " (no keyword, no XLM-R)"))
        if turn["proposed"]:   # the user must see exactly what will be written
            summary = turn["proposed"]["summary"]
            if summary not in reply:
                reply = (reply + "\n" + summary).strip()
                trace.append("guard: appended the fixed confirmation summary")
            st.awaiting = "confirm"
        if turn["done"]:
            msg = turn["done"]["message"]
            ref = turn["done"].get("ref")
            if ref and ref not in reply:
                reply = (msg + "\n" + reply).strip() if reply else msg
                trace.append("guard: added the booking result from the database")
        reply = self._strip_invented_refs(reply, trace)
        if prefix:
            reply = "\n".join(prefix + [reply])
        dis = self._disagreement(session_id, st, task_at_start, parsed["task"], p, text, calls, trace,
                                 llm_emergency=parsed["emergency"] if final is not None else None)
        return self._out(session_id, st, reply, p, trace, calls, t0, dis)

    def _out(self, sid, st, reply, p, trace, calls, t0, disagreement=None):
        reply = self._guard_repeat(st, reply, trace)
        self.sessions.save(sid, st)
        return {"reply": reply, "nlu": p, "state": self._public(st), "trace": trace, "tool_calls": calls,
                "disagreement": disagreement, "mode": "llm", "ms": round((time.time() - t0) * 1000)}

    # ------------------------------------------------------------------ XLM-R vs LLM
    def _disagreement(self, sid, st, task_at_start, llm_task, p, text, calls, trace, llm_emergency=None):
        """Where XLM-R / the keywords (as a gate) would have sent the turn somewhere else than the LLM did.
        Logged, not acted on."""
        out = {}
        kw = p["rules"].get("emergency")
        xl = p["intent"] == "emergency" and not kw
        if llm_emergency is not None and bool(kw or xl) != bool(llm_emergency):
            out["emergency"] = {"keyword": kw, "xlmr": round(p["intent_conf"], 3) if xl else None,
                                "llm": bool(llm_emergency)}
        intent = (p["rules"].get("intent_override") or "").split(" -> ")[0] or p["intent"]
        if task_at_start is None:   # only a new request can be compared with a single-message intent
            ok = INTENT_TASKS.get(intent)
            if llm_task != "none" and llm_task not in (ok or set()):
                out["intent"] = {"xlmr": intent, "conf": round(p["intent_conf"], 3), "llm_task": llm_task}
            elif llm_task == "none" and ok and p["intent_conf"] >= XLMR_OVERRIDE_CONF:
                out["intent"] = {"xlmr": intent, "conf": round(p["intent_conf"], 3), "llm_task": llm_task}
        used = [c["input"].get("department") for c in calls
                if c["name"] in DEPT_TOOLS and not c["error"] and c["input"].get("department")]
        if p.get("department") and used and p["department"] not in used:
            out["department"] = {"xlmr": p["department"], "conf": round(p.get("department_conf", 0.0), 3),
                                 "llm": used[0]}
        if not out:
            return None
        parts = []
        for k, v in out.items():
            if k == "emergency":
                parts.append(f"emergency keyword={v['keyword']} XLM-R={v['xlmr']} vs LLM {v['llm']}")
            else:
                parts.append(f"{k} XLM-R {v['xlmr']} ({v['conf']:.2f}) vs LLM {v.get('llm_task', v.get('llm'))}")
        trace.append("XLM-R/keywords and LLM disagree: " + "; ".join(parts))
        path = os.environ.get("MEDBOOK_DISAGREEMENT_LOG") or os.path.join(HERE_DIR, "data",
                                                                          "xlmr_llm_disagreements.jsonl")
        if path.lower() != "off":
            try:
                os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
                with open(path, "a", encoding="utf-8") as f:
                    f.write(json.dumps({"time": now_pkt().isoformat(timespec="seconds"), "session": sid,
                                        "turn": st.turns, "text": text, "engine": p.get("engine"), **out},
                                       ensure_ascii=False) + "\n")
            except OSError as e:
                trace.append(f"disagreement log not written: {e}")
        return out

    # ------------------------------------------------------------------ stuck / confused patients
    def _no_answer(self, st, text, p):
        """True when the message is "I don't know" (or a bare "no") instead of a value for the pending slot."""
        if not st.awaiting or st.awaiting in ("confirm", "slot_choice", "other", "task_for_ref"):
            return False
        if DONT_KNOW_RE.search(text):
            return True
        return st.awaiting in ("PATIENT_NAME", "PHONE", "APPOINTMENT_ID") and not p["slots"] \
            and NO_RE.search(text) is not None and len(text.split()) <= 4

    def _track_stuck(self, st, text, p, trace):
        """Count failed answers to the same pending question (done in code, so the LLM is told reliably)."""
        if st.awaiting and (self._no_answer(st, text, p) or (CONFUSED_RE.search(text) and not p["slots"])):
            if st.stuck_on == st.awaiting:
                st.stuck += 1
            else:
                st.stuck_on, st.stuck = st.awaiting, 1
            trace.append(f"stuck on {st.awaiting} ({st.stuck}x)")
        else:
            st.stuck_on, st.stuck = None, 0

    def _stuck_hints(self, st, text, p):
        hints = []
        if st.task and STOP_RE.search(text) and not p["slots"]:
            hints.append("user wants to stop the current task.")
            return hints
        if self._no_answer(st, text, p):
            hints.append(f"user cannot answer {st.awaiting} (they said they don't know). "
                         "Do not use their words as the answer.")
        elif st.awaiting and CONFUSED_RE.search(text) and not p["slots"]:
            hints.append(f"user seems confused while you wait for {st.awaiting}: explain the current step, "
                         "this is not out of scope.")
        if hints and st.stuck >= STUCK_ESCAPE_AFTER:
            hints.append(f"this is try {st.stuck} on the same question: offer a way out.")
        return hints

    def _guard_repeat(self, st, reply, trace):
        """The same reply never goes out three times in a row: the third time, a fixed explanation instead."""
        if reply and reply == st.last_reply:
            st.repeats += 1
        else:
            st.repeats = 0
        if st.repeats >= 2:
            trace.append("guard: same reply a third time, replaced with an explanation")
            L = st.lang
            lines = []
            if st.task and f"explain_task_{st.task}" in R:
                lines.append(say(f"explain_task_{st.task}", L))
            if st.awaiting and f"explain_{st.awaiting}" in R:
                lines.append(say(f"explain_{st.awaiting}", L))
            if not lines:
                lines.append(say("not_understood", L))
            lines.append(say("way_out", L, phone=CLINIC_FACTS["phone"]))
            reply = "\n".join(lines)
            st.repeats = 0
        st.last_reply = reply
        return reply

    @staticmethod
    def _busy(L):
        return ("Maaf kijiye, abhi system mein masla hai. Thori dair baad dobara likhein, ya clinic ko "
                f"{CLINIC_FACTS['phone']} par call karein." if L == "roman" else
                f"معذرت، ابھی سسٹم میں مسئلہ ہے۔ تھوڑی دیر بعد دوبارہ لکھیں، یا کلینک کو {CLINIC_FACTS['phone']} پر کال کریں۔")

    def _count(self, st, usage):
        st.usage["llm_calls"] += 1
        for k, v in (usage or {}).items():
            st.usage[k] = st.usage.get(k, 0) + (v or 0)

    def _public(self, st):
        pend = st.pending
        return {"mode": "llm", "model": getattr(self.provider, "model", None), "task": st.task,
                "awaiting": st.awaiting, "lang": st.lang,
                "pending": None if not pend else {k: pend[k] for k in pend if k not in ("summary",)},
                "offers": len(st.offered), "llm_calls": st.usage["llm_calls"],
                "tokens": {"input": st.usage["input"] + st.usage.get("cache_read", 0) + st.usage.get("cache_write", 0),
                           "output": st.usage["output"]}}

    # ------------------------------------------------------------------ context for the LLM
    def _context(self, st, p, text, emergency_shown=False):
        now = now_pkt()
        today = now.date()
        lines = [f"now: {WEEKDAY_NAMES['roman'][today.weekday()]} {today.isoformat()} "
                 f"{now.hour:02d}:{now.minute:02d} (Pakistan time). Clinic closed on Sunday.",
                 f"reply_language: {st.lang}"]
        intent = (p["rules"].get("intent_override") or "").split(" -> ")[0] or p["intent"]
        band = "high confidence" if p["intent_conf"] >= XLMR_OVERRIDE_CONF else "low confidence, check the words"
        x = f"XLM-R hint (may be wrong): intent={intent} ({p['intent_conf']:.2f}, {band})"
        if p.get("department"):
            x += f", department={p['department']} ({p.get('department_conf', 0):.2f})"
        lines.append(x)
        for s in p["slots"]:
            extra = ""
            if s["label"] == "DATE":
                dv = parse_date(s["value"], today)
                extra = f" -> {dv.start}" + (f"..{dv.end}" if dv and not dv.exact else "") if dv else " -> not understood"
            elif s["label"] == "TIME":
                tv = parse_time(s["value"])
                extra = f" -> {tv.start // 60:02d}:{tv.start % 60:02d}-{tv.end // 60:02d}:{tv.end % 60:02d}" if tv \
                    else " -> not understood"
            elif s["label"] == "PHONE":
                extra = f" -> {normalize_phone(s['value'])}" + ("" if valid_phone(s["value"]) else " (not a valid mobile)")
            lines.append(f"  slot {s['label']}: '{s['value']}'{extra}")
        # routing hint: also when XLM-R missed the intent but the words name a complaint (keywords), so a
        # wrong intent cannot hide the symptom from the LLM
        if p["intent"] in ROUTING_INTENTS or any(s["label"] == "SYMPTOM" for s in p["slots"]) \
                or keyword_department(text)[0]:
            d, conf = (p.get("department"), p.get("department_conf", 0.0)) if p.get("department") \
                else self.nlu.department_of(text)
            dept, how, why = route(text, d, conf, ROUTE_CONF_MIN)
            lines.append(f"routing hint: {dept} ({how}: {why})")
        did = p["rules"].get("doctor_id")
        if did:
            doc = self.clinic.doctor(did)
            lines.append(f"doctor named: {doc['name_roman']} (id {did}, {doc['department']})")
        if p["rules"].get("emergency"):
            lines.append(f"system: emergency word '{p['rules']['emergency']}' found; the 1122 advice was already "
                         "shown above your reply. If this is an emergency now, do not book: urge them to call 1122 "
                         "or go to the nearest emergency. Only if the words show it is not urgent, help.")
        elif emergency_shown:
            lines.append("system: XLM-R flagged a possible emergency and the 1122 advice was already shown above "
                         "your reply. If it is not urgent you may help book.")
        loc = getattr(st, "location", None)
        if loc:
            lines.append(f"patient location: {loc['label']} ({loc['lat']:.4f}, {loc['lon']:.4f})")
        for hint in self._stuck_hints(st, text, p):
            lines.append("system: " + hint)
        if st.pending:
            lines.append(f"pending action waiting for the user's yes: {st.pending['action']} "
                         f"(proposed last turn: {st.pending['turn'] == st.turns - 1})")
        return "<context>\n" + "\n".join(lines) + "\n</context>\n" + text

    @staticmethod
    def _is_yes(text, p):
        # an XLM-R "deny" at any confidence blocks a write (the safe direction: the LLM just asks again);
        # an XLM-R "confirm" without a yes word only counts when XLM-R is very sure
        if NO_RE.search(text) or p["intent"] == "deny":
            return False
        if YES_RE.search(text):
            return True
        return p["intent"] == "confirm" and p["intent_conf"] >= YES_CONF_MIN

    # ------------------------------------------------------------------ tools
    def _run_tool(self, st, c, turn, trace, sid):
        fn = getattr(self, "_t_" + c.name, None)
        if fn is None:
            trace.append(f"unknown tool {c.name}")
            return {"error": f"no tool called {c.name}"}, True
        try:
            out = fn(st, c.args, turn, trace, sid)
        except (ValueError, KeyError, TypeError) as e:
            trace.append(f"{c.name}: bad input ({e})")
            return {"error": f"bad input: {e}"}, True
        err = isinstance(out, dict) and "error" in out
        if err:
            trace.append(f"{c.name} refused: {out['error']}")
        return out, err

    def _doc_label(self, doc, L):
        """'Dr. Ahmed Raza' for MedBook Clinic, 'Dr. Amna Awan (Defence Family Hospital)' elsewhere, so the
        summary and the booking message always say where the visit is."""
        name = doc["name_urdu"] if L == "urdu" else doc["name_roman"]
        hid = doc.get("hospital_id") or MAIN_HOSPITAL_ID
        if hid == MAIN_HOSPITAL_ID:
            return name
        h = self.clinic.hospital(hid)
        return f"{name} ({h['name_urdu'] if L == 'urdu' else h['name_roman']})"

    def _fee(self, doc):
        return doc.get("fee") or self.clinic.department(doc["department"])["fee"]

    def _slot_view(self, s, L):
        doc = self.clinic.doctor(s["doctor_id"])
        return {"doctor_id": doc["id"], "doctor": self._doc_label(doc, L),
                "department": doc["department"], "date": s["day"].isoformat(),
                "day": fmt_date(s["day"], L), "time": fmt_time(s["start_min"], L)}

    def _register(self, st, s):
        for sid_, v in st.offered.items():   # same slot offered again keeps its id
            if v == {"doctor_id": s["doctor_id"], "day": s["day"].isoformat(), "start_min": s["start_min"]}:
                return sid_
        sid_ = f"S{st.next_slot}"
        st.next_slot += 1
        st.offered[sid_] = {"doctor_id": s["doctor_id"], "day": s["day"].isoformat(), "start_min": s["start_min"]}
        return sid_

    def _t_search_slots(self, st, a, turn, trace, sid):
        L = st.lang
        today = now_pkt().date()
        d0 = date.fromisoformat(a["date_from"])
        d1 = date.fromisoformat(a.get("date_to") or a["date_from"])
        if d1 < d0:
            d0, d1 = d1, d0
        if d1 < today:
            return {"error": f"{d1} is in the past; today is {today}"}
        if a.get("doctor_id"):
            doc = self.clinic.doctor(int(a["doctor_id"]))
            if not doc:
                return {"error": f"no doctor with id {a['doctor_id']}; use list_doctors"}
            ids = [doc["id"]]
        elif a.get("department"):
            hid = int(a.get("hospital_id") or MAIN_HOSPITAL_ID)
            if not self.clinic.hospital(hid):
                return {"error": f"no hospital with id {hid}"}
            ids = [d["id"] for d in self.clinic.doctors(a["department"], hospital_id=hid)]
            if not ids:
                return {"error": f"no {a['department']} doctor at hospital {hid}" if hid != MAIN_HOSPITAL_ID
                        else f"unknown department {a['department']}"}
        else:
            return {"error": "give a department or a doctor_id"}
        t0 = _minutes(a.get("time_from"), 0)
        t1 = _minutes(a.get("time_to"), 24 * 60)
        if t1 <= t0:   # one exact time: look around it
            t1 = t0 + 1
        notes = []
        if d0 == d1:
            wds = {x["weekday"] for i in ids for x in self.clinic.duty(i)}
            if d0.weekday() not in wds:
                notes.append(("clinic closed on Sunday" if d0.weekday() == 6 else
                              f"no duty on {WEEKDAY_NAMES['roman'][d0.weekday()]}") +
                             f"; duty days: {fmt_days(wds, 'roman')}")
        found = self.clinic.free_slots(ids, d0, d1, t0, t1)
        if not found and (t0 > 0 or t1 < 24 * 60):
            found = self.clinic.free_slots(ids, d0, d1)
            if found:
                notes.append("nothing free in that time window; these are other times the same day(s)")
                if t1 - t0 <= 60:   # an exact time: nearest first
                    found = sorted(found, key=lambda s: (s["day"], abs(s["start_min"] - t0)))
        if not found:
            n0, n1 = d1 + timedelta(days=1), d1 + timedelta(days=SEARCH_DAYS)
            found = self.clinic.free_slots(ids, n0, n1, t0, t1) or self.clinic.free_slots(ids, n0, n1)
            if found:
                notes.append(f"nothing free {d0}..{d1}; these are the next free slots")
        offers = _spread(found, MAX_OFFERS)
        trace.append(f"search_slots {len(ids)} doctor(s) {d0}..{d1} "
                     f"{t0 // 60:02d}:{t0 % 60:02d}-{min(t1, 1439) // 60:02d}:{min(t1, 1439) % 60:02d}: "
                     f"{len(found)} free, offering {len(offers)}")
        return {"slots": [dict(slot_id=self._register(st, s), **self._slot_view(s, L)) for s in offers],
                "notes": notes or None}

    def _doctor_view(self, d, L):
        duty = self.clinic.duty(d["id"])
        hours = sorted({(x["start_min"], x["end_min"]) for x in duty})
        v = {"id": d["id"], "name": d["name_urdu"] if L == "urdu" else d["name_roman"],
             "name_roman": d["name_roman"], "department": d["department"],
             "days": fmt_days([x["weekday"] for x in duty], L),
             "hours": [f"{fmt_time(x, L)} - {fmt_time(y, L)}" for x, y in hours], "fee_pkr": self._fee(d)}
        if d.get("rating") is not None:
            v["rating"] = d["rating"]
        if d.get("experience_years") is not None:
            v["experience_years"] = d["experience_years"]
        return v

    def _hospital_view(self, h, L, km=None):
        a = directory.AREAS[h["area"]]
        v = {"hospital_id": h["id"], "hospital": h["name_urdu"] if L == "urdu" else h["name_roman"],
             "area": a[1] if L == "urdu" else a[0], "address": h["address"], "phone": h["phone"],
             "hospital_rating": h["rating"]}
        if km is not None:
            v["distance_km"] = round(km, 1)
        return v

    def _t_list_doctors(self, st, a, turn, trace, sid):
        L = st.lang
        hid = int(a.get("hospital_id") or MAIN_HOSPITAL_ID)
        if not self.clinic.hospital(hid):
            return {"error": f"no hospital with id {hid}"}
        out = [self._doctor_view(d, L) for d in self.clinic.doctors(a.get("department"), hospital_id=hid)]
        trace.append(f"list_doctors {a.get('department') or 'all'} hospital {hid}: {len(out)}")
        return {"doctors": out}

    # ---- other hospitals: by distance, or by name
    def _patient_point(self, st, a):
        """(label, lat, lon) from the tool's area or lat/lon, else the location already known in this chat."""
        if a.get("lat") is not None and a.get("lon") is not None:
            lat, lon = float(a["lat"]), float(a["lon"])
            if not (23 <= lat <= 37.5 and 60 <= lon <= 78):
                return None, {"error": "lat/lon is not in Pakistan"}
            return {"label": a.get("area") or "shared location", "lat": lat, "lon": lon}, None
        if a.get("area"):
            key = directory.find_area(a["area"])
            if not key:
                return None, {"error": f"area '{a['area']}' not known. Ask for a nearby well-known area of Lahore.",
                              "known_areas": directory.area_names(st.lang)}
            ro, ur, lat, lon, _ = directory.AREAS[key]
            return {"label": ur if st.lang == "urdu" else ro, "lat": lat, "lon": lon}, None
        loc = getattr(st, "location", None)
        if loc:
            return loc, None
        return None, {"error": "patient location unknown: ask which area of Lahore they are in"}

    def _offer(self, st, s, L):
        """A slot of a doctor already described: slot_id + date/day/time only."""
        return dict(slot_id=self._register(st, s), date=s["day"].isoformat(), day=fmt_date(s["day"], L),
                    time=fmt_time(s["start_min"], L))

    def _next_free(self, st, doc_id, d0, days, L):
        found = self.clinic.free_slots([doc_id], d0, d0 + timedelta(days=days - 1), limit=1)
        return [self._offer(st, s, L) for s in found]

    def _t_find_nearby_doctors(self, st, a, turn, trace, sid):
        L = st.lang
        radius = float(a["radius_km"])
        if not 0 < radius <= MAX_RADIUS_KM:
            return {"error": f"radius_km must be between 0 and {MAX_RADIUS_KM}"}
        where, err = self._patient_point(st, a)
        if err:
            return err
        st.location = where
        today = now_pkt().date()
        d0 = max(date.fromisoformat(a["date_from"]), today) if a.get("date_from") else today
        dept = a.get("department")
        hosp = {h["id"]: (h, directory.haversine_km(where["lat"], where["lon"], h["lat"], h["lon"]))
                for h in self.clinic.hospitals()}
        cands = []
        for d in self.clinic.doctors(dept, hospital_id="all"):
            h, km = hosp[d["hospital_id"]]
            cands.append({"doc": d, "hospital": h, "km": km,
                          "score": (d.get("rating") or 0) - directory.DISTANCE_PENALTY_PER_KM * km})
        inside = [c for c in cands if c["km"] <= radius]
        outside = sorted((c for c in cands if c["km"] > radius), key=lambda c: c["km"])

        def view(c):
            nxt = self._next_free(st, c["doc"]["id"], d0, NEARBY_DAYS, L)
            v = {**self._doctor_view(c["doc"], L), **self._hospital_view(c["hospital"], L, c["km"]),
                 "next_free": nxt[0] if nxt else None}
            v["score"] = round(c["score"], 2)
            return v

        # best first; a doctor with no free slot this week goes after those who have one
        ranked = sorted(inside, key=lambda c: -c["score"])
        picked = []
        for c in ranked:
            v = view(c)
            picked.append(v)
            if len([x for x in picked if x["next_free"]]) >= NEARBY_MAX:
                break
        picked.sort(key=lambda v: (v["next_free"] is None, -v["score"]))
        picked = picked[:NEARBY_MAX]
        res = {"patient_location": where["label"], "radius_km": radius, "department": dept,
               "doctors_in_radius": len(inside), "doctors": picked,
               "recommended": picked[0] if picked else None}
        if not dept:
            seen = {}
            for c in inside:
                seen.setdefault(c["hospital"]["id"], c)
            res["hospitals_in_radius"] = [self._hospital_view(c["hospital"], L, c["km"])
                                          for c in sorted(seen.values(), key=lambda c: c["km"])]
        if not picked:
            res["note"] = f"no {dept or ''} doctor within {radius:g} km".replace("  ", " ")
            res["nearest_outside_radius"] = [view(c) for c in outside[:3]]
        trace.append(f"find_nearby_doctors {dept or 'any'} within {radius:g} km of {where['label']}: "
                     f"{len(inside)} in radius, recommended "
                     f"{picked[0]['name_roman'] + ' @ ' + str(picked[0]['hospital_id']) if picked else 'none'}")
        return res

    def _t_hospital_doctors(self, st, a, turn, trace, sid):
        L = st.lang
        matches = self.clinic.find_hospitals(a.get("hospital") or "")
        if len(matches) != 1:
            names = [h["name_urdu"] if L == "urdu" else h["name_roman"]
                     for h in (matches or self.clinic.hospitals())]
            trace.append(f"hospital_doctors '{a.get('hospital')}': {len(matches)} matches")
            return {"error": ("several hospitals match; ask which one" if matches else
                              f"no hospital called '{a.get('hospital')}' in the directory; ask which of these"),
                    "hospitals": names}
        h = matches[0]
        today = now_pkt().date()
        d0 = max(date.fromisoformat(a["date_from"]), today) if a.get("date_from") else today
        d1 = date.fromisoformat(a["date_to"]) if a.get("date_to") else d0 + timedelta(days=6)
        if d1 < d0:
            d0, d1 = d1, d0
        docs = self.clinic.doctors(a.get("department"), hospital_id=h["id"])
        loc = getattr(st, "location", None)
        km = directory.haversine_km(loc["lat"], loc["lon"], h["lat"], h["lon"]) if loc else None
        out = []
        for d in sorted(docs, key=lambda d: -(d.get("rating") or 0)):
            free = self.clinic.free_slots([d["id"]], d0, d1, limit=200)
            out.append({**self._doctor_view(d, L), "free_count": len(free),
                        "free_slots": [self._offer(st, x, L) for x in _spread_days(free)]})
        res = {**self._hospital_view(h, L, km), "from": d0.isoformat(), "to": d1.isoformat(), "doctors": out}
        if not docs:
            have = sorted({d["department"] for d in self.clinic.doctors(hospital_id=h["id"])})
            res["note"] = f"no {a.get('department')} doctor here; departments: {', '.join(have)}"
        trace.append(f"hospital_doctors {h['name_roman']} {a.get('department') or 'all'}: {len(out)} doctor(s)")
        return res

    def _appt_view(self, a, L):
        doc = self.clinic.doctor(a["doctor_id"])
        return {"ref": a["ref"], "doctor": self._doc_label(doc, L),
                "doctor_id": doc["id"], "department": doc["department"], "date": a["day"].isoformat(),
                "day": fmt_date(a["day"], L), "time": fmt_time(a["start_min"], L), "patient": a["patient_name"],
                "status": a["status"], "status_text": STATUS[a["status"]][L],
                "in_past": a["day"] < now_pkt().date()}

    def _t_find_appointment(self, st, a, turn, trace, sid):
        L = st.lang
        if a.get("ref"):
            ap = self.clinic.appointment(a["ref"])
            trace.append(f"find_appointment {normalize_ref(a['ref'])}: {'found' if ap else 'not found'}")
            return {"appointments": [self._appt_view(ap, L)] if ap else [],
                    "note": None if ap else f"no booking {normalize_ref(a['ref'])}"}
        if a.get("phone"):
            if not valid_phone(a["phone"]):
                return {"error": "not a valid Pakistani mobile number (03xxxxxxxxx)"}
            found = self.clinic.appointments_by_phone(a["phone"])
            trace.append(f"find_appointment by phone: {len(found)}")
            return {"appointments": [self._appt_view(x, L) for x in found],
                    "note": "only upcoming bookings are listed" if found else "no upcoming booking for this number"}
        return {"error": "give ref or phone"}

    def _t_clinic_info(self, st, a, turn, trace, sid):
        L = st.lang
        trace.append("clinic_info")
        return {"name": CLINIC_FACTS["name"], "address": CLINIC_FACTS["address"][L], "phone": CLINIC_FACTS["phone"],
                "open": "Monday to Saturday, 10 AM to 9 PM", "closed": "Sunday",
                "lab": "sample collection 8 AM to 8 PM",
                "fees_pkr": {d["key"]: d["fee"] for d in self.clinic.departments()}}

    # ---- writes, step 1
    def _offered_slot(self, st, slot_id):
        o = st.offered.get(str(slot_id).strip().upper())
        if not o:
            return None, {"error": f"unknown slot_id {slot_id}: only slot_ids returned by search_slots can be used"}
        day = date.fromisoformat(o["day"])
        if not self.clinic.is_free(o["doctor_id"], day, o["start_min"]):
            return None, {"error": "that slot is no longer free; search again"}
        return {"doctor_id": o["doctor_id"], "day": day, "start_min": o["start_min"]}, None

    def _propose(self, st, turn, trace, pending):
        pending["turn"] = st.turns
        st.pending = pending
        turn["proposed"] = pending
        trace.append(f"proposed {pending['action']}; waiting for the user's yes")
        return {"ok": True, "summary_shown_to_user": pending["summary"],
                "next": "Ask the user to confirm. Call confirm_pending only after they say yes."}

    def _t_propose_booking(self, st, a, turn, trace, sid):
        L = st.lang
        slot, err = self._offered_slot(st, a.get("slot_id"))
        if err:
            return err
        name = (a.get("patient_name") or "").strip()
        if len(name) < 2:
            return {"error": "patient_name missing"}
        if not looks_like_name(name):
            trace.append(f"guard: '{name}' is not a name, booking refused")
            return {"error": f"'{name}' is not a patient name. Tell the user you cannot book without the "
                             "patient's name and ask for it."}
        if not valid_phone(a.get("phone")):
            return {"error": "phone must be an 11-digit Pakistani mobile number starting with 03"}
        phone = normalize_phone(a["phone"])
        doc = self.clinic.doctor(slot["doctor_id"])
        summary = say("confirm_book", L, doctor=self._doc_label(doc, L),
                      dept=self.clinic.department(doc["department"])["name_urdu" if L == "urdu" else "name_en"],
                      day=fmt_date(slot["day"], L), time=fmt_time(slot["start_min"], L), name=name, phone=phone)
        return self._propose(st, turn, trace, {
            "action": "book", "doctor_id": slot["doctor_id"], "day": slot["day"].isoformat(),
            "start_min": slot["start_min"], "patient_name": name, "phone": phone,
            "age": (str(a.get("age")).strip() or None) if a.get("age") else None,
            "reason": (a.get("reason") or "").strip() or None, "summary": summary})

    def _existing(self, ref):
        ap = self.clinic.appointment(ref or "")
        if not ap:
            return None, {"error": f"no booking {normalize_ref(ref or '')}"}
        if ap["status"] != "booked":
            return None, {"error": f"{ap['ref']} is already cancelled"}
        if ap["day"] < now_pkt().date():
            return None, {"error": f"{ap['ref']} was on {ap['day']}, already past"}
        return ap, None

    def _t_propose_cancel(self, st, a, turn, trace, sid):
        L = st.lang
        ap, err = self._existing(a.get("ref"))
        if err:
            return err
        v = self._appt_view(ap, L)
        dept = self.clinic.department(v["department"])["name_urdu" if L == "urdu" else "name_en"]
        summary = say("confirm_cancel", L, ref=ap["ref"], doctor=v["doctor"], dept=dept, day=v["day"],
                      time=v["time"], name=ap["patient_name"], status=v["status_text"])
        return self._propose(st, turn, trace, {"action": "cancel", "ref": ap["ref"], "summary": summary})

    def _t_propose_reschedule(self, st, a, turn, trace, sid):
        L = st.lang
        ap, err = self._existing(a.get("ref"))
        if err:
            return err
        slot, err = self._offered_slot(st, a.get("slot_id"))
        if err:
            return err
        new_doc = self.clinic.doctor(slot["doctor_id"])
        if new_doc["department"] != ap["department"]:
            return {"error": f"{ap['ref']} is a {ap['department']} booking; pick a {ap['department']} slot"}
        if (slot["doctor_id"], slot["day"], slot["start_min"]) == (ap["doctor_id"], ap["day"], ap["start_min"]):
            return {"error": "that is the current time of the booking"}
        old = self._appt_view(ap, L)
        summary = say("confirm_reschedule", L, ref=ap["ref"], old=f"{old['day']} {old['time']}",
                      doctor=self._doc_label(new_doc, L),
                      day=fmt_date(slot["day"], L), time=fmt_time(slot["start_min"], L))
        return self._propose(st, turn, trace, {
            "action": "reschedule", "ref": ap["ref"], "doctor_id": slot["doctor_id"], "day": slot["day"].isoformat(),
            "start_min": slot["start_min"], "summary": summary})

    # ---- writes, step 2
    def _t_confirm_pending(self, st, a, turn, trace, sid):
        L = st.lang
        pend = st.pending
        if not pend:
            return {"error": "nothing to confirm; call a propose_* tool first"}
        if pend["turn"] != st.turns - 1:
            return {"error": "the summary was not shown in your previous message; propose again and ask the user"}
        if not turn["is_yes"]:
            return {"error": "the user's latest message is not a clear yes; ask them to confirm or say what to change"}
        st.pending = None
        if pend["action"] == "book":
            ap = self.clinic.book(pend["doctor_id"], date.fromisoformat(pend["day"]), pend["start_min"],
                                  pend["patient_name"], pend["phone"], pend.get("age"), pend.get("reason"), sid, lang=L)
            if not ap:
                trace.append("DB insert refused: slot taken meanwhile")
                return {"error": "the slot was taken by someone else just now; search again and offer other slots"}
            v = self._appt_view(ap, L)
            msg = say("booked", L, ref=ap["ref"], doctor=v["doctor"], day=v["day"], time=v["time"])
        elif pend["action"] == "cancel":
            ok = self.clinic.cancel(pend["ref"])
            if not ok:
                return {"error": f"{pend['ref']} could not be cancelled (already cancelled?)"}
            ap = self.clinic.appointment(pend["ref"])
            msg = say("cancelled", L, ref=ap["ref"])
        else:
            ap = self.clinic.reschedule(pend["ref"], pend["doctor_id"], date.fromisoformat(pend["day"]),
                                        pend["start_min"])
            if not ap:
                trace.append("DB update refused: slot taken meanwhile")
                return {"error": "the new slot was taken just now; search again"}
            v = self._appt_view(ap, L)
            msg = say("rescheduled", L, ref=ap["ref"], doctor=v["doctor"], day=v["day"], time=v["time"])
        trace.append(f"DB {pend['action']} {ap['ref']} (after the user's yes)")
        st.offered = {}
        turn["done"] = {"action": pend["action"], "ref": ap["ref"], "message": msg}
        return {"ok": True, "ref": ap["ref"], "message_for_user": msg}

    # ------------------------------------------------------------------ reply checks
    def _strip_invented_refs(self, reply, trace):
        def fix(m):
            ref = normalize_ref(m.group(0))
            if self.clinic.appointment(ref):
                return m.group(0)
            trace.append(f"guard: removed booking number {m.group(0)} (not in the database)")
            return "[?]"
        return REF_IN_TEXT_RE.sub(fix, reply or "")


# ============================================================================ helpers

def _minutes(hhmm, default):
    if not hhmm:
        return default
    m = re.match(r"^\s*(\d{1,2})(?::(\d{2}))?\s*$", str(hhmm))
    if not m:
        raise ValueError(f"time '{hhmm}' is not HH:MM")
    return min(int(m.group(1)) * 60 + int(m.group(2) or 0), 24 * 60)


def _spread(slots, n):
    """Up to n offers on different days / doctors / hours rather than n back-to-back slots."""
    picked, seen = [], set()
    for s in slots:
        key = (s["day"], s["doctor_id"], s["start_min"] // 60)
        if key not in seen:
            seen.add(key)
            picked.append(s)
        if len(picked) == n:
            break
    for s in slots:
        if len(picked) >= n:
            break
        if s not in picked:
            picked.append(s)
    return sorted(picked, key=lambda s: (s["day"], s["start_min"]))


def _spread_days(free, n=HOSPITAL_SLOTS_PER_DOCTOR):
    """Up to n of one doctor's free slots, on different days where possible."""
    picked, days = [], set()
    for s in free:
        if s["day"] not in days:
            days.add(s["day"])
            picked.append(s)
        if len(picked) == n:
            break
    for s in free:
        if len(picked) >= n:
            break
        if s not in picked:
            picked.append(s)
    return sorted(picked, key=lambda s: (s["day"], s["start_min"]))


def parse_final(text):
    """The LLM's last message as {"reply", "task", "awaiting", "emergency"}. Plain text (no JSON) is the reply."""
    out = {"reply": "", "task": "none", "awaiting": "none", "emergency": False, "off_topic": False}
    if not text:
        return out
    t = text.strip()
    m = re.search(r"\{.*\}", t, re.S)
    if m:
        try:
            d = json.loads(m.group(0))
            if isinstance(d, dict) and isinstance(d.get("reply"), str):
                out["reply"] = d["reply"].strip()
                out["task"] = d.get("task") if d.get("task") in TASKS else "none"
                out["awaiting"] = d.get("awaiting") if d.get("awaiting") in AWAITING else "other"
                out["emergency"] = d.get("emergency") is True
                out["off_topic"] = d.get("off_topic") is True
                return out
        except json.JSONDecodeError:
            pass
    out["reply"] = t
    out["awaiting"] = "other"
    return out
