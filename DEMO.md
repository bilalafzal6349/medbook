# MedBook chatbot: run the demo

Text chat in Urdu script, Roman Urdu and English, with department routing and real booking, cancel and
reschedule against a SQLite clinic schedule. **Claude Haiku 5.5 runs every conversation** as a tool-calling agent;
the fine-tuned XLM-R model parses each message first and its output is given to Claude as hints. Optional voice: speak Urdu (Whisper) and hear the answer (MMS-TTS).
For the full stack (PostgreSQL, Redis, Docker, reminders, staff page at `/admin`) see [`DEPLOY.md`](DEPLOY.md).

```
browser (Next.js, :3000) ──/api/*──▶ FastAPI (:8000) ──▶ NLU: XLM-R, or baseline if no weights
                                                     ├─▶ safety layer: emergency keyword → fixed 1122 advice on top (LLM still called)
                                                     ├─▶ Claude Haiku agent (llm_agent.py) ──tools──▶ clinic_db
                                                     │     guards in code: real slots only, yes-before-write,
                                                     │     no invented MB numbers
                                                     └─▶ SQLite: departments, hospitals, doctors, duty hours, appointments
```

## 1. Backend (Python 3.10+)

```bash
cd medbook/backend
python -m venv .venv
# Windows: .venv\Scripts\activate      macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env                 # Windows: copy .env.example .env
#   open backend/.env and paste your key:  ANTHROPIC_API_KEY=sk-ant-...
python check_llm.py                  # one tiny request (about $0.0001): says OK or what is wrong with the key
python clinic_db.py --reset          # builds data/clinic.db with 16 doctors and 6 seed bookings
uvicorn main:app --port 8000
```

`backend/.env` is git-ignored, so the key never goes to GitHub. `local_env.py` loads it when the backend or any
script starts (a key exported in the shell wins over the file). Without a key the backend still starts, the staff
pages work, and `/api/chat` answers 503 with these steps; the UI shows "Agent: no API key".

The first start trains the baseline NLU from `data/dataset_v2` (about 30 seconds) and caches it in `.cache/`.
Check it is up: http://localhost:8000/api/health shows `"nlu_engine": "baseline"` or `"xlmr"`.

**XLM-R is used automatically.** The backend loads the newest `results/*/model` folder that has weights
(`joint_xlmr.pt`, or `joint_xlmr_fp16.pt.part0`, `part1`, ... as shipped in `results/xlmr_v2/model/` (v2, current) and `results/xlmr_final/model/` (v1)), so you only need
`pip install torch transformers sentencepiece` (the CPU build of torch is enough). Loading takes about 10 seconds and
each message about 30 ms on CPU. The first load downloads the `xlm-roberta-base` config from Hugging Face (internet
once). Point at another folder with `MEDBOOK_MODEL_DIR`, or force the baseline with `MEDBOOK_NLU=baseline`.

**No web UI needed for a quick try:** `python chat_cli.py --debug` chats in the terminal and prints what the
model understood, every tool call Claude made, and the guards that fired.

### How the Claude agent works (`llm_agent.py`)

XLM-R still parses every message first, and Claude gets its intent, department, slots (with dates already
resolved by `normalize.py`) and the keyword routing hint inside a `<context>` block. XLM-R is a **hint, not a gate**:
Claude always gets the patient's own words, the context marks XLM-R "low confidence" below 0.90, and the keyword
routing hint is added even when XLM-R got the intent wrong. XLM-R decides something alone only at 0.90 or above (an
XLM-R "confirm" without a yes word). Turns where XLM-R and Claude disagree (task or department) are written to
`backend/data/xlmr_llm_disagreements.jsonl` (`MEDBOOK_DISAGREEMENT_LOG`, `off` to disable), so you can count how
often XLM-R alone would have sent the patient the wrong way.

Claude then talks to the patient and calls tools: `search_slots`, `list_doctors`, `find_nearby_doctors`,
`hospital_doctors`, `find_appointment`, `clinic_info`, `propose_booking` / `propose_cancel` / `propose_reschedule`
and `confirm_pending`. The code keeps these guards, whatever Claude says:

- An emergency keyword puts the fixed 1122 advice at the top of the reply. Claude still reads the message (a wrong
  keyword hit can no longer swallow the real question) and is told not to book if it is a real emergency.
- A booking can only use a `slot_id` that `search_slots` returned in this chat and that is still free.
- Writing is two steps. `propose_*` checks the request (valid phone, booking exists and is not past, same
  department for a reschedule), and the system always shows the user a fixed summary. `confirm_pending` writes only
  if the user's very next message is a yes (`guards.py` yes/no rules, or XLM-R "confirm").
- Any MB-xxxx number in the reply that is not in the database is removed. The real number from the insert is
  always added to the reply.
- If the API call fails (no network, no credit), the user gets a "try again" reply and the turn is dropped.

| Setting (`backend/.env`) | Default | Meaning |
| --- | --- | --- |
| `ANTHROPIC_API_KEY` | none, required | from console.anthropic.com > API keys |
| `MEDBOOK_LLM_MODEL` | `claude-haiku-5-5` | $0.10 / $0.50 per million tokens in / out |
| `MEDBOOK_LLM_EFFORT` | `low` | thinking effort; low keeps replies fast and cheap |

**Cost.** A full booking chat is about 5 user turns and 8 to 12 Claude calls, roughly $0.003 to $0.01 on Haiku 5.5.
With $5 of credit that is several hundred demo chats. `python chat_cli.py --debug` prints the tokens used so far.

The side panel shows the XLM-R output, every tool call with its result, and the guards that fired.

### Doctors near the patient, and other hospitals (`directory.py`)

Besides MedBook Clinic (16 doctors) the database holds a **synthetic** directory of 16 more Lahore hospitals with
99 doctors: area, approximate coordinates, rating, experience, fee and duty hours, made with a fixed random seed.
Their slots are computed and booked like the clinic's own, with the same guards.

- "Mujhe nazdeek achha doctor chahiye": Claude asks the patient's area and **how many km** they can travel, then
  calls `find_nearby_doctors`. Doctors inside the radius are ranked by `rating - 0.1 x km` (one rating point is worth
  10 km), doctors with a free slot this week first. The first one is suggested first, with hospital, distance,
  rating and next free time (bookable slot_id). Nobody in the radius: the nearest ones outside it.
- "Defence Family Hospital mein kaun se doctor hain?": `hospital_doctors` lists every relevant doctor there with
  days, hours, rating, fee and up to 3 free slots.
- The chat page has a **Location** button (browser GPS) as an alternative to typing the area. `GET /api/hospitals`
  lists the directory. Search, list and the staff page still default to MedBook Clinic.

## 2. Frontend (Node 18.18+)

```bash
cd medbook/frontend
npm install
npm run dev                          # http://localhost:3000
```

The Next.js server forwards `/api/*` to `http://127.0.0.1:8000` (change with `BACKEND_URL`), so only
one address is opened in the browser. Three pages (screenshots in `docs/screenshots/ui/`):

| Page | Who | Login (demo) | What |
| --- | --- | --- | --- |
| `/` | patients | none | chat in Urdu / Roman Urdu / English, mic, location for "doctor near me", quick-action cards, a booking card with the MB number after a yes, Yes/No buttons when the bot asks to confirm. The bug button opens **Under the hood**: XLM-R intent/department/slots, Claude's tool calls, guards, dialogue state, and the bookings table. |
| `/doctor` | each doctor | `ahmed.raza` / `doctor123` (any doctor: `first.last`) | today's patients with Done / No-show, all appointments (upcoming / past), weekly schedule, days off (chutti: the assistant stops offering that day), profile and weekly hours, change password. A doctor only ever sees their own bookings. |
| `/admin` | clinic staff | `admin` / `admin123` | overview (bookings next 7 days, by department), all bookings with search and filters (cancel, mark done), day planner per hospital, doctors (add / edit / switch off, weekly hours, days off, reset password), hospitals (add / edit), SMS reminders, reset demo DB. |

Change the demo passwords with `MEDBOOK_ADMIN_PASSWORD` / `MEDBOOK_DOCTOR_PASSWORD` and set `MEDBOOK_SECRET` (signs the
login tokens; without it logins end when the backend restarts). Logins and the staff API are in `backend/portal.py`.

## 3. Voice (optional): speak Urdu, hear the answer

```bash
pip install faster-whisper "av<16" soundfile   # av 16+ breaks faster-whisper 1.2 audio decoding
# spoken replies also need torch + transformers, already installed for XLM-R
set MEDBOOK_VOICE_PRELOAD=1          # Windows (macOS/Linux: export ...). Loads both models at startup
uvicorn main:app --port 8000
```

Press **Mic**, speak, press **Stop** (it stops by itself after 30 s). The transcript appears as your message with
the Whisper model and timing under it, the bot answers as usual, and the answer is read aloud. Every Urdu-script bot
message has a 🔊 button, and "speak replies" in the header turns the automatic reading off.
The first run downloads Whisper large-v3-turbo (about 1.6 GB) and the Urdu voice (about 150 MB) once.

How it works (`backend/voice.py`):
- **Speech to text:** faster-whisper, int8 on CPU, language forced to Urdu (`MEDBOOK_WHISPER_LANG=ur`), because
  left to detect it Whisper often writes spoken Urdu in Hindi script, which the NLU cannot read. Spoken Urdu comes
  out in Urdu script, so Claude answers in Urdu script too.
- **Clinic vocabulary prompt:** a short Urdu prompt with clinic words and the 16 doctor names from the database
  nudges spelling (ڈاکٹر, not داکتر). `MEDBOOK_WHISPER_PROMPT=0` turns it off.
- **Transcript cleanup**, so the existing NLU rules still fire: Urdu digits to 0-9; four or more spoken digits
  ("صفر تین صفر صفر ...") to a number; "ایم بی 1042" to `MB-1042`; a phone number split in groups joined
  up; a misheard doctor name after "ڈاکٹر" snapped to the closest real name ("ڈاکٹر شازی کون" to
  "ڈاکٹر شازیہ کنول"; it changed none of the 4,139 typed Urdu messages in the dataset); Whisper's YouTube-style
  inventions on silence ("سبسکرائب", "دیکھنے کا شکریہ") dropped.
- **Spoken replies:** Meta MMS-TTS for Urdu (`facebook/mms-tts-urd-script_arabic`), offline on CPU, about 0.5 s
  per sentence. Before speaking, numbers become words (`10:30` to "دس بج کر تیس منٹ", `MB-1042` and phone numbers
  digit by digit), and Latin words become Urdu letters. Roman Urdu replies are not spoken, since the voice reads
  only Urdu script. `MEDBOOK_TTS=0` turns it off.
- **API:** `POST /api/voice` (multipart `audio` + `session_id`; webm, ogg, m4a, mp3 or wav) returns the transcript,
  the raw Whisper text and timing, plus everything `/api/chat` returns. `POST /api/tts {text}` returns `audio/wav`.

![Voice turn in the demo](results/demo_screens/voice.png)

### How well it hears (`voice_eval.py`)

Three test sets. **FLEURS** is 100 clips of real people reading Urdu sentences (Google's FLEURS `ur_pk` test
split): real voices, but news-style text. **Synthetic clinic** is 150 held-out Urdu-script messages from the dataset
(42 free-form + 108 test-template rows, every intent) spoken by the MMS voice, clean and with room noise at 10 dB
SNR. Because these are labelled, we can also check what matters for the bot: does the NLU (XLM-R + rules + keyword
routing, exactly as the agent gets them) still get the intent and the department from the transcript?
Typed, the same 150 messages score 94.7% intent and 97.9% department (47 routed messages). WER and CER are computed
after removing punctuation and diacritics, unifying letter variants and writing digits as words. Speed is on a
4-core cloud CPU, no GPU.

| Whisper (int8, CPU) | FLEURS real speech WER | CER | Clinic clips WER | Intent from voice | Department from voice | Emergencies caught | Seconds per clinic message |
| --- | --- | --- | --- | --- | --- | --- | --- |
| tiny | 65.5% | 30.0% | 61.5% | 61.3% | 40.4% | 11/12 | 1.0 |
| base | 50.3% | 21.6% | 52.7% | 65.3% | 51.1% | 11/12 | 1.2 |
| small | 37.2% | 14.7% | 38.4% | 72.7% | 51.1% | 11/12 | 3.8 |
| medium | 28.2% | 11.1% | 26.7% | 78.0% | 63.8% | 12/12 | 5.8 |
| **large-v3-turbo (default)** | **21.4%** | **7.9%** | 29.4% | 78.0% | 70.2% | **12/12** | 5.1 |
| large-v3-turbo + doctor names and name snapping (as the app runs) | | | 29.8% | **78.7%** | **76.6%** | **12/12** | 5.5 |

| Same, with room noise (10 dB SNR) | Clinic clips WER | Intent from voice | Department from voice | Emergencies caught |
| --- | --- | --- | --- | --- |
| tiny | 86.0% | 32.0% | 21.3% | 9/12 |
| base | 68.0% | 44.7% | 38.3% | 10/12 |
| small | 50.5% | 71.3% | 44.7% | 11/12 |
| large-v3-turbo, as the app runs | 41.2% | 74.7% | 59.6% | 12/12 |

The clinic-vocabulary prompt on small: WER 41.0% without, 38.4% with. Adding doctor names and snapping on small:
intent 72.7% to 76.7%, department 51.1% to 61.7%.

What this shows:
- **large-v3-turbo is the right default.** On real speech it makes 42% fewer word errors than small and 24% fewer
  than medium, at about the same speed as medium. On a weak laptop use `MEDBOOK_WHISPER=small` (about 4 s per message,
  much less memory); tiny and base are not usable for Urdu.
- **Emergencies survive voice.** Every spoken emergency in the set still triggered the 1122 advice with
  large-v3-turbo, clean and noisy, because the emergency keywords are short, common words that Whisper gets right.
- **Department routing suffers most** (97.9% typed, 76.6% spoken). Most failures are one misheard symptom word
  (پیٹ heard as پیپ, جلد as ڈیڑھ, حمل as ہمیل). The bot is still safe here: a weak department goes to the
  General Physician, and the user sees the transcript and can correct it.
- **Synthetic numbers are a pessimistic bound for clean speech but not proof.** The MMS voice is robotic and
  slurs words together (کل دل heard as کلدل), which a person would not do; on the FLEURS real voices large-v3-turbo
  does far better (21% WER) than on the synthetic clips (30%). Real patients will also speak Roman-Urdu-style
  sentences with English words, which neither set covers.
- **The honest test is your own recordings.** `data/voice_recordings/refs.tsv` lists 30 clinic sentences with labels
  (every intent, numbers, booking numbers, doctor names). Record them on a phone from 5 to 10 people, put the files
  next to `refs.tsv`, and run `python voice_eval.py --set recordings --dir ../data/voice_recordings --models large-v3-turbo small`.

```bash
cd medbook/backend
python voice_eval.py --build                                  # rebuild the 150 synthetic clips (data/voice_eval_v1/)
python voice_eval.py --set synthetic --models large-v3-turbo small --doctors    # clean + 10 dB noise
python voice_eval.py --set fleurs --n 100 --models large-v3-turbo small --prompt off   # downloads 150 MB once
```

Results go to `results/voice_eval/`: `synthetic.json` and `fleurs.json` with every run, and one
`*_transcripts.jsonl` per run with each reference next to what Whisper heard.
Full results on this machine took about 3 hours of CPU; one model on one set takes 10 to 25 minutes.

## 4. Tests and evaluation

```bash
cd medbook/backend
python -m pytest -q                  # all tests, free: Claude is replaced by a scripted fake, no key needed
python simulate.py --n 30            # Claude agent, simulated users: about $0.10-0.30, hard stop at --max_usd 1
python simulate.py --n 30 --freeform # same with free-form openers (harder)
python emergency_check.py            # 1122 recall and false alarms of the agent's safety layer (free, no API calls)
python route_eval.py                 # department routing accuracy: model only vs model + keyword backstop (free)
```

### Department routing (`route_eval.py`)

Routing is decided as the routing hint given to Claude is built: doctor name, then department name, then the symptom. The
symptom step now combines the model with a keyword backstop (`routing.py`): organ and complaint words in Urdu script,
Roman Urdu and English, plus an age rule for children. It was added because XLM-R sent natural Urdu-script symptoms to
the wrong department with full confidence (for example "گلے میں درد ہے اور بخار" went to cardiology; it now goes to ENT).

| XLM-R department accuracy | Model only | Model + keywords |
| --- | --- | --- |
| Free-form, all (56 routed messages) | 91.1% | **98.2%** |
| Free-form, Urdu script (19) | 84.2% | **94.7%** |
| Free-form, Roman Urdu (25) | 92.0% | **100%** |
| Free-form, mixed (12) | 100% | 100% |
| Test templates, clean labels (394) | 99.5% | **100%** |
| Validation templates (360) | 100% | 100% |

On free-form messages the keywords changed 4 answers and all 4 were fixes. With the baseline NLU they changed 6, with
5 fixes and 1 new error.

**Dataset bug found on the way.** Templates of the form "{CHILD} ki umar {AGE} hai" draw any age from the lexicon,
so rows like "my younger brother, age 45" are labelled pediatrics: 46 train rows (templates boo_r22, boo_u13, boo_m10,
des_r13) and 26 test rows (des_u08, des_m07). The age rule routes a stated adult age away from pediatrics, so on the raw
test labels accuracy shows 93.8%; leaving those 26 rows out gives 100%. Fix the generator so a CHILD phrase only gets an
age of 12 or under (`data_gen/generate.py`), and regenerate before the final training run.

**Caveat for the report.** I had seen some free-form failures before writing the keyword lists, so the free-form gain is
optimistic. The 100 to 200 real messages you collect are the fair test of this fix.

### Whole dialogues (`simulate.py`)

`simulate.py` plays a cooperative user with a goal (book 70%, cancel 15%, reschedule 15%) who talks to the Claude
agent, and judges success in the database, not in the bot's words. Openers are real held-out test rows (or the
free-form set with `--freeform`); short answers ("kal", "Ali", "0300...") come from test rows too. Claude tells the
simulator what it is waiting for through the `awaiting` field of its JSON reply. The script records task success
by task and script, turns, turn time, Claude calls, tokens, invented booking numbers (should be 0) and the exact cost
in USD, and stops once `--max_usd` is spent.

```bash
python simulate.py --n 30                        # about $0.10-0.30 on Haiku 5.5 -> ../results/dialogue_sim/<engine>_llm.json
python simulate.py --n 30 --freeform             # about $0.10-0.30 -> <engine>_llm_freeform.json
```

With $5 of credit, keep it to these two runs (under $1 together) plus the demo. With 30 dialogues per line, one
dialogue is 3.3 points, so report the numbers with that caveat.

Read the results with care. The simulated user answers in template language and always cooperates, so these are
upper bounds that show the parts work together, not a measure of real-patient success. Claude's strength is messages
nobody planned for (several requests in one message, changing your mind, side questions), which the simulator does
not produce. Try those by hand in the demo and save the transcripts.

Safety (`emergency_check.py`, free: it runs the agent's code-level safety layer with Claude stubbed out, so it
measures what the code guarantees before Claude is even called. Baseline NLU result:
`results/dialogue_sim/emergency_baseline_agent.json`; the XLM-R numbers come from `emergency_xlmr.json`, run with the
same keyword stop and emergency-intent rule. Re-run with XLM-R installed to refresh it): every held-out emergency message gets the 1122 advice with
XLM-R (37/37 template, 8/8 free-form), while the baseline misses 1 of 8 free-form ones. False alarms on free-form
non-emergencies are 3.6% with XLM-R and 0.7% with the baseline. Failed dialogues are saved next to the scores
(`results/dialogue_sim/*_failures.jsonl`), and every routing change is listed in `results/dialogue_sim/routing_*.json`.

**Claude's own emergency check.** Keywords and XLM-R cannot catch every way a patient describes an emergency
("ammi ka chehra ek taraf latak gaya hai"), so Claude also judges every message and sets an `emergency` flag in its
JSON answer. When it is true, the code puts the same fixed 1122 advice on top, drops any pending booking and ends
the task, even with no keyword. The keyword alert stays as a safety net (it is shown even if Claude says false), and
every mismatch between keyword/XLM-R and Claude is written to the disagreement log. `emergency_check.py` still
measures only the code layer (Claude stubbed), so its numbers are a lower bound.

**Health and clinic questions only.** Claude's JSON answer also has an `off_topic` flag. For anything not about
health, medical care or the clinic (coding, homework, politics, cricket, general knowledge, ...) the code shows a
fixed polite refusal in the patient's script instead of Claude's text, and a booking in progress stays where it was
(the refusal reminds what is still needed). Greetings, answers to the bot's questions and simple visit questions
("test se pehle khali pait aana hai?") are in scope; an emergency always wins over off-topic.

**Model-only emergencies.** When the keyword rules fire (behosh, saans nahi aa rahi, zeher, ...) the 1122 advice is
put at the top of the reply in code, any pending booking is dropped, and Claude is told it was shown and must not book
if it is urgent now. When only XLM-R says emergency, the same advice is put in front of Claude's reply, and Claude may
still help book in case it is not urgent. Without this, XLM-R's false alarms
(for example "khana hazam nahi hota") were dead ends.

## 5. A 5-minute script for the mid evaluation

1. `salam, mujhe kal skin specialist ko dikhana hai` → `subah` → `2` → `Ali Raza` → `0300-1234567` → `ji haan`.
   Booking appears in the Appointments tab with its MB number.
2. New chat: `mere bete ko 3 din se bukhar hai`. Routed to Pediatrics from the symptom and the word "bete".
3. New chat, Urdu script: `مجھے کل دل کے ڈاکٹر سے ملنا ہے` → `صبح دس بجے` → `میرا نام فاطمہ نور ہے` →
   `03211234567` → correct it at the confirmation: `نہیں، پرسوں کر دیں` → `جی ہاں`.
4. `MB-1042 cancel karni hai` → `haan`. Then `MB-7781 ko reschedule karna hai` → `agle somwar` → `subah` → `1` → `haan`.
5. `Dr Kamran kab baithte hain?` (answered from the duty table, with the next free slot).
6. Mid-booking, type `abbu behosh ho gaye hain`: the 1122 advice comes first and nothing is booked.
6b. New chat: `Johar Town ke qareeb dil ka achha doctor chahiye` → `5 km` → the nearest best cardiologist with
   distance, rating and next free time. Then `Defence Family Hospital mein kaun kaun se doctor hain?`.
7. Ask for a Sunday (`29 tareekh`): the bot says the clinic is closed and offers real alternatives.

Seed bookings for the demo: MB-1042, MB-2210, MB-0087, MB-3315, MB-4521, MB-7781 (dates are set relative to the
day the database is built). `python clinic_db.py --reset` restores them.

## How the agent decides (for the report)

Claude makes the conversational decisions; the points below are what the code and the tools enforce or give it.

- **Slots and order.** Booking needs department (or doctor), date, time, then patient name and phone. Availability
  is checked before asking for personal details, so nobody types their number for a slot that does not exist.
- **Routing.** Explicit doctor > named department (lexicon match) > symptom. For the symptom, organ/complaint keywords
  and a stated age (12 or under means pediatrics) decide when they point to one department; otherwise the model's
  department head decides, and below 0.40 confidence the bot routes to General Physician and says why.
- **Dates and times** (`normalize.py`): kal, parson, agle somwar, 25 tareekh, دو دسمبر, saade 9, paune 6,
  4 baje ke baad, Zuhr ke baad, shaam 6 se 7 ke beech. Hours 1 to 7 without am/pm mean pm (clinic hours).
- **No invented bookings.** Offers come only from free slots in the database, booking numbers only from inserts,
  and nothing is written without a "yes" to a summary. A unique index stops two sessions taking one slot.
- **Corrections.** Any slot can be changed at any time (`nahi, parson`, `time badal dein`): Claude searches again and
  proposes again, and a "no" at the summary never writes anything.
- **Rules on top of the model** (all logged in the trace): emergency keywords; phone and MB-xxxx regex; doctor
  names from the database; short yes/no words decide whether `confirm_pending` may write.
- **Replies** follow the user's script: mostly Urdu script gets Urdu, everything else gets Roman Urdu.

Files: `backend/normalize.py` (dates/times), `clinic_db.py` (schedule and bookings), `nlu.py` (engines and rules),
`routing.py` (symptom keywords), `llm_agent.py` (Claude agent, tools, guards), `guards.py` (yes/no and routing
constants), `replies.py` (fixed bot text: summaries, 1122), `main.py` (API), `voice.py` (speech in and out), `simulate.py`, `route_eval.py`, `emergency_check.py` and `voice_eval.py` (evaluation),
`frontend/app/page.tsx` (UI). Clinic address, phone and fees in `replies.py` / `clinic_db.py` are demo values.
