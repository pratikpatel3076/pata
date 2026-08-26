import re
import unicodedata
from typing import Dict, List, Optional, Tuple


SCRIPT_RANGES: Dict[str, Tuple[int, int]] = {
    "devanagari": (0x0900, 0x097F),
    "bengali": (0x0980, 0x09FF),
    "gurmukhi": (0x0A00, 0x0A7F),
    "gujarati": (0x0A80, 0x0AFF),
    "odia": (0x0B00, 0x0B7F),
    "tamil": (0x0B80, 0x0BFF),
    "telugu": (0x0C00, 0x0C7F),
    "kannada": (0x0C80, 0x0CFF),
    "malayalam": (0x0D00, 0x0D7F),
    "arabic": (0x0600, 0x06FF),
}

SCRIPT_LANGUAGES = {
    "devanagari": "Hindi/Marathi",
    "bengali": "Bengali",
    "gurmukhi": "Punjabi",
    "gujarati": "Gujarati",
    "odia": "Odia",
    "tamil": "Tamil",
    "telugu": "Telugu",
    "kannada": "Kannada",
    "malayalam": "Malayalam",
    "arabic": "Urdu/Arabic",
    "latin": "English/Hinglish (Roman script)",
}


def detect_script(text: str) -> str:
    counts: Dict[str, int] = {}
    for ch in text:
        cp = ord(ch)
        for name, (lo, hi) in SCRIPT_RANGES.items():
            if lo <= cp <= hi:
                counts[name] = counts.get(name, 0) + 1
                break
    if not counts:
        return "latin"
    total_letters = sum(counts.values())
    latin_letters = sum(1 for c in text if c.isascii() and c.isalpha())
    dominant = max(counts.items(), key=lambda kv: kv[1])
    if latin_letters > 0 and dominant[1] < total_letters * 2:
        return "mixed"
    return dominant[0]


def language_label(script: str) -> str:
    return SCRIPT_LANGUAGES.get(script, script)


DEVANAGARI_DIGITS = "०१२३४५६७८९"


INDIC_DIGIT_BLOCK_STARTS = [0x0966, 0x09E6, 0x0A66, 0x0AE6, 0x0B66, 0x0BE6, 0x0C66, 0x0CE6, 0x0D66]


def unicode_digits_to_ascii(text: str) -> Tuple[str, bool]:
    table = {}
    for start in INDIC_DIGIT_BLOCK_STARTS:
        for i in range(10):
            table[chr(start + i)] = str(i)
    out = []
    changed = False
    for ch in text:
        mapped = table.get(ch)
        if mapped is not None:
            out.append(mapped)
            changed = True
        else:
            out.append(ch)
    return "".join(out), changed


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    text = text.replace("\u00a0", " ")
    text = re.sub(r"\s+", " ", text).strip()
    return text


ABBREVIATIONS: Dict[str, str] = {
    "opp": "opposite",
    "nr": "near",
    "nxt": "next",
    "apts": "apartments",
    "apt": "apartment",
    "bldg": "building",
    "blkg": "block",
    "soc": "society",
    "clny": "colony",
    "col": "colony",
    "extn": "extension",
    "hno": "hno",
    "no": "number",
    "sec": "sector",
    "mkt": "market",
    "stn": "station",
    "inst": "institute",
    "hosp": "hospital",
    "sch": "school",
    "engg": "engineering",
    "twp": "township",
}


def expand_abbreviations(text: str) -> Tuple[str, List[Tuple[str, str]]]:
    corrections: List[Tuple[str, str]] = []
    tokens = text.split()
    out = []
    for tok_raw in tokens:
        core = tok_raw.strip(".,;:")
        low = core.lower().rstrip(".")
        if low.endswith(".") and low[:-1] in ABBREVIATIONS:
            replacement = ABBREVIATIONS[low[:-1]]
            corrections.append((core, replacement))
            out.append(replacement + tok_raw[len(core):])
            continue
        if low in ABBREVIATIONS:
            replacement = ABBREVIATIONS[low]
            if replacement != low:
                corrections.append((core, replacement))
            out.append(replacement + tok_raw[len(core):] if len(tok_raw) > len(core) else replacement)
        else:
            out.append(tok_raw)
    return re.sub(r"\s+", " ", " ".join(out)).strip(), corrections


STOP_TOKENS = {
    "the", "a", "an", "of", "and", "at", "in", "on", "to", "for", "near", "opposite",
    "behind", "beside", "next", "front", "across", "from", "ke", "me", "mein", "wali",
    "wala", "wale", "road", "street", "lane", "gali", "marg", "veedhi", "salai",
}

PINCODE_RE = re.compile(r"(?<!\d)([1-9][0-9]{5})(?!\d)")


def extract_pincode(text: str) -> Optional[str]:
    matches = PINCODE_RE.findall(text)
    if not matches:
        return None
    return matches[-1]


def significant_tokens(text: str, min_len: int = 3) -> List[str]:
    tokens = re.findall(r"[\w]+", text.lower(), flags=re.UNICODE)
    return [t for t in tokens if len(t) >= min_len and t not in STOP_TOKENS]


CITY_ALIASES = {
    "vizag": "Visakhapatnam",
    "visakhapatnam": "Visakhapatnam",
    "hyd": "Hyderabad",
    "bombay": "Mumbai",
    "madras": "Chennai",
    "calcutta": "Kolkata",
    "bangalore": "Bengaluru",
    "bengaluru": "Bengaluru",
    "blr": "Bengaluru",
    "gurgaon": "Gurugram",
    "trivandrum": "Thiruvananthapuram",
    "pondicherry": "Puducherry",
    "benares": "Varanasi",
    "mysore": "Mysuru",
    "mangalore": "Mangaluru",
    "belgaum": "Belagavi",
    "hubli": "Hubballi",
    "cochin": "Kochi",
    "calicut": "Kozhikode",
    "orissa": "Odisha",
    "allahabad": "Prayagraj",
    "poona": "Pune",
}

STATE_ALIASES = {
    "andhra pradesh": "Andhra Pradesh",
    "arunachal pradesh": "Arunachal Pradesh",
    "assam": "Assam",
    "bihar": "Bihar",
    "chhattisgarh": "Chhattisgarh",
    "goa": "Goa",
    "gujarat": "Gujarat",
    "haryana": "Haryana",
    "himachal pradesh": "Himachal Pradesh",
    "jharkhand": "Jharkhand",
    "karnataka": "Karnataka",
    "kerala": "Kerala",
    "madhya pradesh": "Madhya Pradesh",
    "maharashtra": "Maharashtra",
    "manipur": "Manipur",
    "meghalaya": "Meghalaya",
    "mizoram": "Mizoram",
    "nagaland": "Nagaland",
    "odisha": "Odisha",
    "punjab": "Punjab",
    "rajasthan": "Rajasthan",
    "sikkim": "Sikkim",
    "tamil nadu": "Tamil Nadu",
    "telangana": "Telangana",
    "tripura": "Tripura",
    "uttar pradesh": "Uttar Pradesh",
    "uttarakhand": "Uttarakhand",
    "west bengal": "West Bengal",
    "delhi": "Delhi",
    "new delhi": "Delhi",
    "nct of delhi": "Delhi",
    "jammu and kashmir": "Jammu And Kashmir",
    "ladakh": "Ladakh",
    "puducherry": "Puducherry",
    "chandigarh": "Chandigarh",
    "andaman and nicobar islands": "Andaman And Nicobar Islands",
    "dadra and nagar haveli": "Dadra And Nagar Haveli And Daman And Diu",
    "lakshadweep": "Lakshadweep",
}

STATE_ABBREV = {
    "ap": "Andhra Pradesh",
    "ar": "Arunachal Pradesh",
    "as": "Assam",
    "br": "Bihar",
    "cg": "Chhattisgarh",
    "ct": "Chhattisgarh",
    "ga": "Goa",
    "gj": "Gujarat",
    "hr": "Haryana",
    "hp": "Himachal Pradesh",
    "jh": "Jharkhand",
    "ka": "Karnataka",
    "kl": "Kerala",
    "mp": "Madhya Pradesh",
    "mh": "Maharashtra",
    "mn": "Manipur",
    "ml": "Meghalaya",
    "mz": "Mizoram",
    "nl": "Nagaland",
    "od": "Odisha",
    "pb": "Punjab",
    "rj": "Rajasthan",
    "sk": "Sikkim",
    "tn": "Tamil Nadu",
    "tg": "Telangana",
    "ts": "Telangana",
    "tr": "Tripura",
    "up": "Uttar Pradesh",
    "uk": "Uttarakhand",
    "ut": "Uttarakhand",
    "wb": "West Bengal",
    "dl": "Delhi",
    "jk": "Jammu And Kashmir",
}

RELATION_CANONICALS = ["opposite", "behind", "beside", "near", "in_front", "inside"]

ENGLISH_RELATION_WORDS = {
    "opposite": "opposite",
    "opp": "opposite",
    "across": "opposite",
    "facing": "opposite",
    "front": "in_front",
    "behind": "behind",
    "back": "behind",
    "rear": "behind",
    "beside": "beside",
    "adjacent": "beside",
    "next": "beside",
    "near": "near",
    "close": "near",
    "around": "near",
    "inside": "inside",
    "within": "inside",
}

HINGLISH_RELATION_PHRASES = {
    "ke samne": "opposite",
    "ke saamne": "opposite",
    "samne": "opposite",
    "saamne": "opposite",
    "samnay": "opposite",
    "ke piche": "behind",
    "ke peeche": "behind",
    "piche": "behind",
    "peeche": "behind",
    "ke bagal me": "beside",
    "ke bagal mein": "beside",
    "bagal me": "beside",
    "bagal mein": "beside",
    "ke paas": "near",
    "ke pass": "near",
    "paas": "near",
    "pass": "near",
    "nazdeek": "near",
    "nazdik": "near",
    "ke andar": "inside",
}

LANDMARK_CATEGORY_KEYWORDS = {
    "temple": ["temple", "mandir", "devalayam", "gudi", "kovil", "koil", "alayam", "sthala"],
    "mosque": ["mosque", "masjid", "palli", "dargah"],
    "church": ["church", "girja", "girija", "cathedral", "chapel"],
    "gurudwara": ["gurudwara", "gurdwara"],
    "school": ["school", "vidyalaya", "vidyalay", "patashala", "palli school", "vidyalaya", "convent", "academy"],
    "college": ["college", "institute", "university", "engineering"],
    "hospital": ["hospital", "aspatal", "clinic", "nursing home", "medical center", "medical centre"],
    "bank": ["bank", "banking"],
    "atm": ["atm"],
    "market": ["market", "bazaar", "bazr", "mandi", "santhe", "santha", "souq"],
    "bus_stop": ["bus stand", "bus stop", "bus depot", "bus station", "busstand"],
    "railway_station": ["railway station", "railway stn", "railway stn.", "metro station", "metro", "junction", "rail sadan"],
    "restaurant": ["restaurant", "hotel", "dhaba", "mess", "cafe"],
    "park": ["park", "udyana", "vanam", "garden"],
    "mall": ["mall", "shopping complex"],
    "cinema": ["cinema", "talkies", "theater", "theatre", "cinema hall"],
    "police": ["police station", "police"],
    "post_office": ["post office", "daak ghar"],
    "pharmacy": ["medical store", "pharmacy", "chemists"],
}

CATEGORY_OVERPASS_FILTERS = {
    "temple": ['["amenity"="place_of_worship"]'],
    "mosque": ['["amenity"="place_of_worship"]'],
    "church": ['["amenity"="place_of_worship"]'],
    "gurudwara": ['["amenity"="place_of_worship"]'],
    "school": ['["amenity"~"^(school|college|kindergarten)$"]', '["office"="educational_institution"]'],
    "college": ['["amenity"~"^(college|university)$"]'],
    "hospital": ['["amenity"~"^(hospital|clinic|doctors)$"]'],
    "bank": ['["amenity"="bank"]'],
    "atm": ['["amenity"="atm"]'],
    "market": ['["amenity"="marketplace"]'],
    "bus_stop": ['["highway"="bus_stop"]', '["amenity"="bus_station"]'],
    "railway_station": ['["railway"~"^(station|halt)$"]'],
    "restaurant": ['["amenity"~"^(restaurant|fast_food|food_court)$"]'],
    "park": ['["leisure"="park"]'],
    "mall": ['["shop"="mall"]'],
    "cinema": ['["amenity"="cinema"]'],
    "police": ['["amenity"="police"]'],
    "post_office": ['["amenity"="post_office"]'],
    "pharmacy": ['["amenity"="pharmacy"]', '["shop"="chemist"]'],
}


def infer_landmark_category(text: str) -> Optional[str]:
    low = f" {text.lower()} "
    best: Optional[str] = None
    best_len = 0
    for category, keywords in LANDMARK_CATEGORY_KEYWORDS.items():
        for kw in keywords:
            if f" {kw} " in low or low.startswith(f" {kw}") or f" {kw}," in low:
                if len(kw) > best_len:
                    best_len = len(kw)
                    best = category
    return best


def canonical_city(name: Optional[str]) -> Optional[str]:
    if not name:
        return None
    key = name.strip().lower()
    return CITY_ALIASES.get(key)


def canonical_state(name: Optional[str]) -> Optional[str]:
    if not name:
        return None
    key = name.strip().lower().replace(".", "")
    compact = key.replace(" ", "")
    if key in STATE_ALIASES:
        return STATE_ALIASES[key]
    if compact in {a.replace(".", "").replace(" ", "") for a in STATE_ABBREV}:
        return STATE_ABBREV.get(compact)
    for alias, full in STATE_ALIASES.items():
        alias_compact = alias.replace(" ", "")
        if compact == alias_compact or (len(compact) >= 5 and compact in alias_compact):
            return full
    return None


OVERPASS_NAME_KEYS = (
    "name",
    "name:en",
    "alt_name",
    "name:hi",
    "name:bn",
    "name:mr",
    "name:gu",
    "name:pa",
    "name:ta",
    "name:te",
    "name:kn",
    "name:ml",
    "name:or",
    "name:ur",
)


def sanitize_overpass_fragment(text: str) -> str:
    cleaned = []
    allowed_special = set(" .-_")
    for ch in text.strip():
        if ch.isalnum() or ch in allowed_special:
            cleaned.append(ch)
    return "".join(cleaned)[:60].strip()


def escape_regex(text: str) -> str:
    return re.sub(r"([.*+?^${}()|[\]\\])", r"\\\1", text)
