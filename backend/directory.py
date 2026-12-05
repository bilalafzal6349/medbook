"""Hospitals and doctors around Lahore (synthetic demo data) and the geography to search them by distance.

MedBook Clinic (hospital 1, doctors 1-16) is the clinic the bot was built for. Patients also asked for "a good
doctor near me" and "all doctors at <hospital>", so the database also holds a directory of other hospitals,
each with its own doctors, duty hours, ratings and fees. Their free slots are computed and booked exactly like
the clinic's own (clinic_db.Clinic), so the same guards apply.

Everything here is SYNTHETIC: hospital names, doctors, ratings and fees are made up for the FYP demo (a fixed
random seed makes them the same on every machine). Area coordinates are approximate centres of real Lahore
neighbourhoods, good enough for "which hospital is closer".

    patient area ("Johar Town", "جوہر ٹاؤن", "defence") or browser GPS  ->  find_area / lat, lon
    distance                                                            ->  haversine_km
    ranking (llm_agent._t_find_nearby_doctors)                          ->  score = rating - 0.1 * km
"""
import math
import random
import re

MAIN_HOSPITAL_ID = 1
DIRECTORY_FIRST_DOCTOR_ID = 101     # clinic doctors keep ids 1-16
DISTANCE_PENALTY_PER_KM = 0.1       # one rating point is worth 10 km of travel

# key: (Roman name, Urdu name, lat, lon, aliases people type)
AREAS = {
    "gulberg": ("Gulberg", "گلبرگ", 31.5170, 74.3480, ["gulberg", "gulbarg", "liberty", "main boulevard"]),
    "dha": ("DHA (Defence)", "ڈیفنس", 31.4730, 74.4060, ["dha", "defence", "defense", "ڈی ایچ اے", "ڈیفنس"]),
    "johar_town": ("Johar Town", "جوہر ٹاؤن", 31.4690, 74.2730, ["johar town", "joher town", "johar", "جوہر"]),
    "model_town": ("Model Town", "ماڈل ٹاؤن", 31.4830, 74.3260, ["model town", "ماڈل"]),
    "iqbal_town": ("Allama Iqbal Town", "علامہ اقبال ٹاؤن", 31.5100, 74.2890, ["iqbal town", "allama iqbal town",
                                                                              "اقبال ٹاؤن"]),
    "township": ("Township", "ٹاؤن شپ", 31.4500, 74.3080, ["township", "town ship", "ٹاؤن شپ"]),
    "garden_town": ("Garden Town", "گارڈن ٹاؤن", 31.5030, 74.3250, ["garden town", "گارڈن"]),
    "faisal_town": ("Faisal Town", "فیصل ٹاؤن", 31.4800, 74.3040, ["faisal town", "فیصل ٹاؤن"]),
    "bahria_town": ("Bahria Town", "بحریہ ٹاؤن", 31.3680, 74.1830, ["bahria town", "bahria", "بحریہ"]),
    "samanabad": ("Samanabad", "سمن آباد", 31.5380, 74.2980, ["samanabad", "saman abad", "سمن آباد"]),
    "shadman": ("Shadman", "شادمان", 31.5390, 74.3300, ["shadman", "شادمان"]),
    "cantt": ("Cantt", "کینٹ", 31.5080, 74.3900, ["cantt", "cantonment", "کینٹ", "چھاؤنی"]),
    "wapda_town": ("Wapda Town", "واپڈا ٹاؤن", 31.4380, 74.2680, ["wapda town", "wapda", "واپڈا"]),
    "shahdara": ("Shahdara", "شاہدرہ", 31.6200, 74.2850, ["shahdara", "shahdra", "شاہدرہ"]),
    "anarkali": ("Anarkali / Mall Road", "انارکلی / مال روڈ", 31.5650, 74.3150, ["anarkali", "mall road",
                                                                               "انارکلی", "مال روڈ"]),
    "ichhra": ("Ichhra", "اچھرہ", 31.5300, 74.3160, ["ichhra", "ichra", "اچھرہ"]),
    "valencia": ("Valencia", "ویلنشیا", 31.4040, 74.2490, ["valencia", "ویلنشیا"]),
    "walled_city": ("Walled City (Andaroon)", "اندرون شہر", 31.5800, 74.3100, ["walled city", "andaroon", "androon",
                                                                               "اندرون"]),
}

# id: (Roman name, Urdu name, area, departments). Hospital 1 is MedBook Clinic; its doctors come from clinic_db.
HOSPITALS = [
    (1, "MedBook Clinic", "میڈبک کلینک", "gulberg", None),
    (2, "Gulberg Care Hospital", "گلبرگ کیئر ہسپتال", "gulberg",
     ["general_physician", "cardiology", "dermatology", "ent", "orthopedics"]),
    (3, "Johar Town Medical Complex", "جوہر ٹاؤن میڈیکل کمپلیکس", "johar_town",
     ["general_physician", "cardiology", "gastroenterology", "orthopedics", "pediatrics", "gynecology"]),
    (4, "Defence Family Hospital", "ڈیفنس فیملی ہسپتال", "dha",
     ["general_physician", "cardiology", "dermatology", "gynecology", "pediatrics", "ent", "gastroenterology"]),
    (5, "Model Town Health Centre", "ماڈل ٹاؤن ہیلتھ سینٹر", "model_town",
     ["general_physician", "pediatrics", "dermatology", "ent"]),
    (6, "Iqbal Town General Hospital", "اقبال ٹاؤن جنرل ہسپتال", "iqbal_town",
     ["general_physician", "orthopedics", "gastroenterology", "gynecology", "cardiology"]),
    (7, "Township Community Hospital", "ٹاؤن شپ کمیونٹی ہسپتال", "township",
     ["general_physician", "pediatrics", "gynecology", "orthopedics"]),
    (8, "Garden Town Women and Children Hospital", "گارڈن ٹاؤن زچہ بچہ ہسپتال", "garden_town",
     ["gynecology", "pediatrics", "general_physician"]),
    (9, "Canal View Medical Centre", "کینال ویو میڈیکل سینٹر", "bahria_town",
     ["general_physician", "cardiology", "orthopedics", "dermatology", "pediatrics"]),
    (10, "Samanabad City Hospital", "سمن آباد سٹی ہسپتال", "samanabad",
     ["general_physician", "ent", "gastroenterology", "pediatrics"]),
    (11, "Shadman Specialist Clinic", "شادمان سپیشلسٹ کلینک", "shadman",
     ["cardiology", "dermatology", "gastroenterology", "ent"]),
    (12, "Cantt Heart and General Hospital", "کینٹ ہارٹ اینڈ جنرل ہسپتال", "cantt",
     ["cardiology", "general_physician", "orthopedics"]),
    (13, "Wapda Town Hospital", "واپڈا ٹاؤن ہسپتال", "wapda_town",
     ["general_physician", "gynecology", "pediatrics", "orthopedics", "dermatology"]),
    (14, "Shahdara Welfare Hospital", "شاہدرہ ویلفیئر ہسپتال", "shahdara",
     ["general_physician", "pediatrics", "gynecology", "ent"]),
    (15, "Mall Road Medical Centre", "مال روڈ میڈیکل سینٹر", "anarkali",
     ["general_physician", "cardiology", "ent", "orthopedics", "gastroenterology"]),
    (16, "Valencia Health Clinic", "ویلنشیا ہیلتھ کلینک", "valencia",
     ["general_physician", "dermatology", "pediatrics"]),
    (17, "Faisal Town Medical Centre", "فیصل ٹاؤن میڈیکل سینٹر", "faisal_town",
     ["general_physician", "gastroenterology", "cardiology", "gynecology"]),
]

MALE = [("Ali", "علی"), ("Hassan", "حسن"), ("Imran", "عمران"), ("Faisal", "فیصل"), ("Zeeshan", "ذیشان"),
        ("Asad", "اسد"), ("Junaid", "جنید"), ("Omar", "عمر"), ("Haris", "حارث"), ("Yasir", "یاسر"),
        ("Shahid", "شاہد"), ("Khalid", "خالد"), ("Rizwan", "رضوان"), ("Fahad", "فہد"), ("Nabeel", "نبیل"),
        ("Salman", "سلمان"), ("Arif", "عارف"), ("Javed", "جاوید"), ("Aamir", "عامر"), ("Saad", "سعد")]
FEMALE = [("Ayesha", "عائشہ"), ("Maryam", "مریم"), ("Sadia", "سعدیہ"), ("Amna", "آمنہ"), ("Hira", "حرا"),
          ("Mehwish", "مہوش"), ("Samina", "ثمینہ"), ("Uzma", "عظمیٰ"), ("Nida", "ندا"), ("Sana", "ثنا"),
          ("Kiran", "کرن"), ("Rubina", "روبینہ"), ("Asma", "اسماء"), ("Bushra", "بشریٰ"), ("Fozia", "فوزیہ")]
SURNAMES = [("Khan", "خان"), ("Malik", "ملک"), ("Chaudhry", "چوہدری"), ("Sheikh", "شیخ"), ("Siddiqui", "صدیقی"),
            ("Awan", "اعوان"), ("Mirza", "مرزا"), ("Bhatti", "بھٹی"), ("Cheema", "چیمہ"), ("Rana", "رانا"),
            ("Ansari", "انصاری"), ("Hashmi", "ہاشمی"), ("Rizvi", "رضوی"), ("Gillani", "گیلانی"),
            ("Abbasi", "عباسی"), ("Zaidi", "زیدی"), ("Baig", "بیگ"), ("Saleem", "سلیم"), ("Nawaz", "نواز"),
            ("Tariq", "طارق")]

SHIFT_CHOICES = [(9, 13), (10, 14), (11, 15), (16, 20), (17, 21), (18, 22)]


def hospitals():
    """Hospital rows: id, names, area, approximate address, lat/lon (area centre + up to ~1 km), phone, rating."""
    rng = random.Random(1122)
    out = []
    for hid, ro, ur, area, _ in HOSPITALS:
        a = AREAS[area]
        lat, lon = (31.5170, 74.3480) if hid == MAIN_HOSPITAL_ID else \
            (round(a[2] + rng.uniform(-0.008, 0.008), 5), round(a[3] + rng.uniform(-0.008, 0.008), 5))
        out.append({"id": hid, "name_roman": ro, "name_urdu": ur, "area": area,
                    "address": f"{ro}, {a[0]}, Lahore (demo address)", "lat": lat, "lon": lon,
                    "phone": "042-111-633-266 (demo)" if hid == MAIN_HOSPITAL_ID else f"042-3{5000000 + hid * 1311:07d} (demo)",
                    "rating": 4.6 if hid == MAIN_HOSPITAL_ID else round(rng.uniform(3.6, 4.8), 1)})
    return out


def directory_doctors(base_fees, taken_names=()):
    """Doctors of hospitals 2.. with duty, rating, experience and fee. Same output on every run (fixed seed).
    base_fees: department -> MedBook Clinic fee (other hospitals charge 0.6x to 1.6x of it)."""
    rng = random.Random(2026)
    used = set(taken_names)
    out, did = [], DIRECTORY_FIRST_DOCTOR_ID
    for hid, _, _, _, depts in HOSPITALS:
        if not depts:
            continue
        for dept in depts:
            for k in range(rng.choice([1, 1, 2])):
                female = dept == "gynecology" or rng.random() < 0.4
                while True:
                    first = rng.choice(FEMALE if female else MALE)
                    last = rng.choice(SURNAMES)
                    roman = f"Dr. {first[0]} {last[0]}"
                    if roman not in used:
                        used.add(roman)
                        break
                a, b = rng.choice(SHIFT_CHOICES)
                days = sorted(rng.sample(range(6), rng.choice([3, 4, 5, 6])))
                fee = int(round(base_fees[dept] * rng.uniform(0.6, 1.6) / 100.0) * 100)
                out.append({"id": did, "name_roman": roman, "name_urdu": f"ڈاکٹر {first[1]} {last[1]}",
                            "department": dept, "hospital_id": hid, "rating": round(rng.uniform(3.2, 4.9), 1),
                            "experience_years": rng.randint(3, 30), "fee": fee,
                            "duty": [(wd, a * 60, b * 60) for wd in days]})
                did += 1
    return out


def clinic_doctor_extras(doctor_id):
    """Rating and experience for MedBook Clinic's own doctors (ids 1-16), fixed per doctor."""
    rng = random.Random(doctor_id * 7919)
    return {"rating": round(rng.uniform(4.0, 4.9), 1), "experience_years": rng.randint(6, 28)}


# ----------------------------------------------------------------------------- geography

def haversine_km(lat1, lon1, lat2, lon2):
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def _norm(s):
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", (s or "").lower())).strip()


def find_area(text):
    """'Johar Town', 'joher town ke paas', 'ڈیفنس', 'DHA phase 5' -> area key, or None. Longest alias wins."""
    t = _norm(text)
    best = None
    for key, (ro, ur, _, _, aliases) in AREAS.items():
        for al in aliases + [ro.lower(), ur]:
            a = _norm(al)
            if a and re.search(rf"(?<!\w){re.escape(a)}(?!\w)", t) and (best is None or len(a) > best[1]):
                best = (key, len(a))
    return best[0] if best else None


def area_names(lang="roman"):
    return [v[1] if lang == "urdu" else v[0] for v in AREAS.values()]
