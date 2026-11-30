"""Code-level helpers shared by the LLM agent (llm_agent.py) and the evaluation scripts.

These are deliberately NOT left to the LLM:
  YES_RE / NO_RE         decide in code whether the user's message is a yes before anything is written
  ROUTE_CONF_MIN         below this XLM-R department confidence, the routing hint is General Physician
  department_from_name   'skin specialist' / 'دل کے ڈاکٹر' / 'ENT' -> department key (lexicon + keywords)
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "data_gen"))
from lexicons import DEPARTMENT_NAMES  # noqa: E402

ROUTE_CONF_MIN = 0.40          # below this, route to General Physician instead of a specialist

YES_RE = re.compile(r"^\W*(ji|jee|g|haan|han|haa|ha|yes|yeah|yep|ok|okay|theek|thik|thk|sahi|done|kar do|kar dein|"
                    r"zaroor|bilkul|confirm|جی|ہاں|ٹھیک|درست|بالکل|ضرور|صحیح|اوکے)\b", re.I)
NO_RE = re.compile(r"^\W*(nahi|nai|nhi|nahin|no|nope|mat|na|cancel karo rehne do|rehne do|نہیں|نا|مت|رہنے دیں)\b", re.I)


def department_from_name(value):
    """'skin specialist' / 'دل کے ڈاکٹر' / 'ENT' -> department key, from the lexicon plus keywords."""
    v = value.lower().strip()
    for key, by_style in DEPARTMENT_NAMES.items():
        for names in by_style.values():
            for n in names:
                if n.lower() == v or (len(n) > 3 and n.lower() in v):
                    return key
    keywords = [
        ("cardiology", r"dil|heart|cardio|دل|قلب"), ("dermatology", r"skin|jild|derma|جلد|سکن"),
        ("ent", r"\bent\b|kaan|naak|gala|throat|کان|ناک|گلے|(ای )?این ٹی"),
        ("gastroenterology", r"pait|pet\b|gastro|maid|stomach|پیٹ|معد|گیسٹرو"),
        ("orthopedics", r"haddi|bone|ortho|jor|ہڈی|ہڈیوں|آرتھو"),
        ("gynecology", r"gyn|lady|aurat|women|گائنی|لیڈی|خواتین"),
        ("pediatrics", r"bach|child|pedia|kids|بچوں|بچے|چائلڈ"),
        ("general_physician", r"general|\bgp\b|aam|family|medicine|physician|جنرل|عام|فیملی|میڈیسن"),
    ]
    for key, pat in keywords:
        if re.search(pat, v):
            return key
    return None
