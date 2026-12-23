"""Write Malayalam, Tamil and Hindi in English letters, the way people type them.

This is transliteration, not translation. A word becomes a list of ``Unit``s,
each covering one consonant cluster or vowel with a default spelling and a key
describing its context. ``learner.SpellingLearner`` can override the spelling
of any key, which is how the app picks up personal habits such as "njaan" over
"njan" and applies them to words it has never seen.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

BLOCKS = {"hi": (0x0900, 0x097F), "ta": (0x0B80, 0x0BFF), "ml": (0x0D00, 0x0D7F)}


@dataclass
class Unit:
    key: str    # "<lang>|<native>|<context>"
    roman: str


def script_of(text: str) -> str | None:
    """Language whose script appears most in ``text``; None for Latin."""
    counts = {lang: sum(lo <= ord(ch) <= hi for ch in text) for lang, (lo, hi) in BLOCKS.items()}
    lang = max(counts, key=counts.get)
    return lang if counts[lang] else None


# --- tables ---------------------------------------------------------------
_VOWEL_SOUNDS = ["a", "aa", "i", "ee", "u", "oo", "ri", "e", "e", "ai", "o", "o", "au"]


def _vowels(independent: str, signs: str) -> tuple[dict, dict]:
    ind = {c: v for c, v in zip(independent.split(), _VOWEL_SOUNDS) if c != "-"}
    dep = {c: v for c, v in zip(signs.split(), _VOWEL_SOUNDS[1:]) if c != "-"}
    return ind, dep


ML_IND, ML_DEP = _vowels("അ ആ ഇ ഈ ഉ ഊ ഋ എ ഏ ഐ ഒ ഓ ഔ", "ാ ി ീ ു ൂ ൃ െ േ ൈ ൊ ോ ൌ")
ML_DEP["ൗ"] = "au"
TA_IND, TA_DEP = _vowels("அ ஆ இ ஈ உ ஊ - எ ஏ ஐ ஒ ஓ ஔ", "ா ி ீ ு ூ - ெ ே ை ொ ோ ௌ")
HI_IND, HI_DEP = _vowels("अ आ इ ई उ ऊ ऋ - ए ऐ - ओ औ", "ा ि ी ु ू ृ - े ै - ो ौ")
HI_IND.update({"ऑ": "o", "ऍ": "e"})
HI_DEP.update({"ॉ": "o", "ॅ": "e"})

ML_CONS = dict(zip(
    "ക ഖ ഗ ഘ ങ ച ഛ ജ ഝ ഞ ട ഠ ഡ ഢ ണ ത ഥ ദ ധ ന പ ഫ ബ ഭ മ യ ര റ ല ള ഴ വ ശ ഷ സ ഹ".split(),
    "k kh g gh ng ch ch j jh nj t t d d n th th d dh n p ph b bh m y r r l l zh v sh sh s h".split()))
ML_CHILLU = {"ൻ": "n", "ർ": "r", "ൽ": "l", "ൾ": "l", "ൺ": "n", "ൿ": "k"}
ML_CONJ = {
    "ന്റ": "nt", "ൻ്റ": "nt", "ൻറ": "nt", "റ്റ": "tt", "ങ്ങ": "ng", "ങ്ക": "nk", "ഞ്ഞ": "nj",
    "ഞ്ച": "nch", "ഞ്ജ": "nj", "ച്ച": "ch", "ച്ഛ": "ch", "ട്ട": "tt", "ണ്ട": "nd", "ണ്ണ": "nn",
    "ത്ത": "th", "ന്ത": "nth", "ന്ദ": "nd", "ന്ധ": "ndh", "ദ്ധ": "dh", "മ്പ": "mb", "ക്ഷ": "ksh",
    "ജ്ഞ": "njn", "ക്ക": "kk", "ഗ്ഗ": "gg", "പ്പ": "pp", "ബ്ബ": "bb", "മ്മ": "mm", "ന്ന": "nn",
    "യ്യ": "yy", "ല്ല": "ll", "ള്ള": "ll", "വ്വ": "vv", "ശ്ശ": "ssh", "സ്സ": "ss", "ജ്ജ": "jj",
    "ദ്ദ": "dd", "ഡ്ഡ": "dd",
}

TA_CONS = dict(zip(
    "க ங ச ஞ ட ண த ந ன ப ம ய ர ற ல ள ழ வ ஜ ஷ ஸ ஹ ஶ".split(),
    "k ng s nj t n th n n p m y r r l l zh v j sh s h sh".split()))
TA_VOICED = {"க": "g", "ட": "d", "த": "dh", "ப": "b"}
TA_CONJ = {
    "க்ஷ": "ksh", "க்க": "kk", "ங்க": "ng", "ச்ச": "ch", "ஞ்ச": "nj", "ஞ்ஞ": "nj", "ட்ட": "tt",
    "ண்ட": "nd", "ண்ண": "nn", "த்த": "th", "ந்த": "ndh", "ந்ந": "nn", "ப்ப": "pp", "ம்ப": "mb",
    "ம்ம": "mm", "ய்ய": "yy", "ல்ல": "ll", "ள்ள": "ll", "வ்வ": "vv", "ற்ற": "tr", "ன்ற": "ndr",
    "ன்ன": "nn", "ஜ்ஜ": "jj", "ஸ்ஸ": "ss",
}

HI_CONS = dict(zip(
    "क ख ग घ ङ च छ ज झ ञ ट ठ ड ढ ण त थ द ध न प फ ब भ म य र ल व श ष स ह ळ".split(),
    "k kh g gh n ch chh j jh n t th d dh n t th d dh n p ph b bh m y r l v sh sh s h l".split()))
HI_NUKTA = {"क": "q", "ख": "kh", "ग": "gh", "ज": "z", "ड": "d", "ढ": "dh", "फ": "f"}
HI_CONJ = {"ज्ञ": "gy", "क्ष": "ksh", "च्च": "cch", "च्छ": "cch"}
# Everyday words whose usual spelling does not follow from the letters.
HI_WORDS = {
    "में": "mein", "मैं": "main", "यह": "yeh", "ये": "ye", "वह": "woh", "वो": "wo", "और": "aur",
    "नहीं": "nahi", "हैं": "hain", "हूँ": "hoon", "हूं": "hoon", "क्यों": "kyun", "क्यूँ": "kyun",
    "कि": "ki", "पे": "pe", "बहुत": "bahut", "इंतज़ार": "intezaar", "इंतजार": "intezaar",
    "मोहब्बत": "mohabbat", "ज़रा": "zara", "ना": "na", "न": "na", "व": "va", "जिंदगी": "zindagi",
    "हम": "hum", "हमको": "humko", "हमसे": "humse", "हमने": "humne", "हमें": "humein", "हमपे": "humpe",
    "हमसफ़र": "humsafar", "हमसफर": "humsafar", "हमदम": "humdum", "हमराज़": "humraaz", "मैंने": "maine", "तूने": "tune",
    "कई": "kai", "चाहिए": "chahiye", "चाहिये": "chahiye", "ज़हर": "zeher", "यूँ": "yun", "यूं": "yun", "भाई": "bhai", "राधा": "radha", "कृष्ण": "krishna", "वक़्त": "waqt", "वक्त": "waqt",
    "वफ़ा": "wafa", "वफा": "wafa", "बेवफ़ा": "bewafa", "बेवफा": "bewafa", "बेवफ़ाई": "bewafaai", "बेवफाई": "bewafaai",
    "वापस": "waapas", "वादा": "waada", "वाला": "waala", "वाली": "waali", "वाले": "waale", "वहाँ": "wahaan", "वहां": "wahaan",
    "वहीं": "wahin", "वही": "wahi", "जीवन": "jeevan", "यौवन": "yauvan",
}
# Tamil writes s and ch with one letter. These beginnings are said with ch.
TA_CH = ("சின்ன", "செல்ல", "செல்வ", "சென்னை", "சந்திர", "சக்கர", "சித்திர", "சிட்டு", "சிக்கு")
ML_WORDS = {"ഞാൻ": "njan", "നീ": "nee"}
WORDS = {"ml": ML_WORDS, "ta": {"ஹே": "hey", "மௌனம்": "mounam", "மௌனமே": "mouname"}, "hi": HI_WORDS}

VIRAMA = {"ml": "്", "ta": "்", "hi": "्"}
CONS = {"ml": ML_CONS, "ta": TA_CONS, "hi": HI_CONS}
CONJ = {"ml": ML_CONJ, "ta": TA_CONJ, "hi": HI_CONJ}
IND = {"ml": ML_IND, "ta": TA_IND, "hi": HI_IND}
DEP = {"ml": ML_DEP, "ta": TA_DEP, "hi": HI_DEP}
DIGITS = {chr(base + n): str(n) for base in (0x0966, 0x0BE6, 0x0D66) for n in range(10)}
NASAL = {"ം", "ं", "ँ"}
LABIALS = set("പഫബഭമपफबभम")


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    # Older Malayalam text writes chillu letters as consonant + virama + ZWJ.
    for base, chillu in zip("നരലളണക", "ൻർൽൾൺൿ"):
        text = text.replace(base + "്\u200d", chillu)
    return text.replace("\u200d", "").replace("\u200c", "")


# --- word to units --------------------------------------------------------
@dataclass
class _Part:
    kind: str           # C(onsonant cluster), V(owel), N(asal), X(other)
    src: str
    roman: str
    vowel_sign: str = ""


def _parts(word: str, lang: str) -> list[_Part]:
    """Break a native word into alternating consonant and vowel parts."""
    cons, conj, ind, dep, vir = CONS[lang], CONJ[lang], IND[lang], DEP[lang], VIRAMA[lang]
    parts: list[_Part] = []
    i, n = 0, len(word)
    while i < n:
        ch = word[i]
        cluster = next((word[i:i + k] for k in (3, 2) if word[i:i + k] in conj), None)
        if cluster is None and ch in cons:
            cluster = ch
        if cluster:
            roman = conj.get(cluster) or cons[cluster]
            i += len(cluster)
            if lang == "hi" and i < n and word[i] == "़":
                roman = HI_NUKTA.get(cluster, roman)
                cluster += "़"
                i += 1
            parts.append(_Part("C", cluster, roman))
            if i < n and word[i] == vir:
                i += 1
                # A bare consonant: no vowel, unless it closes a Malayalam word.
                if lang == "ml" and i == n:
                    parts.append(_Part("V", vir, "u"))
                continue
            if i < n and word[i] in dep:
                sign = word[i]
                parts.append(_Part("V", sign, dep[sign]))
                i += 1
                if lang == "ml" and sign == "ു" and i < n and word[i] == vir:
                    i += 1  # the ു് spelling of the short final u
            else:
                parts.append(_Part("V", "", "a"))
            continue
        if ch in ind:
            parts.append(_Part("V", ch, ind[ch]))
        elif ch in ML_CHILLU:
            parts.append(_Part("C", ch, ML_CHILLU[ch]))
        elif ch in NASAL:
            parts.append(_Part("N", ch, "n"))
        elif ch == "ஃ":
            parts.append(_Part("C", ch, ""))
        elif ch in ("ഃ", "ः"):
            parts.append(_Part("C", ch, "h"))
        else:
            parts.append(_Part("X", ch, DIGITS.get(ch, ch if ord(ch) < 0x0900 else "")))
        i += 1
    return parts


def _drop_hindi_schwas(parts: list[_Part]) -> None:
    """Hindi leaves many written 'a's unsaid: धड़कन is dhadkan, not dhadakana."""
    vowels = [i for i, p in enumerate(parts) if p.kind == "V"]
    if len(vowels) < 2:
        return

    def onset(v: int) -> int:
        k = v - 1
        while k >= 0 and parts[k].kind == "C":
            k -= 1
        return v - 1 - k

    last = vowels[-1]
    if last == len(parts) - 1 and parts[last].src == "":
        # Keep it after clusters that cannot be said without it (मित्र mitra).
        if not (onset(last) > 1 and parts[last - 1].src in {"र", "य", "व", "ल"}):
            parts[last].roman = ""
    for at in range(len(vowels) - 2, 0, -1):
        v, before, after = vowels[at], vowels[at - 1], vowels[at + 1]
        if (parts[v].src == "" and parts[v].roman and parts[before].roman and parts[after].roman
                and onset(v) == 1 and onset(after) == 1
                and all(p.kind != "N" for p in parts[before:after])):
            parts[v].roman = ""


def _hindi_habits(parts: list[_Part], i: int, roman: str) -> str:
    """Spellings people prefer to the letter-by-letter one."""
    p, prev = parts[i], parts[i - 1] if i else None
    nxt, after = (parts[i + 1:i + 3] + [None, None])[:2]
    if p.kind == "V" and p.src == "" and roman and nxt and nxt.src == "ह" and not any(
            q.kind == "V" for q in parts[:i]) and (after is None or after.src == "" or after.kind == "C"):
        return "e"                                              # pehla, keh, shehar, but jagah
    if p.kind == "V" and p.src == "े" and nxt and nxt.kind == "N" and after is None:
        return "ei"                                             # yaadein
    if p.kind == "V" and p.src in HI_IND and prev and prev.kind == "V":
        if p.src == "ए" and prev.src in ("", "ा", "आ", "ि"):
            return "ye"                                         # gaye, aaye, liye
        if p.src == "ई" and (prev.src == "" or (prev.src in ("ा", "आ") and not any(q.kind == "V" for q in parts[:i - 1]))):
            return "yi"                                         # gayi, aayi, but judaai
        if p.src == "ऊ":
            return "u"                                          # jaaun
    if p.kind == "C" and p.src == "व" and prev and prev.kind in "CV" and prev.src != "र" and nxt and nxt.roman and (
            nxt.src == "ा" or (nxt.src == "" and (prev.kind == "C" or prev.src in ("ा", "आ")))):
        return "w"                                              # deewana, saawan, but keval
    if p.src == "छ" and prev and nxt and not nxt.roman:
        return "ch"                                             # kuch
    return roman


def _tamil_habits(word: str, parts: list[_Part], i: int, roman: str) -> str:
    p, prev, last = parts[i], parts[i - 1] if i else None, len(parts) - 1
    if i == 0 and p.src == "ச" and word.startswith(TA_CH):
        return "ch"                                             # chinna, chellam
    if p.src == "ய" and i == last and prev and prev.roman in ("aa", "o", "e"):
        return "i"                                              # vandhaai, poi
    if p.roman == "aa" and i == last - 1 and parts[last].src in ("ய", "ன", "ள", "ல", "ர"):
        return "aa"                                             # vandhaan, sonnaal
    return roman


def to_units(word: str, lang: str) -> list[Unit]:
    """Default spelling of one native-script word, piece by piece."""
    parts = _parts(word, lang)
    if lang == "hi":
        _drop_hindi_schwas(parts)
    n = len(parts)
    vowel_index = 0
    units: list[Unit] = []
    for i, p in enumerate(parts):
        prev = parts[i - 1] if i else None
        nxt = parts[i + 1] if i + 1 < n else None
        roman, ctx = p.roman, "mid"
        if p.kind == "V":
            final = nxt is None or nxt.kind == "X"
            first = vowel_index == 0
            ctx = "end" if final and not first else "first" if first else "mid"
            long_a = roman == "aa"
            closing = lang == "hi" and not final and not any(
                q.kind == "V" and q.roman for q in parts[i + 1:])
            if long_a and not closing and (not first or (final and lang == "hi")):
                roman = "a"        # paattu but malayalam; kya, mera, but aasmaan
            elif roman == "ee" and final and (not first or lang == "hi"):
                roman = "i"        # zindagi, ki
            elif roman == "oo" and final and (not first or lang == "hi"):
                roman = "u"        # tu
            vowel_index += 1
        elif p.kind == "C":
            ctx = "start" if i == 0 else "mid"
            after_vowel = prev is not None and prev.kind in "VN"
            before_vowel = nxt is not None and nxt.kind == "V"
            if lang == "ml" and p.src == "ട" and after_vowel and before_vowel:
                roman, ctx = "d", "soft"                      # vida, paadu
            elif lang == "ta":
                soft_before = after_vowel or (
                    prev is not None and prev.src in set("யரலளழனணம"))
                if p.src in TA_VOICED and soft_before and before_vowel:
                    roman, ctx = TA_VOICED[p.src], "soft"     # kaadhal, magal
                elif p.src == "ப" and prev is not None and prev.src == "ஃ":
                    roman, ctx = "f", "aytham"
            # vaazhkai, not vaazhkkai: no doubling straight after a consonant
            if (prev is not None and prev.kind == "C" and lang != "hi" and len(roman) == 2
                    and roman[0] == roman[1]):
                roman, ctx = roman[0], "joined"
        elif p.kind == "N":
            final = nxt is None or nxt.kind == "X"
            labial = nxt is not None and nxt.src[:1] in LABIALS
            ctx = "end" if final else "lab" if labial else "mid"
            roman = "m" if labial or (lang == "ml" and final) else "n"
        elif p.kind == "X":
            ctx = "x"
        if lang == "hi":
            roman = _hindi_habits(parts, i, roman)
            if p.roman == "aa" and nxt and nxt.src in ("ई", "ऊ") and nxt.kind == "V":
                roman = "aa"                                    # tanhaai
        elif lang == "ta":
            roman = _tamil_habits(word, parts, i, roman)
        units.append(Unit(f"{lang}|{p.src or 'a'}|{ctx}", roman))
    return units


_TOKEN = re.compile(r"^([^\w\u0900-\u097F\u0B80-\u0BFF\u0D00-\u0D7F]*)(.*?)([^\w\u0900-\u097F\u0B80-\u0BFF\u0D00-\u0D7F]*)$",
                    re.S)


def split_punct(token: str) -> tuple[str, str, str]:
    """Separate leading and trailing punctuation from a word."""
    a, core, b = _TOKEN.match(token).groups()
    danda = len(core) - len(core.rstrip("।॥"))
    return (a, core[:-danda], ".") if danda else (a, core, b)


class Romanizer:
    """Turns text into English letters, applying whatever has been learned."""

    def __init__(self, learner=None):
        self.learner = learner

    def word(self, token: str) -> str:
        head, core, tail = split_punct(normalize(token))
        lang = script_of(core)
        if lang is None:
            return head + core + tail
        if self.learner:
            known = self.learner.known_word(core)
            if known:
                return head + known + tail
        if core in WORDS[lang]:
            return head + WORDS[lang][core] + tail
        units = to_units(core, lang)
        if self.learner:
            return head + "".join(self.learner.spell(u) for u in units) + tail
        return head + "".join(u.roman for u in units) + tail

    def text(self, text: str) -> str:
        return "\n".join(" ".join(self.word(t) for t in line.split()) for line in text.splitlines())
