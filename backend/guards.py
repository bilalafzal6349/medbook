"""Code-level helpers shared by the LLM agent (llm_agent.py) and the evaluation scripts.

These are deliberately NOT left to the LLM:
  YES_RE / NO_RE         decide in code whether the user's message is a yes before anything is written
  ROUTE_CONF_MIN         below this XLM-R department confidence, the routing hint is General Physician
  XLMR_OVERRIDE_CONF     XLM-R decides something on its own only at this confidence or above
  department_from_name   'skin specialist' / 'دل کے ڈاکٹر' / 'ENT' -> department key (lexicon + keywords)
  DONT_KNOW_RE / CONFUSED_RE / STOP_RE   the patient cannot answer, is lost, or wants to stop
  looks_like_name        'nahi pata', 'kya hua', 'no' are never booked as a patient's name
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "data_gen"))
from lexicons import DEPARTMENT_NAMES  # noqa: E402

ROUTE_CONF_MIN = 0.40          # below this, route to General Physician instead of a specialist
# XLM-R is a hint to the LLM, never a gate. Only at or above this confidence may its output decide something
# in code on its own (today: an XLM-R "confirm" counts as the user's yes even when YES_RE does not match).
XLMR_OVERRIDE_CONF = 0.90

YES_RE = re.compile(r"^\W*(ji|jee|g|haan|han|haa|ha|yes|yeah|yep|ok|okay|theek|thik|thk|sahi|done|kar do|kar dein|"
                    r"zaroor|bilkul|confirm|جی|ہاں|ٹھیک|درست|بالکل|ضرور|صحیح|اوکے)\b", re.I)
NO_RE = re.compile(r"^\W*(nahi|nai|nhi|nahin|no|nope|mat|na|cancel karo rehne do|rehne do|نہیں|نا|مت|رہنے دیں)\b", re.I)

# "nahi pata", "pata nahi", "yaad nahi", "don't know": the patient cannot answer the pending question
DONT_KNOW_RE = re.compile(
    r"\b(nahi|nai|nhi|nae|nahin|ni)\s*(pata|pta|patta|maloom|malum|maloum|yaad|yad)\b"
    r"|\b(pata|pta|patta|maloom|malum|yaad|yad)\s*(nahi|nai|nhi|nae|nahin|ni)\b"
    r"|\bdon'?t know\b|\bdont know\b|\bidk\b|\bno idea\b|\bnot sure\b"
    r"|نہیں پت|پتا نہیں|پتہ نہیں|معلوم نہیں|یاد نہیں|نہیں معلوم", re.I)
# "kya hua?", "kea ho gea ha", "samjha nahi", "kya matlab", "ye kea kr raha ha": the patient is lost
CONFUSED_RE = re.compile(
    r"\b(kya|kia|kea|kiya|kyaa|ky)\s+(hua|huwa|hoa|howa|ho\s*g[ae]+[iy]?a|hogaya|hogya|hogea|matlab|mtlb|"
    r"kar\s*rah[aei]|kr\s*rah[aei]|keh\s*rah[aei]|bol\s*rah[aei]|pooch\s*rah[aei]|puch\s*rah[aei])"
    r"|\b(samajh?|samjh?|samaj)\s*(a|i|aya|aaya|ai)?\s*(nahi|nai|nhi|nae|nahin|ni)\b"
    r"|\b(samjha|samjhi|samjhe)\s*(nahi|nai|nhi|nae|nahin|ni)\b|\bsamjhao\b|\bsamjha\s*(do|dein|den)\b"
    r"|^\W*what\W*$|\bhuh\b|\bconfused\b|\bi don'?t understand\b|^\s*\?+\s*$"
    r"|کیا ہوا|سمجھ نہیں|سمجھا نہیں|کیا مطلب|کیا کر رہے", re.I)
# "rehne do", "chhoro", "shuru se", "restart": stop the current task
STOP_RE = re.compile(r"\b(rehne do|rehne dein|rehnay do|chhoro|chhodo|chodo|chor do|chhor do|band karo|"
                     r"start over|restart|shuru se|dobara shuru|stop)\b|رہنے دیں|رہنے دو|چھوڑ دیں|دوبارہ شروع", re.I)


def looks_like_name(value):
    """'nahi pata', 'kya hua', 'no', '???', digits are never a patient's name."""
    v = (value or "").strip()
    if len(v) < 2 or not re.search(r"[^\W\d_]", v) or re.search(r"\d", v):
        return False
    if DONT_KNOW_RE.search(v) or CONFUSED_RE.search(v) or STOP_RE.search(v):
        return False
    if NO_RE.search(v) and len(v.split()) <= 2:
        return False
    return True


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
