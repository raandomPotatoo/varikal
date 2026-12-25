"""Ready-made looks. Each lists only what differs from the default Style."""

PRESETS: dict[str, dict] = {
    "Turmeric": {},
    "Karaoke": dict(font="Poppins", weight=700, size=7.4, karaoke="fill", color="#FFFFFF", active_color="#FFD23F",
                    sung_color="#FFD23F", outline=4, shadow=3, shadow_blur=16, lines="scroll", around=1, y=0.5),
    "Reel bold": dict(font="Anton", weight=400, size=10.5, case="upper", karaoke="word", color="#FFFFFF",
                      active_color="#FFE14A", sung_color="#FFFFFF", outline=7, shadow=4, letter_spacing=1),
    "Marker": dict(font="Poppins", weight=800, karaoke="box", active_color="#FFFFFF", sung_color="#FFFFFF",
                   word_box_color="#FFE5484D", outline=0, shadow=3, shadow_blur=14),
    "Film song": dict(font="Playfair Display", weight=600, italic=True, size=7, karaoke="fill", color="#F6EBD3",
                      active_color="#F0A13A", sung_color="#F0A13A", outline=0, shadow=3, shadow_blur=22,
                      shadow_color="#CC000000", enter="rise", anim=0.25),
    "Whisper": dict(font="Space Grotesk", weight=500, size=5.4, case="lower", karaoke="reveal", color="#FFFFFF",
                    active_color="#FFFFFF", sung_color="#FFFFFF", outline=0, letter_spacing=2),
    "Kuthu": dict(font="Baloo 2", weight=800, size=10, karaoke="pop", color="#FFFFFF", active_color="#7DF0C4",
                  sung_color="#FFFFFF", outline=8, outline_color="#FF1B1340", shadow=8, shadow_blur=0,
                  shadow_color="#FF1B1340", enter="pop"),
    "Subtitle": dict(font="Poppins", weight=500, size=5, karaoke="none", outline=0, box=True, box_color="#B3000000",
                     shadow=0, shadow_blur=0, y=0.62),
    "Love letter": dict(font="Pacifico", weight=400, size=7.6, karaoke="word", color="#FFFFFF", active_color="#FF9BB3",
                        sung_color="#FFD3DD", outline=0, shadow=4, shadow_blur=18, line_height=1.35),
}

# A preset changes the look but never where the caption sits, unless it says so.
KEEP = ("x", "y", "width", "align", "lines", "around", "dim")
