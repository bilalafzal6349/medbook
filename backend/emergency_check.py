"""Safety check: does the bot give the 1122 advice for every held-out emergency message, and how often
does it give it for messages that are not emergencies (false alarms)?

This tests the code-level safety layer of the Claude agent (llm_agent.py): an emergency keyword (or the
XLM-R emergency intent) puts the fixed 1122 advice at the top of the reply in code; the LLM is still
called after it (an alert, not a block). The check runs that layer with an LLM stub that only
answers "not an emergency", so it is free (no API calls) and measures exactly what the code guarantees.
Messages without a keyword would go on to Claude, whose own safety prompt is not counted here.

    python emergency_check.py        # uses whichever NLU engine the backend would load
"""
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("MEDBOOK_NOW", "2026-11-23T09:00")
os.environ["MEDBOOK_DISAGREEMENT_LOG"] = "off"   # the stub LLM's answers are not real disagreements
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from clinic_db import Clinic  # noqa: E402
from llm_agent import LLMDialogueManager, Step  # noqa: E402
from nlu import NLU  # noqa: E402

data = HERE.parent / "data" / "dataset_v2"
rows = [json.loads(l) for f in ("test.jsonl", "test_freeform.jsonl") for l in open(data / f, encoding="utf-8")]
clinic = Clinic(Path(tempfile.mkdtemp()) / "e.db")


class NoEmergencyLLM:
    """Stands in for Claude: always answers without the 1122 advice, so only the code layer can add it."""
    name, model = "stub", "stub"

    def chat(self, system, tools, messages):
        t = '{"reply": "Ji, bataiye.", "task": "none", "awaiting": "other"}'
        return Step(t, [], {"role": "assistant", "content": t}, {})

    def user_message(self, text):
        return {"role": "user", "content": text}

    def assistant_text(self, text):
        return {"role": "assistant", "content": text}

    def tool_results(self, pairs):
        return []


dm = LLMDialogueManager(NLU(clinic.doctors()), clinic, NoEmergencyLLM())
res = {}
for name, sel in (("test", "template"), ("freeform", "freeform")):
    sub = [r for r in rows if (r["source"] == "freeform") == (sel == "freeform")]
    emg = [r for r in sub if r["intent"] == "emergency"]
    other = [r for r in sub if r["intent"] != "emergency"]
    hit = sum("1122" in dm.handle(f"e{i}", r["text"])["reply"] for i, r in enumerate(emg))
    fa = sum("1122" in dm.handle(f"o{i}", r["text"])["reply"] for i, r in enumerate(other))
    res[name] = {"emergency_msgs": len(emg), "recall": round(hit / len(emg), 3),
                 "other_msgs": len(other), "false_alarm_rate": round(fa / len(other), 3)}
res["engine"] = dm.nlu.engine_name
res["layer"] = "code-level safety layer of llm_agent.py (keyword alert + XLM-R emergency intent), LLM stubbed"
print(json.dumps(res, indent=2))
out = HERE.parent / "results" / "dialogue_sim" / f"emergency_{dm.nlu.engine_name}_agent.json"
out.write_text(json.dumps(res, indent=2))
