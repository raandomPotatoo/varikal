// Written by tools/tables.py from the PC program. Change it there, not here.
package app.varikal.core

internal val CONS_ML: Map<String, String> = mapOf(
    "ക" to "k", "ഖ" to "kh", "ഗ" to "g", "ഘ" to "gh", "ങ" to "ng", "ച" to "ch", "ഛ" to "ch", "ജ" to "j", "ഝ" to "jh", "ഞ" to "nj",
    "ട" to "t", "ഠ" to "t", "ഡ" to "d", "ഢ" to "d", "ണ" to "n", "ത" to "th", "ഥ" to "th", "ദ" to "d", "ധ" to "dh", "ന" to "n", "പ" to "p",
    "ഫ" to "ph", "ബ" to "b", "ഭ" to "bh", "മ" to "m", "യ" to "y", "ര" to "r", "റ" to "r", "ല" to "l", "ള" to "l", "ഴ" to "zh", "വ" to "v",
    "ശ" to "sh", "ഷ" to "sh", "സ" to "s", "ഹ" to "h",
)

internal val CONS_TA: Map<String, String> = mapOf(
    "க" to "k", "ங" to "ng", "ச" to "s", "ஞ" to "nj", "ட" to "t", "ண" to "n", "த" to "th", "ந" to "n", "ன" to "n", "ப" to "p", "ம" to "m",
    "ய" to "y", "ர" to "r", "ற" to "r", "ல" to "l", "ள" to "l", "ழ" to "zh", "வ" to "v", "ஜ" to "j", "ஷ" to "sh", "ஸ" to "s", "ஹ" to "h",
    "ஶ" to "sh",
)

internal val CONS_HI: Map<String, String> = mapOf(
    "क" to "k", "ख" to "kh", "ग" to "g", "घ" to "gh", "ङ" to "n", "च" to "ch", "छ" to "chh", "ज" to "j", "झ" to "jh", "ञ" to "n",
    "ट" to "t", "ठ" to "th", "ड" to "d", "ढ" to "dh", "ण" to "n", "त" to "t", "थ" to "th", "द" to "d", "ध" to "dh", "न" to "n",
    "प" to "p", "फ" to "ph", "ब" to "b", "भ" to "bh", "म" to "m", "य" to "y", "र" to "r", "ल" to "l", "व" to "v", "श" to "sh",
    "ष" to "sh", "स" to "s", "ह" to "h", "ळ" to "l",
)

internal val CONJ_ML: Map<String, String> = mapOf(
    "ന്റ" to "nt", "ൻ്റ" to "nt", "ൻറ" to "nt", "റ്റ" to "tt", "ങ്ങ" to "ng", "ങ്ക" to "nk", "ഞ്ഞ" to "nj", "ഞ്ച" to "nch", "ഞ്ജ" to "nj",
    "ച്ച" to "ch", "ച്ഛ" to "ch", "ട്ട" to "tt", "ണ്ട" to "nd", "ണ്ണ" to "nn", "ത്ത" to "th", "ന്ത" to "nth", "ന്ദ" to "nd",
    "ന്ധ" to "ndh", "ദ്ധ" to "dh", "മ്പ" to "mb", "ക്ഷ" to "ksh", "ജ്ഞ" to "njn", "ക്ക" to "kk", "ഗ്ഗ" to "gg", "പ്പ" to "pp",
    "ബ്ബ" to "bb", "മ്മ" to "mm", "ന്ന" to "nn", "യ്യ" to "yy", "ല്ല" to "ll", "ള്ള" to "ll", "വ്വ" to "vv", "ശ്ശ" to "ssh",
    "സ്സ" to "ss", "ജ്ജ" to "jj", "ദ്ദ" to "dd", "ഡ്ഡ" to "dd",
)

internal val CONJ_TA: Map<String, String> = mapOf(
    "க்ஷ" to "ksh", "க்க" to "kk", "ங்க" to "ng", "ச்ச" to "ch", "ஞ்ச" to "nj", "ஞ்ஞ" to "nj", "ட்ட" to "tt", "ண்ட" to "nd",
    "ண்ண" to "nn", "த்த" to "th", "ந்த" to "ndh", "ந்ந" to "nn", "ப்ப" to "pp", "ம்ப" to "mb", "ம்ம" to "mm", "ய்ய" to "yy",
    "ல்ல" to "ll", "ள்ள" to "ll", "வ்வ" to "vv", "ற்ற" to "tr", "ன்ற" to "ndr", "ன்ன" to "nn", "ஜ்ஜ" to "jj", "ஸ்ஸ" to "ss",
)

internal val CONJ_HI: Map<String, String> = mapOf(
    "ज्ञ" to "gy", "क्ष" to "ksh", "च्च" to "cch", "च्छ" to "cch",
)

internal val IND_ML: Map<String, String> = mapOf(
    "അ" to "a", "ആ" to "aa", "ഇ" to "i", "ഈ" to "ee", "ഉ" to "u", "ഊ" to "oo", "ഋ" to "ri", "എ" to "e", "ഏ" to "e", "ഐ" to "ai",
    "ഒ" to "o", "ഓ" to "o", "ഔ" to "au",
)

internal val IND_TA: Map<String, String> = mapOf(
    "அ" to "a", "ஆ" to "aa", "இ" to "i", "ஈ" to "ee", "உ" to "u", "ஊ" to "oo", "எ" to "e", "ஏ" to "e", "ஐ" to "ai", "ஒ" to "o",
    "ஓ" to "o", "ஔ" to "au",
)

internal val IND_HI: Map<String, String> = mapOf(
    "अ" to "a", "आ" to "aa", "इ" to "i", "ई" to "ee", "उ" to "u", "ऊ" to "oo", "ऋ" to "ri", "ए" to "e", "ऐ" to "ai", "ओ" to "o",
    "औ" to "au", "ऑ" to "o", "ऍ" to "e",
)

internal val DEP_ML: Map<String, String> = mapOf(
    "ാ" to "aa", "ി" to "i", "ീ" to "ee", "ു" to "u", "ൂ" to "oo", "ൃ" to "ri", "െ" to "e", "േ" to "e", "ൈ" to "ai", "ൊ" to "o",
    "ോ" to "o", "ൌ" to "au", "ൗ" to "au",
)

internal val DEP_TA: Map<String, String> = mapOf(
    "ா" to "aa", "ி" to "i", "ீ" to "ee", "ு" to "u", "ூ" to "oo", "ெ" to "e", "ே" to "e", "ை" to "ai", "ொ" to "o", "ோ" to "o",
    "ௌ" to "au",
)

internal val DEP_HI: Map<String, String> = mapOf(
    "ा" to "aa", "ि" to "i", "ी" to "ee", "ु" to "u", "ू" to "oo", "ृ" to "ri", "े" to "e", "ै" to "ai", "ो" to "o", "ौ" to "au",
    "ॉ" to "o", "ॅ" to "e",
)

internal val WORDS_ML: Map<String, String> = mapOf(
    "ഞാൻ" to "njan", "നീ" to "nee",
)

internal val WORDS_TA: Map<String, String> = mapOf(
    "ஹே" to "hey", "மௌனம்" to "mounam", "மௌனமே" to "mouname",
)

internal val WORDS_HI: Map<String, String> = mapOf(
    "में" to "mein", "मैं" to "main", "यह" to "yeh", "ये" to "ye", "वह" to "woh", "वो" to "wo", "और" to "aur", "नहीं" to "nahi",
    "हैं" to "hain", "हूँ" to "hoon", "हूं" to "hoon", "क्यों" to "kyun", "क्यूँ" to "kyun", "कि" to "ki", "पे" to "pe",
    "बहुत" to "bahut", "इंतज़ार" to "intezaar", "इंतजार" to "intezaar", "मोहब्बत" to "mohabbat", "ज़रा" to "zara", "ना" to "na",
    "न" to "na", "व" to "va", "जिंदगी" to "zindagi", "हम" to "hum", "हमको" to "humko", "हमसे" to "humse", "हमने" to "humne",
    "हमें" to "humein", "हमपे" to "humpe", "हमसफ़र" to "humsafar", "हमसफर" to "humsafar", "हमदम" to "humdum", "हमराज़" to "humraaz",
    "मैंने" to "maine", "तूने" to "tune", "कई" to "kai", "चाहिए" to "chahiye", "चाहिये" to "chahiye", "ज़हर" to "zeher", "यूँ" to "yun",
    "यूं" to "yun", "भाई" to "bhai", "राधा" to "radha", "कृष्ण" to "krishna", "वक़्त" to "waqt", "वक्त" to "waqt", "वफ़ा" to "wafa",
    "वफा" to "wafa", "बेवफ़ा" to "bewafa", "बेवफा" to "bewafa", "बेवफ़ाई" to "bewafaai", "बेवफाई" to "bewafaai", "वापस" to "waapas",
    "वादा" to "waada", "वाला" to "waala", "वाली" to "waali", "वाले" to "waale", "वहाँ" to "wahaan", "वहां" to "wahaan", "वहीं" to "wahin",
    "वही" to "wahi", "जीवन" to "jeevan", "यौवन" to "yauvan",
)

internal val CHILLU: Map<String, String> = mapOf(
    "ൻ" to "n", "ർ" to "r", "ൽ" to "l", "ൾ" to "l", "ൺ" to "n", "ൿ" to "k",
)

internal val NUKTA: Map<String, String> = mapOf(
    "क" to "q", "ख" to "kh", "ग" to "gh", "ज" to "z", "ड" to "d", "ढ" to "dh", "फ" to "f",
)

internal val VOICED: Map<String, String> = mapOf(
    "க" to "g", "ட" to "d", "த" to "dh", "ப" to "b",
)

/** Ready-made looks. Each lists only what differs from the plain style. */
val LOOKS: Map<String, Map<String, Any>> = linkedMapOf(
    "Turmeric" to emptyMap(),
    "Karaoke" to mapOf("font" to "Poppins", "weight" to 700.0, "size" to 7.4, "karaoke" to "fill", "color" to "#FFFFFF", "active_color" to "#FFD23F", "sung_color" to "#FFD23F", "outline" to 4.0, "shadow" to 3.0, "shadow_blur" to 16.0, "lines" to "scroll", "around" to 1.0, "y" to 0.5),
    "Reel bold" to mapOf("font" to "Anton", "weight" to 400.0, "size" to 10.5, "case" to "upper", "karaoke" to "word", "color" to "#FFFFFF", "active_color" to "#FFE14A", "sung_color" to "#FFFFFF", "outline" to 7.0, "shadow" to 4.0, "letter_spacing" to 1.0),
    "Marker" to mapOf("font" to "Poppins", "weight" to 800.0, "karaoke" to "box", "active_color" to "#FFFFFF", "sung_color" to "#FFFFFF", "word_box_color" to "#FFE5484D", "outline" to 0.0, "shadow" to 3.0, "shadow_blur" to 14.0),
    "Film song" to mapOf("font" to "Playfair Display", "weight" to 600.0, "italic" to true, "size" to 7.0, "karaoke" to "fill", "color" to "#F6EBD3", "active_color" to "#F0A13A", "sung_color" to "#F0A13A", "outline" to 0.0, "shadow" to 3.0, "shadow_blur" to 22.0, "shadow_color" to "#CC000000", "enter" to "rise", "anim" to 0.25),
    "Whisper" to mapOf("font" to "Space Grotesk", "weight" to 500.0, "size" to 5.4, "case" to "lower", "karaoke" to "reveal", "color" to "#FFFFFF", "active_color" to "#FFFFFF", "sung_color" to "#FFFFFF", "outline" to 0.0, "letter_spacing" to 2.0),
    "Kuthu" to mapOf("font" to "Baloo 2", "weight" to 800.0, "size" to 10.0, "karaoke" to "pop", "color" to "#FFFFFF", "active_color" to "#7DF0C4", "sung_color" to "#FFFFFF", "outline" to 8.0, "outline_color" to "#FF1B1340", "shadow" to 8.0, "shadow_blur" to 0.0, "shadow_color" to "#FF1B1340", "enter" to "pop"),
    "Subtitle" to mapOf("font" to "Poppins", "weight" to 500.0, "size" to 5.0, "karaoke" to "none", "outline" to 0.0, "box" to true, "box_color" to "#B3000000", "shadow" to 0.0, "shadow_blur" to 0.0, "y" to 0.62),
    "Love letter" to mapOf("font" to "Pacifico", "weight" to 400.0, "size" to 7.6, "karaoke" to "word", "color" to "#FFFFFF", "active_color" to "#FF9BB3", "sung_color" to "#FFD3DD", "outline" to 0.0, "shadow" to 4.0, "shadow_blur" to 18.0, "line_height" to 1.35),
)

/** Ready-made colours. */
val GRADES: Map<String, Map<String, Any>> = linkedMapOf(
    "Original" to emptyMap(),
    "Bright and clean" to mapOf("brightness" to 14.0, "contrast" to 8.0, "shadows" to 18.0, "saturation" to 8.0),
    "Warm evening" to mapOf("warmth" to 32.0, "contrast" to 10.0, "highlights" to -15.0, "saturation" to 8.0, "vignette" to 22.0),
    "Cool night" to mapOf("warmth" to -34.0, "brightness" to -8.0, "contrast" to 16.0, "saturation" to -10.0, "vignette" to 35.0),
    "Punchy" to mapOf("contrast" to 30.0, "saturation" to 28.0, "sharpness" to 25.0),
    "Faded film" to mapOf("contrast" to -12.0, "saturation" to -22.0, "warmth" to 10.0, "curves" to mapOf("rgb" to listOf(listOf(0.0, 0.09), listOf(0.5, 0.52), listOf(1.0, 0.94)))),
    "Black and white" to mapOf("saturation" to -100.0, "contrast" to 18.0, "vignette" to 20.0),
)

/** Ready-made sound settings. */
val SOUNDS: Map<String, Map<String, Any>> = linkedMapOf(
    "Original" to emptyMap(),
    "Slowed and reverb" to mapOf("tempo" to 0.85, "pitch" to -2.0, "reverb" to 0.35, "reverb_size" to 0.8, "bass" to 2.0, "treble" to -1.5),
    "Nightcore" to mapOf("tempo" to 1.2, "pitch" to 3.0, "treble" to 2.0),
    "Clear vocals" to mapOf("highpass" to 90.0, "presence" to 3.0, "comp_on" to true, "comp_threshold" to -20.0, "comp_makeup" to 3.0),
    "Clean recording" to mapOf("denoise" to 0.6, "pops" to 0.5, "rumble" to 0.5, "deess" to 0.4),
    "Studio voice" to mapOf("denoise" to 0.5, "pops" to 0.5, "rumble" to 0.5, "deess" to 0.5, "warmth" to 1.5, "presence" to 2.5, "air" to 2.0, "comp_on" to true, "comp_threshold" to -22.0, "comp_makeup" to 4.0, "reverb" to 0.08, "reverb_size" to 0.4),
    "Karaoke stage" to mapOf("denoise" to 0.4, "pops" to 0.5, "rumble" to 0.5, "deess" to 0.4, "presence" to 2.0, "comp_on" to true, "comp_threshold" to -24.0, "comp_ratio" to 4.0, "comp_makeup" to 5.0, "reverb" to 0.28, "reverb_size" to 0.7, "echo" to 0.14, "echo_time" to 0.28, "double" to 0.25),
    "Loud for phones" to mapOf("highpass" to 60.0, "comp_on" to true, "comp_threshold" to -22.0, "comp_ratio" to 4.0, "comp_makeup" to 6.0, "presence" to 2.0),
    "Concert hall" to mapOf("reverb" to 0.4, "reverb_size" to 0.92, "reverb_damping" to 0.35, "echo" to 0.08, "echo_time" to 0.22),
    "Lo-fi" to mapOf("highpass" to 180.0, "treble" to -10.0, "presence" to -2.0, "comp_on" to true, "comp_ratio" to 5.0, "pitch" to -0.5, "tempo" to 0.95),
)

/** A look never changes these, unless it says so. */
val LOOK_KEEPS = setOf("x", "y", "width", "align", "lines", "around", "dim")
