import re
from typing import Dict

# Hindi, Hinglish, Bengali, Benglish, and English number words to integer values.
UNITS: Dict[str, int] = {
    # English
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4,
    "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
    # Hinglish / Hindi transliterated
    "ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4,
    "paanch": 5, "panch": 5, "chhe": 6, "che": 6, "saat": 7, "sat": 7,
    "aath": 8, "ath": 8, "nau": 9, "das": 10, "gyarah": 11, "barah": 12,
    "terah": 13, "chaudah": 14, "pandrah": 15, "solah": 16, "satrah": 17,
    "atharah": 18, "unnis": 19, "bees": 20, "bis": 20, "ikkees": 21, "pachees": 25,
    "pachchis": 25, "tees": 30, "paintis": 35, "chalis": 40, "chaalis": 40, "pachaas": 50, "pachas": 50,
    "saath": 60, "sattar": 70, "pachhattar": 75, "assi": 80, "nabbe": 90,
    # Hindi Devanagari (1..99 + common kirana spoken numbers)
    "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5, "पाँच": 5,
    "छह": 6, "सात": 7, "आठ": 8, "नौ": 9, "दस": 10,
    "ग्यारह": 11, "बारह": 12, "तेरह": 13, "चौदह": 14, "पंद्रह": 15, "पन्द्रह": 15,
    "सोलह": 16, "सत्रह": 17, "अठारह": 18, "उन्नीस": 19,
    "बीस": 20, "इक्कीस": 21, "बाईस": 22, "तेईस": 23, "चौबीस": 24, "पच्चीस": 25,
    "तीस": 30, "पैंतीस": 35, "चालीस": 40, "पैंतालीस": 45, "पचास": 50,
    "साठ": 60, "पैंसठ": 65, "सत्तर": 70, "पचहत्तर": 75, "अस्सी": 80, "नब्बे": 90,
    # Benglish
    "ek": 1, "dui": 2, "tin": 3, "char": 4, "pach": 5, "chhoy": 6, "choy": 6,
    "shat": 7, "aat": 8, "noy": 9, "dosh": 10, "egaro": 11, "baro": 12,
    "tero": 13, "choddo": 14, "ponero": 15, "sholo": 16, "shotero": 17, "atharo": 18, "unish": 19,
    "kuri": 20, "bish": 20, "pochish": 25, "trish": 30,
    "chollish": 40, "ponchash": 50, "shat": 60, "shottor": 70, "ashi": 80, "nobboi": 90,
    # Bengali script
    "এক": 1, "দুই": 2, "তিন": 3, "চার": 4, "পাঁচ": 5, "ছয়": 6, "ছয়": 6,
    "সাত": 7, "আট": 8, "নয়": 9, "নয়": 9, "দশ": 10,
    "এগারো": 11, "বারো": 12, "তেরো": 13, "চৌদ্দ": 14, "পনেরো": 15,
    "ষোলো": 16, "সতেরো": 17, "আঠারো": 18, "উনিশ": 19,
    "বিশ": 20, "কুড়ি": 20, "পঁচিশ": 25, "ত্রিশ": 30, "চল্লিশ": 40,
    "পঞ্চাশ": 50, "ষাট": 60, "সত্তর": 70, "আশি": 80, "নব্বই": 90,
}

MULTIPLIERS: Dict[str, int] = {
    "hundred": 100, "sau": 100, "so": 100, "सौ": 100,
    "sho": 100, "shoto": 100, "শো": 100, "শত": 100, "শ": 100,
    "thousand": 1000, "hazaar": 1000, "hajar": 1000, "हजार": 1000, "हज़ार": 1000,
    "হাজার": 1000,
    "lakh": 100000, "lac": 100000, "लाख": 100000, "লাখ": 100000, "লক্ষ": 100000,
}

# Compound Bengali/Hindi tokens like "দুইশো" (200), "একশো" (100), "ढाई" (250 with sau)
COMPOUND_HUNDREDS: Dict[str, int] = {
    "একশো": 100, "একশ": 100, "দুইশো": 200, "দুইশ": 200, "দুশো": 200,
    "তিনশো": 300, "তিনশ": 300, "চারশো": 400, "চারশ": 400,
    "পাঁচশো": 500, "পাঁচশ": 500, "ছয়শো": 600, "সাতশো": 700,
    "আটশো": 800, "নয়শো": 900,
    "দেড়শো": 150, "আড়াইশো": 250,
    "eksho": 100, "duisho": 200, "dusho": 200, "tinsho": 300,
    "charsho": 400, "pachsho": 500, "panchsho": 500, "dersho": 150, "araisho": 250,
    "डेढ़ सौ": 150, "ढाई सौ": 250, "सवा सौ": 125, "dedh": 150, "dhai": 250,
}

# Devanagari & Bengali digits to ASCII
DIGIT_TRANSLATION = str.maketrans(
    "०१२३४५६७८९০১২৩৪৫৬৭৮৯",
    "01234567890123456789",
)

FILLER_WORDS = {
    "bhai", "bhaiya", "dada", "didi", "please", "kripya", "zara",
    "ji", "na", "toh", "ar", "aur", "and", "the", "a", "an",
}


def normalize_digits(text: str) -> str:
    return text.translate(DIGIT_TRANSLATION)


def convert_number_words(text: str) -> str:
    """Replace Hindi/Bengali/Hinglish/Benglish/English number phrases with digits."""
    text = normalize_digits(text)
    tokens = re.findall(r"\S+", text)
    out: list[str] = []
    i = 0
    while i < len(tokens):
        # Strip punctuation around token for lookup while preserving trailing punctuation
        m = re.match(r"^([^\w\u0980-\u09FF\u0900-\u097F]*)(.*?)([^\w\u0980-\u09FF\u0900-\u097F]*)$", tokens[i])
        prefix, core, suffix = (m.group(1), m.group(2), m.group(3)) if m else ("", tokens[i], "")
        low = core.lower()

        if low in COMPOUND_HUNDREDS or low in UNITS or low in MULTIPLIERS or re.fullmatch(r"\d+", low):
            # Avoid converting Hindi verb "do" (e.g. "likh do", "kar do", "bata do") into digit 2
            if low == "do":
                next_core = ""
                if i + 1 < len(tokens):
                    nm = re.match(r"^[^\w\u0980-\u09FF\u0900-\u097F]*(.*?)[^\w\u0980-\u09FF\u0900-\u097F]*$", tokens[i + 1])
                    next_core = (nm.group(1) if nm else tokens[i + 1]).lower()
                if next_core not in (
                    set(MULTIPLIERS.keys())
                    | {"kg", "kilo", "g", "gm", "l", "ltr", "litre", "ml", "packet", "packets", "pkt", "piece", "pieces", "box", "bottle", "carton", "rupaye", "rupees", "rs", "taka"}
                ):
                    out.append(tokens[i])
                    i += 1
                    continue
            total = 0
            current = 0
            consumed = False
            j = i
            while j < len(tokens):
                mj = re.match(r"^([^\w\u0980-\u09FF\u0900-\u097F]*)(.*?)([^\w\u0980-\u09FF\u0900-\u097F]*)$", tokens[j])
                c_low = mj.group(2).lower() if mj else tokens[j].lower()
                c_suf = mj.group(3) if mj else ""
                if c_low in COMPOUND_HUNDREDS:
                    current += COMPOUND_HUNDREDS[c_low]
                    consumed = True
                elif c_low in UNITS:
                    current += UNITS[c_low]
                    consumed = True
                elif re.fullmatch(r"\d+", c_low):
                    current += int(c_low)
                    consumed = True
                elif c_low in MULTIPLIERS:
                    mult = MULTIPLIERS[c_low]
                    if current == 0:
                        current = 1
                    current *= mult
                    if mult >= 1000:
                        total += current
                        current = 0
                    consumed = True
                else:
                    break
                j += 1
                if c_suf:
                    suffix = c_suf
                    break
                suffix = ""
            if consumed:
                val = total + current
                out.append(f"{prefix}{val}{suffix}")
                i = j
                continue

        out.append(tokens[i])
        i += 1
    return " ".join(out)


def normalize_voice_text(text: str) -> str:
    """Lowercase, convert script digits & number words, and collapse whitespace."""
    lowered = text.strip().lower()
    converted = convert_number_words(lowered)
    tokens = [t for t in converted.split() if t not in FILLER_WORDS]
    return " ".join(tokens)
