import pytest

from varikal.text.learner import SpellingLearner, align_units
from varikal.text.phonetic import cer, similarity
from varikal.text.romanize import Romanizer, script_of, to_units

CASES = {
    # Malayalam
    "ഞാൻ": "njan", "നിന്നെ": "ninne", "കണ്ടു": "kandu", "മലയാളം": "malayalam", "പാട്ട്": "paattu",
    "പ്രണയം": "pranayam", "അത്": "athu", "എനിക്ക്": "enikku", "എന്റെ": "ente", "മഴ": "mazha",
    "പാടുന്നു": "paadunnu", "സ്നേഹം": "sneham", "വന്നു": "vannu", "ചെമ്പകം": "chembakam",
    "കണ്ണാടി": "kannadi", "ന\u0d4d\u200d": "n", "പൂവ്": "poovu", "കടൽ": "kadal",
    # Tamil
    "காதல்": "kaadhal", "நான்": "naan", "உன்னை": "unnai", "வாழ்க்கை": "vaazhkai", "கண்ணே": "kanne",
    "வந்து": "vandhu", "எங்கே": "enge", "நெஞ்சம்": "nenjam", "பாடல்": "paadal", "அன்பே": "anbe",
    "காற்று": "kaatru", "மழை": "mazhai", "தமிழ்": "thamizh", "சொல்லு": "sollu", "என்று": "endru",
    # Hindi
    "धड़कन": "dhadkan", "समझना": "samajhna", "प्यार": "pyaar", "मेरा": "mera", "दिल": "dil",
    "ज़िंदगी": "zindagi", "तुम": "tum", "में": "mein", "मैं": "main", "है": "hai", "क्या": "kya",
    "सपना": "sapna", "मित्र": "mitra", "आसमान": "aasmaan", "की": "ki", "दीवाना": "deewana", "इंसान": "insaan", "बारिश": "baarish", "रात": "raat",
    "मोहब्बत": "mohabbat", "गीत": "geet", "तू": "tu", "लगता": "lagta", "संबंध": "sambandh",
}


@pytest.mark.parametrize("native,roman", CASES.items())
def test_everyday_spelling(native, roman):
    assert Romanizer().word(native) == roman


def test_latin_digits_and_punctuation_pass_through():
    r = Romanizer()
    assert r.word("love,") == "love,"
    assert r.word("“दिल!”") == "“dil!”"
    assert r.text("मेरा दिल\nlove यू") == "mera dil\nlove yu"
    assert script_of("hello") is None


def test_no_native_letters_ever_leak_through():
    r = Romanizer()
    for word in CASES:
        assert script_of(r.word(word)) is None


def test_exact_word_is_remembered(tmp_path):
    path = tmp_path / "s.json"
    learner = SpellingLearner(path)
    assert learner.learn("ഞാൻ", "njan", "njaan")
    learner.save()
    assert Romanizer(SpellingLearner(path)).word("ഞാൻ") == "njaan"


def test_habit_generalises_to_unseen_words():
    learner = SpellingLearner()
    r = Romanizer(learner)
    assert r.word("காலம்") == "kaalam"
    for native, mine in [("காதல்", "kadhal"), ("பாடல்", "padal"), ("நான்", "nan")]:
        learner.learn(native, Romanizer().word(native), mine)
    assert r.word("காலம்") == "kalam"      # never corrected directly
    assert r.word("நிலா") == "nila"         # other sounds untouched


def test_one_edit_does_not_change_other_words():
    learner = SpellingLearner()
    learner.learn("காதல்", "kaadhal", "kadhal")
    assert Romanizer(learner).word("காலம்") == "kaalam"


def test_mishear_needs_repeating():
    learner = SpellingLearner()
    learner.learn("मेरा", "mera", "tumhari")
    assert learner.fix_mishear("mera") == "mera"
    learner.learn("मेरा", "mera", "tumhari")
    assert learner.fix_mishear("mera,") == "tumhari,"
    assert not learner.words


def test_damaged_memory_is_set_aside(tmp_path):
    p = tmp_path / "s.json"
    p.write_text("{oops")
    assert SpellingLearner(p).words == {}
    assert (tmp_path / "s.damaged.json").exists()


def test_align_units_covers_every_letter():
    pairs = align_units(to_units("ചെമ്പകം", "ml"), "chempagam")
    assert "".join(p for _, p in pairs) == "chempagam"
    assert ("mb", "mp") in [(u.roman, p) for u, p in pairs]


def test_similarity_and_cer():
    assert similarity("njaan", "njan") == 1.0
    assert similarity("vaazhkai", "valkai") > 0.8
    assert similarity("mera", "tumhari") < 0.6
    assert cer("mera dil", "mera dil!") == 0
    assert cer("abcd", "abxd") == 0.25


SONG_WORDS = {
    # Hindi
    "पहली": "pehli", "रहते": "rehte", "शहर": "shehar", "कह": "keh", "रहा": "raha", "बहुत": "bahut", "हम": "hum",
    "हमसफ़र": "humsafar", "यादें": "yaadein", "गई": "gayi", "आए": "aaye", "लिए": "liye", "हुई": "hui", "कोई": "koi",
    "जुदाई": "judaai", "भाई": "bhai", "कुछ": "kuch", "अच्छा": "accha", "आवाज़": "aawaaz", "ख़्वाब": "khwaab",
    "जीवन": "jeevan", "बेवफ़ा": "bewafa", "चाहिए": "chahiye",
    "जगह": "jagah", "केवल": "keval", "विश्वास": "vishwaas", "सावन": "saawan", "नई": "nayi",
    # Tamil
    "சின்ன": "chinna", "செல்லம்": "chellam", "சொல்லு": "sollu", "சிரிப்பு": "sirippu", "வந்தாய்": "vandhaai",
    "சொன்னாள்": "sonnaal", "பொய்": "poi", "மச்சான்": "machaan", "வாழ்க்கை": "vaazhkai", "மௌனம்": "mounam",
    # Malayalam is untouched by the rules for the others
    "മലരേ": "malare", "ഞാൻ": "njan", "മഴ": "mazha",
}


@pytest.mark.parametrize("native,roman", SONG_WORDS.items())
def test_song_words_are_spelled_as_people_type_them(native, roman):
    assert Romanizer().word(native) == roman
