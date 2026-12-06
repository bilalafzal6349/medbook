# MedBook: project guide for Claude Code

MedBook is a final-year project (FYP): a code-switched (Urdu script, Roman Urdu, English, mixed) conversational
agent that books, cancels and reschedules clinic appointments and routes a described symptom to the right
department. Owner: m bilal. Reports and the user talk in simple English or Roman Urdu.

## Architecture (one message, end to end)

```
browser (Next.js :3000) ──/api/*──▶ FastAPI backend (:8000, backend/main.py)
   1. nlu.py        XLM-R joint model (intent, department, BIO slots); TF-IDF/CRF baseline if no torch/weights
                    + rules: emergency keywords, phone and MB-xxxx regex, doctor names from the DB
                    XLM-R is a HINT, never a gate: Claude always gets the raw text; XLM-R decides alone only at
                    >= guards.XLMR_OVERRIDE_CONF (0.90); XLM-R/Claude disagreements -> MEDBOOK_DISAGREEMENT_LOG
   2. safety layer  emergency keyword (or XLM-R emergency) -> fixed Rescue 1122 advice on top of the reply,
                    in code; Claude is still called and told not to book (an alert, not a block).
                    Claude ALSO checks every message itself: its JSON has "emergency"; true -> same fixed 1122
                    advice, pending booking dropped, task ended (in code). Keyword alert stays as a safety net;
                    keyword/XLM-R vs Claude emergency mismatches are logged like other disagreements
                    Scope: health/clinic only. Claude's JSON has "off_topic"; true -> code shows the fixed
                    replies.R["off_topic"] refusal instead of Claude's text, booking in progress kept
   3. Claude Haiku  llm_agent.py: the ONLY dialogue manager. Gets the message + a <context> block
                    (date/time, reply language, XLM-R output, resolved dates/times, routing hint, pending action)
                    and calls tools: search_slots, list_doctors, find_nearby_doctors, hospital_doctors,
                    find_appointment, clinic_info,
                    propose_booking / propose_cancel / propose_reschedule, confirm_pending
   4. guards (code) only slot_ids returned by search_slots; propose -> fixed summary -> confirm_pending writes only
                    if the user's NEXT message is a yes (guards.py YES_RE/NO_RE or XLM-R "confirm");
                    MB-xxxx not in the DB is stripped from replies; DB has row lock + UNIQUE(doctor, day, time)
   5. clinic_db.py  SQLite (default) or PostgreSQL (DATABASE_URL); sessions in memory or Redis (REDIS_URL)
```

There is no rule-based dialogue manager any more (it was deleted on purpose, including its comparison). Do not
add a silent fallback: without a key `make_dialogue_manager` raises `LLMNotConfigured`, the server still starts,
and `/api/chat` and `/api/voice` return 503 with setup steps.

## The API key

- Put it in `backend/.env` (git-ignored; template `backend/.env.example`):
  `ANTHROPIC_API_KEY=sk-ant-...`. `backend/local_env.py` loads it at start-up; a shell variable wins over the file.
- Docker: put it in the root `.env` instead (template `.env.example`); `docker-compose.yml` passes it in.
- Never commit a key, print it, or paste it into docs, tests or results. `.env` is in `.gitignore` and `.dockerignore`.
- Model: `claude-haiku-5-5` (override `MEDBOOK_LLM_MODEL`), effort `low` (`MEDBOOK_LLM_EFFORT`).
  Price: $0.10 in / $0.50 out per million tokens. One booking chat is about $0.003 to $0.01.
- **Budget is about $5 in total.** Never start a paid run (simulate.py, load test, many chat_cli calls) without the
  user saying yes, and say what it will cost first. Tests never call the API.

## How to run

```bash
cd backend
pip install -r requirements.txt            # + pip install torch transformers sentencepiece for XLM-R
cp .env.example .env                       # then paste the key
python check_llm.py                        # one tiny request, ~$0.0001: OK or what is wrong with the key
python clinic_db.py --reset                # demo DB: 16 doctors, 6 seed bookings (MB-1042, MB-7781, ...)
uvicorn main:app --port 8000               # http://localhost:8000/api/health  ("dm": "llm")
python chat_cli.py --debug                 # terminal chat with tool calls and token counts

cd ../frontend && npm install && npm run dev   # http://localhost:3000, doctors /doctor, admin /admin (logins in DEMO.md)
docker compose up --build                  # full stack: PostgreSQL, Redis, reminders worker (see DEPLOY.md)
```

## Tests and evaluation

```bash
cd backend
python -m pytest -q                        # free; Claude is replaced by a scripted fake (tests/test_llm_agent.py)
python emergency_check.py                  # free; safety layer recall / false alarms, LLM stubbed
python route_eval.py                       # free; department routing accuracy
python simulate.py --n 30                  # PAID: simulated patients vs the Claude agent, ~$0.10-0.30, --max_usd 1
python simulate.py --n 30 --freeform       # PAID: same with free-form openers
```

`tests/conftest.py` fixes the clock (Mon 23 Nov 2026 09:00 PKT, `MEDBOOK_NOW`), uses a throwaway SQLite DB, sets
`MEDBOOK_NO_DOTENV=1` and removes `ANTHROPIC_API_KEY`, so tests never read the real key or spend credit.

## Files

| Path | What |
| --- | --- |
| `backend/main.py` | FastAPI routes: chat, voice, tts, doctors, appointments, staff `/api/admin/*` |
| `backend/portal.py` | logins (HMAC tokens, PBKDF2, demo `admin`/`admin123`, doctors `first.last`/`doctor123`), doctor portal `/api/doctor/*`, admin management `/api/admin/*` (hospitals, doctors, weekly hours, leave, booking status) |
| `backend/llm_agent.py` | Claude agent: system prompt, tool schemas, providers, guards, `make_dialogue_manager` |
| `backend/guards.py` | YES_RE / NO_RE, ROUTE_CONF_MIN, XLMR_OVERRIDE_CONF, `department_from_name` (shared by the agent and eval scripts) |
| `backend/directory.py` | synthetic hospital directory (17 hospitals incl. MedBook Clinic, 115 doctors), Lahore areas, haversine |
| `backend/local_env.py` | loads `backend/.env` |
| `backend/check_llm.py` | key check |
| `backend/nlu.py` | XLM-R / baseline engines + rule layer; `parse()` returns intent, department, slots, `rules` |
| `backend/normalize.py` | Urdu/Roman date and time parsing (kal, parson, agle somwar, saade 9, Zuhr ke baad) |
| `backend/routing.py` | keyword backstop for symptom -> department, child age rule (12 or under -> pediatrics) |
| `backend/clinic_db.py`, `db.py` | schedule, bookings, reminders, hospitals; SQLite or PostgreSQL. `doctors()` = MedBook Clinic only unless `hospital_id` |
| `backend/sessions.py` | per-chat state (`LLMState`, pickled) in memory or Redis |
| `backend/replies.py` | fixed texts the code shows (confirmation summaries, booked/cancelled, 1122, formatting) |
| `backend/voice.py`, `voice_eval.py` | Whisper speech-to-text, MMS-TTS Urdu speech, voice evaluation |
| `backend/reminders.py` | SMS reminders (log / webhook / Twilio) |
| `backend/simulate.py`, `emergency_check.py`, `route_eval.py` | evaluation scripts |
| `frontend/app/page.tsx`, `frontend/app/doctor/`, `frontend/app/admin/`, `frontend/components/` | patient chat (+ Under the hood drawer); doctor portal; admin dashboard; shared UI, icons, API helpers (no UI library: one `globals.css`) |
| `data_gen/` | dataset generator (`schema.py` labels, `templates.py`, `lexicons.py`, `audit_labels.py`) |
| `data/dataset_v2/` | current dataset: train 6,238 / val 924 / test 1,453 / free-form 145 / 600 dialogues |
| `models/` | `baseline.py`, `train_xlmr.py` (+ Colab notebook), `predict_xlmr.py`, `llm_eval.py` |
| `results/` | scores: `baseline_v2/`, `xlmr_v2_main/`, `xlmr_v2/`, `xlmr_final/model` (weights in parts), `llm_compare/`, `voice_eval/`, `dialogue_sim/` |
| `docs/` | proposal, final report (`MedBook_Final_Report.docx`, built from `docs/report_src/` with `node build_report.js`), figures |
| `real_test/` | template + guide for collecting real patient messages |
| `loadtest/` | Locust load test (paid with Claude: keep it tiny, see DEPLOY.md) |
| `README.md`, `DEMO.md`, `DEPLOY.md` | dataset and model results; how to run and evaluate; deployment |

## Data and labels

14 intents, 9 slot types (DOCTOR, DEPARTMENT, DATE, TIME, PATIENT_NAME, PHONE, AGE, SYMPTOM, APPOINTMENT_ID),
8 departments (general_physician, cardiology, dermatology, ent, gastroenterology, orthopedics, gynecology,
pediatrics). Rows are JSONL with `text`, `tokens`, BIO `tags`, `spans`, `intent`, `department`, `script`
(roman / urdu / mixed), `source` (template / noise / freeform). Test templates never appear in train.
Headline NLU result (free-form set): XLM-R 0.83 intent acc vs baseline 0.66.

## Conventions

- Python 3.10+, plain modules in `backend/` (no package), scripts insert their own `sys.path`.
- Bot replies follow the user's script: mostly Urdu script gets Urdu script, everything else Roman Urdu.
- Any fact about doctors, slots, fees or bookings must come from a tool / the DB, never from the prompt.
- New safety rules go in code (llm_agent.py guards or nlu.py rules), not only in the system prompt.
- Keep the system prompt and tool list byte-stable between calls (prompt caching); put per-turn data in `<context>`.
- Tests must not need a key: use the `Scripted` fake provider pattern in `tests/test_llm_agent.py`.
- Numbers in docs and the report must come from files in `results/`; say when a number is from an older run.
- Doctor leave (`leave` table) and `doctors.active = 0` remove slots in `Clinic.free_slots`, so the agent never offers
  them. Booking statuses: booked, cancelled, completed, no_show (only `booked` holds a slot).
- Git: work on a branch, open a PR; never commit `.env`, model weights over 95 MB (use `scripts/split_weights.sh`).
