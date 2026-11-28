"""Proste tłumaczenia PL / EN."""
import json
import locale
import os
import string

CONFIG_DIR = os.path.join(os.path.expanduser("~/.config"), "linux-project-mastering-audio")
CONFIG = os.path.join(CONFIG_DIR, "settings.json")

S = {
    "pl": {
        # start
        "loading_engine": "Ładowanie silnika audio…",
        "loading_ui": "Przygotowywanie interfejsu…",
        "ready": "Gotowe",
        # wspólne
        "tab_vocal": "Wokal",
        "tab_album": "Album",
        "choose_files": "Wybierz pliki…",
        "add_files": "Dodaj pliki",
        "clear": "Wyczyść listę",
        "remove": "Usuń",
        "analyzing": "Analiza…",
        "rendering": "Przetwarzanie…",
        "analysis_failed": "Nie udało się wczytać pliku",
        "files_filter": "Pliki audio",
        "images_filter": "Obrazy PNG",
        "error": "Błąd",
        "close": "Zamknij",
        "cancel": "Anuluj",
        "open_folder": "Otwórz folder",
        "about": "O programie",
        "language": "Język",
        "quit": "Zakończ",
        "about_comments": "Mastering ścieżek wokalu i normalizacja głośności albumu.",
        "made_by": "made by: JGu",
        "supported_by": "Supported by Claude",
        "lang_restart": "Język zostanie zmieniony po ponownym uruchomieniu.",
        "quit_busy_title": "Praca w toku",
        "quit_busy_body": "Zamknięcie przerwie przetwarzanie. Zakończyć?",
        "play": "Odtwórz",
        "pause": "Pauza",
        # wokal
        "v_drop_title": "Przeciągnij ścieżki wokalu",
        "v_drop_sub": "1–20 plików WAV: wokal główny, dopowiedzi, chórki… – kolejność według nazw",
        "v_tracks": "Ścieżki wokalu",
        "v_style": "Mastering wokalu",
        "v_style_sub": "Wybór ustawia wszystkie ścieżki – każdą możesz potem zmienić osobno",
        "vp_studio": "Studio",
        "vp_radio": "Radio",
        "vp_warm": "Ciepły",
        "vp_space": "Przestrzeń",
        "vp_rap": "Rap",
        "vp_studio_d": "Czysty i przejrzysty, z delikatnym pogłosem",
        "vp_radio_d": "Wysunięty do przodu, jasny, z krótkim echem",
        "vp_warm_d": "Miękki i pełny, z aksamitnym pogłosem",
        "vp_space_d": "Dużo powietrza i długie echo",
        "vp_rap_d": "Twardy i wyraźny, sucho i blisko",
        "volume": "Głośność",
        "fx": "Pogłos / echo",
        "mute": "Wycisz",
        "listen": "Odsłuch na żywo",
        "listen_sub": "Suwaki działają w trakcie odtwarzania",
        "meter_ok": "Poziom OK",
        "meter_hot": "Za głośno – ścisz suwaki (wynik i tak zostanie zabezpieczony przed przesterem)",
        "merge": "Scal wszystkie ścieżki w jedną",
        "merging": "Scalanie ścieżek…",
        "merge_save_title": "Zapisz scalony wokal",
        "merge_done_title": "Wokal scalony",
        "merge_done_body": "Zapisano: {name}\n{lufs:.1f} LUFS · szczyt {tp:.1f} dBTP",
        "merge_limited": "\nSzczyty zabezpieczono limiterem ({db:.1f} dB).",
        "merged_suffix": "wokal_scalony",
        "count_dur": "{count} · {dur}",
        # album
        "a_drop_title": "Przeciągnij gotowe utwory albumu",
        "a_drop_sub": "Zmiksowane i zmasterowane WAV-y – kolejność według nazw plików",
        "a_tracks": "Utwory",
        "a_norm": "Normalizacja głośności",
        "a_norm_sub": "Równy poziom całej płyty i ochrona przed przesterem",
        "target": "Poziom docelowy",
        "target_streaming": "Streaming – Spotify, YouTube (−14 LUFS)",
        "target_apple": "Apple Music (−16 LUFS)",
        "target_cd": "CD / sklep (−10 LUFS)",
        "target_loud": "Głośno – klub, rap (−8 LUFS)",
        "mode": "Sposób wyrównania",
        "mode_loud_parts": "Równe refreny (zalecane)",
        "mode_integrated": "Równa średnia głośność",
        "mode_album_gain": "Jedno wzmocnienie dla płyty (zachowaj różnice z miksu)",
        "track_meta": "{dur} · {lufs:.1f} LUFS · szczyt {tp:.1f} dBTP",
        "change": " → zmiana ≈ {db:+.1f} dB",
        "output": "Zapis",
        "wav_quality": "Jakość WAV",
        "wav_cd": "CD – 16 bit / 44,1 kHz",
        "wav_hires": "Hi-Res – 24 bit, oryginalna częstotliwość",
        "formats": "Formaty",
        "artist": "Wykonawca",
        "album": "Album",
        "cover": "Okładka (PNG)",
        "cover_none": "Brak – przeciągnij PNG lub kliknij",
        "cover_remove": "Usuń okładkę",
        "normalize": "Normalizuj",
        "normalizing": "Normalizacja… {done}/{total}",
        "done_title": "Album gotowy",
        "done_body": "Zapisano {count} w folderze „normalized”.",
        "show_report": "Raport",
        "no_format": "Wybierz przynajmniej jeden format.",
        "notif_done": "Gotowe – {count}",
        "notif_merge": "Wokal scalony",
        "report_title": "Linux Project Mastering Audio – normalizacja albumu",
        "report_target": "Cel: {target}; sposób: {mode}; limit szczytu {ceil:.1f} dBTP",
        "col_track": "Utwór",
        "col_before": "Przed LUFS/TP",
        "col_after": "Po LUFS/TP",
        "col_chorus": "Refren",
        "report_chorus": "Refren = głośność głośnych fragmentów (95. percentyl short-term) przed > po; w trybie „Równe refreny” to ona jest wyrównywana.",
        "terminal": "Terminal – co się dzieje",
        "terminal_clear": "Wyczyść",
        "report_units": "LUFS = głośność zintegrowana (EBU R128), TP = true peak w dBTP.",
    },
    "en": {
        "loading_engine": "Loading audio engine…",
        "loading_ui": "Preparing interface…",
        "ready": "Ready",
        "tab_vocal": "Vocals",
        "tab_album": "Album",
        "choose_files": "Choose files…",
        "add_files": "Add files",
        "clear": "Clear list",
        "remove": "Remove",
        "analyzing": "Analyzing…",
        "rendering": "Processing…",
        "analysis_failed": "Could not read the file",
        "files_filter": "Audio files",
        "images_filter": "PNG images",
        "error": "Error",
        "close": "Close",
        "cancel": "Cancel",
        "open_folder": "Open folder",
        "about": "About",
        "language": "Language",
        "quit": "Quit",
        "about_comments": "Vocal track mastering and album loudness normalization.",
        "made_by": "made by: JGu",
        "supported_by": "Supported by Claude",
        "lang_restart": "The language will change after restarting the app.",
        "quit_busy_title": "Work in progress",
        "quit_busy_body": "Closing will stop processing. Quit anyway?",
        "play": "Play",
        "pause": "Pause",
        "v_drop_title": "Drop your vocal tracks",
        "v_drop_sub": "1–20 WAV files: lead vocal, ad-libs, backing vocals… – ordered by file name",
        "v_tracks": "Vocal tracks",
        "v_style": "Vocal mastering",
        "v_style_sub": "Sets all tracks – you can change each one separately afterwards",
        "vp_studio": "Studio",
        "vp_radio": "Radio",
        "vp_warm": "Warm",
        "vp_space": "Space",
        "vp_rap": "Rap",
        "vp_studio_d": "Clean, clear, subtle reverb",
        "vp_radio_d": "Upfront, bright, short echo",
        "vp_warm_d": "Soft, full, velvet reverb",
        "vp_space_d": "Lots of air, long echo",
        "vp_rap_d": "Hard, crisp, dry and close",
        "volume": "Volume",
        "fx": "Reverb / echo",
        "mute": "Mute",
        "listen": "Live listening",
        "listen_sub": "Sliders work while playing",
        "meter_ok": "Level OK",
        "meter_hot": "Too loud – lower the sliders (the result is clip-protected anyway)",
        "merge": "Merge all tracks into one",
        "merging": "Merging tracks…",
        "merge_save_title": "Save merged vocal",
        "merge_done_title": "Vocal merged",
        "merge_done_body": "Saved: {name}\n{lufs:.1f} LUFS · peak {tp:.1f} dBTP",
        "merge_limited": "\nPeaks were limited ({db:.1f} dB).",
        "merged_suffix": "vocal_merged",
        "count_dur": "{count} · {dur}",
        "a_drop_title": "Drop the finished album tracks",
        "a_drop_sub": "Mixed and mastered WAVs – ordered by file name",
        "a_tracks": "Tracks",
        "a_norm": "Loudness normalization",
        "a_norm_sub": "Even level across the whole album and protection against clipping",
        "target": "Target level",
        "target_streaming": "Streaming – Spotify, YouTube (−14 LUFS)",
        "target_apple": "Apple Music (−16 LUFS)",
        "target_cd": "CD / store (−10 LUFS)",
        "target_loud": "Loud – club, rap (−8 LUFS)",
        "mode": "Matching method",
        "mode_loud_parts": "Equal choruses (recommended)",
        "mode_integrated": "Equal average loudness",
        "mode_album_gain": "One gain for the whole album (keep mix differences)",
        "track_meta": "{dur} · {lufs:.1f} LUFS · peak {tp:.1f} dBTP",
        "change": " → change ≈ {db:+.1f} dB",
        "output": "Output",
        "wav_quality": "WAV quality",
        "wav_cd": "CD – 16 bit / 44.1 kHz",
        "wav_hires": "Hi-Res – 24 bit, original sample rate",
        "formats": "Formats",
        "artist": "Artist",
        "album": "Album",
        "cover": "Cover (PNG)",
        "cover_none": "None – drop a PNG or click",
        "cover_remove": "Remove cover",
        "normalize": "Normalize",
        "normalizing": "Normalizing… {done}/{total}",
        "done_title": "Album ready",
        "done_body": "Saved {count} to the “normalized” folder.",
        "show_report": "Report",
        "no_format": "Choose at least one format.",
        "notif_done": "Done – {count}",
        "notif_merge": "Vocal merged",
        "report_title": "Linux Project Mastering Audio – album normalization",
        "report_target": "Target: {target}; method: {mode}; peak ceiling {ceil:.1f} dBTP",
        "col_track": "Track",
        "col_before": "Before LUFS/TP",
        "col_after": "After LUFS/TP",
        "col_chorus": "Chorus",
        "report_chorus": "Chorus = loudness of the loud parts (95th percentile short-term) before > after; “Equal choruses” mode matches this value.",
        "terminal": "Terminal – what's going on",
        "terminal_clear": "Clear",
        "report_units": "LUFS = integrated loudness (EBU R128), TP = true peak in dBTP.",
    },
}


# 0.3.0: mastering miksu, pułap zależny od celu, wykres płyty, odsłuch A/B
S["pl"].update({
    "a_master": "Mastering miksu",
    "a_master_sub": "Opcjonalnie: lekka obróbka całego utworu przed normalizacją",
    "master_style": "Charakter",
    "mp_off": "Bez masteringu",
    "mp_off_d": "Tylko normalizacja – brzmienie bez zmian",
    "mp_gentle": "Delikatny",
    "mp_gentle_d": "Lekkie sklejenie miksu i odrobina powietrza",
    "mp_warm": "Ciepły",
    "mp_warm_d": "Pełniejszy dół, łagodniejsza góra, nasycenie",
    "mp_modern": "Nowoczesny",
    "mp_modern_d": "Czysty środek, więcej obecności i blasku",
    "mp_punch": "Mocny",
    "mp_punch_d": "Wyraźny dół i atak, mocniejsza kompresja",
    "ceiling_info": "Limit szczytów {ceil:.1f} dBTP",
    "ceiling_info_loud": "Limit szczytów {ceil:.1f} dBTP (głośny master)",
    "report_master": "Mastering: {name}",
    "col_limiter": "Limiter",
    "report_squash": "UWAGA: w utworach {tracks} limiter ściął szczyty o ponad {db:.0f} dB – mogą brzmieć płasko. "
                     "Rozważ niższy poziom docelowy albo tryb „Jedno wzmocnienie dla płyty”.",
    "report_lra": "LRA = zakres dynamiki (EBU R128) przed > po; im mniejszy, tym bardziej ściśnięty utwór.",
    "report_limiter": "Limiter = o ile dB ścięto najwyższy szczyt; powyżej 3 dB utwór może brzmieć płasko (!).",
    "warn_squash": "\n\n⚠ W utworach {tracks} limiter mocno ściął szczyty – szczegóły w raporcie.",
    "chart_title": "Płyta w liczbach",
    "chart_sub": "Głośność utworów przed i po (LUFS) oraz zakres dynamiki (LRA)",
    "chart_before": "przed",
    "chart_after": "po",
    "chart_pred": "po (przewidywane)",
    "chart_target": "cel",
    "ab_title": "Odsłuch A/B",
    "ab_sub": "Oryginał i wynik grają z tą samą głośnością – słychać tylko różnicę brzmienia",
    "ab_track": "Utwór",
    "ab_a": "A · oryginał",
    "ab_b": "B · po",
    "ab_matched": "Obie wersje wyrównane do {lufs:.1f} LUFS",
    "theme": "Motyw",
    "a_tracks_sub": "Kolejność według nazw plików – przeciągnij, aby dodać kolejne",
    "tshort_streaming": "Streaming · −14 LUFS",
    "tshort_apple": "Apple Music · −16 LUFS",
    "tshort_cd": "CD / sklep · −10 LUFS",
    "tshort_loud": "Głośno · −8 LUFS",
    "tshort_manual": "Własny",
    "tdesc_streaming": "Spotify, YouTube, Tidal, Amazon",
    "tdesc_apple": "Apple Music / iTunes Sound Check",
    "tdesc_cd": "Płyta CD i pliki „jak ze sklepu”",
    "tdesc_loud": "Klub, rap, EDM – bardzo głośno",
    "tdesc_manual": "MANUAL – wartość wpisana poniżej",
    "target_manual": "Własny poziom ({lufs:.1f} LUFS)",
    "manual_lufs": "Własny poziom (LUFS)",
    "manual_hint": "Od −30 do −5. Typowo: streaming −14 · Apple −16 · CD −9…−12 · klub −6…−8. Im głośniej, tym mniej dynamiki.",
    "mshort_loud_parts": "Równe refreny",
    "mshort_integrated": "Równa średnia",
    "mshort_album_gain": "Jedno wzmocnienie",
    "mdesc_loud_parts": "Zalecane – refreny równo głośne, zwrotki zachowują dynamikę",
    "mdesc_integrated": "Każdy utwór ma identyczną średnią głośność",
    "mdesc_album_gain": "Cała płyta podgłośniona tak samo – zostają różnice z miksu",
    "wshort_cd": "CD · 16 bit",
    "wshort_hires": "Hi-Res · 24 bit",
    "wdesc_cd": "44,1 kHz z ditherem – do wypalenia na płycie",
    "wdesc_hires": "Oryginalna częstotliwość próbkowania",
    "ab_m": "Chwilowa (400 ms)",
    "ab_s": "Krótkookresowa (3 s)",
    "ab_i": "Zintegrowana (cały utwór)",
    "ab_files": "Pliki: A {a:.1f} LUFS · B {b:.1f} LUFS – głośniejszą wersję ściszono o {d:.1f} dB, żeby porównanie było uczciwe",
    "ab_calc": "Liczenie głośności…",
    "vp_pop": "Pop",
    "vp_pop_d": "Jasny i do przodu, gęsta kompresja",
    "vp_acoustic": "Akustyczny",
    "vp_acoustic_d": "Naturalny, lekka kompresja, mała sala",
    "vp_rnb": "R&B / Soul",
    "vp_rnb_d": "Ciepły i gładki, długi pogłos z echem",
    "vp_podcast": "Mowa",
    "vp_podcast_d": "Podcast, lektor – sucho i wyraźnie",
    "vp_lofi": "Lo-fi",
    "vp_lofi_d": "Wąskie pasmo, nasycenie, vintage",
    "vp_autotune": "AUTO-TUNE",
    "vp_autotune_d": "Twarda korekcja wysokości – robotyczny wokal",
    "vp_manual": "MANUAL",
    "vp_manual_d": "Wszystko ustawiasz suwakami",
    "v_manual": "Mastering ręczny (MANUAL)",
    "v_manual_sub": "Działa na ścieżki z opcją MANUAL – zmiany słychać po ok. sekundzie",
    "mt_tone": "Barwa (EQ)",
    "mt_dyn": "Kompresja",
    "mt_clean": "De-esser i nasycenie",
    "mt_space": "Przestrzeń",
    "mk_lowcut": "Filtr dołu",
    "mk_body": "Ciało 200 Hz",
    "mk_mud": "Błoto 350 Hz",
    "mk_presence": "Obecność 3,5 kHz",
    "mk_air": "Powietrze 12 kHz",
    "mk_deess": "De-esser",
    "mk_comp_thr": "Próg",
    "mk_comp_ratio": "Stopień",
    "mk_attack": "Atak",
    "mk_release": "Powrót",
    "mk_saturation": "Nasycenie",
    "mk_reverb_size": "Pogłos",
    "mk_predelay": "Opóźnienie pogłosu",
    "mk_echo_ms": "Echo",
    "mk_echo_fb": "Powtórzenia echa",
    "mk_reset": "Przywróć ustawienia Studio",
    "off": "wył.",
    "pv_track": "Próbka – utwór",
    "pv_sub": "20 s najgłośniejszego fragmentu z wybranym masteringiem i poziomem",
    "pv_play": "Odsłuchaj próbkę",
    "pv_busy": "Przygotowanie próbki…",
    "pv_desc": "Próbka 20 s: {name} · mastering: {preset} · {target}",
    "ab_stale": "Zmieniono ustawienia – kliknij NORMALIZUJ albo „Odsłuchaj próbkę”, żeby usłyszeć nowy wynik.",
    "theme_system": "Systemowy",
    "theme_neon": "Neon Studio",
    "theme_holo": "Hologram",
    "theme_analog": "Konsola analogowa",
    "theme_pro": "Studio Pro (ergonomiczny)",
    "theme_aurora": "Aurora (jasny/ciemny jak system)",
})
S["en"].update({
    "a_master": "Mix mastering",
    "a_master_sub": "Optional: light processing of the whole track before normalization",
    "master_style": "Character",
    "mp_off": "No mastering",
    "mp_off_d": "Normalization only – sound unchanged",
    "mp_gentle": "Gentle",
    "mp_gentle_d": "Light glue and a touch of air",
    "mp_warm": "Warm",
    "mp_warm_d": "Fuller lows, softer highs, saturation",
    "mp_modern": "Modern",
    "mp_modern_d": "Clean mids, more presence and sparkle",
    "mp_punch": "Punchy",
    "mp_punch_d": "Solid low end and attack, firmer compression",
    "ceiling_info": "Peak ceiling {ceil:.1f} dBTP",
    "ceiling_info_loud": "Peak ceiling {ceil:.1f} dBTP (loud master)",
    "report_master": "Mastering: {name}",
    "col_limiter": "Limiter",
    "report_squash": "WARNING: in tracks {tracks} the limiter cut peaks by more than {db:.0f} dB – they may sound flat. "
                     "Consider a lower target or the “One gain for the whole album” method.",
    "report_lra": "LRA = loudness range (EBU R128) before > after; the smaller, the more squashed the track.",
    "report_limiter": "Limiter = how many dB the highest peak was cut; above 3 dB a track may sound flat (!).",
    "warn_squash": "\n\n⚠ In tracks {tracks} the limiter cut peaks hard – see the report.",
    "chart_title": "The album in numbers",
    "chart_sub": "Track loudness before and after (LUFS) and loudness range (LRA)",
    "chart_before": "before",
    "chart_after": "after",
    "chart_pred": "after (predicted)",
    "chart_target": "target",
    "ab_title": "A/B listening",
    "ab_sub": "Original and result play at the same loudness – you hear only the difference in sound",
    "ab_track": "Track",
    "ab_a": "A · original",
    "ab_b": "B · after",
    "ab_matched": "Both versions matched to {lufs:.1f} LUFS",
    "theme": "Theme",
    "a_tracks_sub": "Ordered by file name – drop more files to add them",
    "tshort_streaming": "Streaming · −14 LUFS",
    "tshort_apple": "Apple Music · −16 LUFS",
    "tshort_cd": "CD / store · −10 LUFS",
    "tshort_loud": "Loud · −8 LUFS",
    "tshort_manual": "Custom",
    "tdesc_streaming": "Spotify, YouTube, Tidal, Amazon",
    "tdesc_apple": "Apple Music / iTunes Sound Check",
    "tdesc_cd": "CD and “store-ready” files",
    "tdesc_loud": "Club, rap, EDM – very loud",
    "tdesc_manual": "MANUAL – the value typed below",
    "target_manual": "Custom level ({lufs:.1f} LUFS)",
    "manual_lufs": "Custom level (LUFS)",
    "manual_hint": "From −30 to −5. Typical: streaming −14 · Apple −16 · CD −9…−12 · club −6…−8. Louder means less dynamics.",
    "mshort_loud_parts": "Equal choruses",
    "mshort_integrated": "Equal average",
    "mshort_album_gain": "One album gain",
    "mdesc_loud_parts": "Recommended – choruses equally loud, verses keep their dynamics",
    "mdesc_integrated": "Every track gets the same average loudness",
    "mdesc_album_gain": "The whole album raised by the same amount – mix differences stay",
    "wshort_cd": "CD · 16 bit",
    "wshort_hires": "Hi-Res · 24 bit",
    "wdesc_cd": "44.1 kHz with dither – ready to burn",
    "wdesc_hires": "Original sample rate",
    "ab_m": "Momentary (400 ms)",
    "ab_s": "Short-term (3 s)",
    "ab_i": "Integrated (whole track)",
    "ab_files": "Files: A {a:.1f} LUFS · B {b:.1f} LUFS – the louder one is turned down by {d:.1f} dB for a fair comparison",
    "ab_calc": "Measuring loudness…",
    "vp_pop": "Pop",
    "vp_pop_d": "Bright and upfront, dense compression",
    "vp_acoustic": "Acoustic",
    "vp_acoustic_d": "Natural, light compression, small room",
    "vp_rnb": "R&B / Soul",
    "vp_rnb_d": "Warm and smooth, long reverb with echo",
    "vp_podcast": "Speech",
    "vp_podcast_d": "Podcast, voice-over – dry and clear",
    "vp_lofi": "Lo-fi",
    "vp_lofi_d": "Narrow band, saturation, vintage",
    "vp_autotune": "AUTO-TUNE",
    "vp_autotune_d": "Hard pitch correction – robotic vocal",
    "vp_manual": "MANUAL",
    "vp_manual_d": "You set everything with sliders",
    "v_manual": "Manual mastering (MANUAL)",
    "v_manual_sub": "Applies to tracks set to MANUAL – changes are heard after about a second",
    "mt_tone": "Tone (EQ)",
    "mt_dyn": "Compression",
    "mt_clean": "De-esser & saturation",
    "mt_space": "Space",
    "mk_lowcut": "Low cut",
    "mk_body": "Body 200 Hz",
    "mk_mud": "Mud 350 Hz",
    "mk_presence": "Presence 3.5 kHz",
    "mk_air": "Air 12 kHz",
    "mk_deess": "De-esser",
    "mk_comp_thr": "Threshold",
    "mk_comp_ratio": "Ratio",
    "mk_attack": "Attack",
    "mk_release": "Release",
    "mk_saturation": "Saturation",
    "mk_reverb_size": "Reverb",
    "mk_predelay": "Pre-delay",
    "mk_echo_ms": "Echo",
    "mk_echo_fb": "Echo repeats",
    "mk_reset": "Reset to Studio",
    "off": "off",
    "pv_track": "Preview – track",
    "pv_sub": "20 s of the loudest part with the chosen mastering and level",
    "pv_play": "Listen to preview",
    "pv_busy": "Preparing preview…",
    "pv_desc": "20 s preview: {name} · mastering: {preset} · {target}",
    "ab_stale": "Settings changed – click NORMALIZE or “Listen to preview” to hear the new result.",
    "theme_system": "System",
    "theme_neon": "Neon Studio",
    "theme_holo": "Hologram",
    "theme_analog": "Analog console",
    "theme_pro": "Studio Pro (ergonomic)",
    "theme_aurora": "Aurora (light/dark like the system)",
})


S["pl"].update({
    'bk_title': 'Podkład (instrumental)',
    'bk_sub': 'Odsłuch wokali na tle muzyki – podkład gra bez obróbki; domyślnie tylko do odsłuchu',
    'bk_none': 'Brak podkładu',
    'bk_choose': 'Wybierz…',
    'bk_change': 'Zmień…',
    'bk_meta': '{dur} · poziom wyrównany do wokali (ok. 2 dB głośniej)',
    'bk_in_mix': 'Dołącz podkład do scalonego pliku',
    'bk_in_mix_sub': 'Wyłączone: scalony plik zawiera tylko wokale',
    'merge_with_bk': 'Scal wokale z podkładem',
    'offset': 'Przesunięcie',
    'offset_tip': 'Przesunięcie ścieżki w czasie: + później, − wcześniej (milisekundy)',
    'one_file': 'Cały album w jednym pliku + CUE',
    'one_file_sub': 'Dodatkowo jeden plik WAV z arkuszem CUE (np. do nagrania płyty CD)',
    'one_file_busy': 'Sklejanie albumu w jeden plik…',
    'one_file_name': 'album',
    'one_file_report': 'Album w jednym pliku: {name} + {cue} ({dur}, true peak {tp:.2f} dBTP)',
    'gap': 'Przerwa między utworami',
    'gap_sub': 'Sekundy ciszy w pliku albumu (CUE oznacza ją jako pregap)',
    'xfade': 'Przenikanie (crossfade)',
    'xfade_sub': 'Sekundy płynnego przejścia; > 0 zastępuje przerwę',
    'codec_label': 'B jak w serwisie:',
    'codec_tip': 'Odsłuch wersji B po zakodowaniu i zdekodowaniu tak, jak robią to serwisy streamingowe',
    'codec_off': 'Plik (bez kodeka)',
    'codec_busy': 'Kodowanie…',
    'codec_ok': '{name}: szczyt po dekodowaniu {tp:.2f} dBTP – bez przesteru',
    'codec_over': '{name}: szczyt po dekodowaniu {tp:.2f} dBTP – kodek przesterowuje! Wybierz cel z większym zapasem',
    'spec_tip': 'Widmo w pasmach 1/3 oktawy na żywo: obie wersje z wyrównaną głośnością, słyszana wyróżniona',
    'spec_diff': 'Barwa po masteringu (B względem A, średnio): bas {low:+.1f} dB · środek {mid:+.1f} dB · góra {high:+.1f} dB',
    'ref_title': 'Utwór referencyjny',
    'ref_sub': 'Porównaj album z utworem, który brzmi tak, jak chcesz – głośność, dynamika i barwa',
    'ref_none': 'Brak referencji',
    'ref_col_ref': 'Referencja',
    'ref_col_album': 'Album',
    'ref_col_diff': 'Różnica',
    'ref_lufs': 'Głośność',
    'ref_lra': 'Dynamika (LRA)',
    'ref_tp': 'Szczyt',
    'ref_low': 'Bas (< 250 Hz)',
    'ref_mid': 'Środek',
    'ref_high': 'Góra (> 4 kHz)',
    'ref_use_level': 'Użyj poziomu referencji',
    'ref_use_master': 'Użyj proponowanego masteringu',
    'ref_use_master_n': 'Mastering: {name}',
    'ref_level_set': 'Cel ustawiony na {lufs:.1f} LUFS',
    'hint_level': 'Głośność: ustaw cel na ok. {v:.1f} LUFS, jak w referencji',
    'hint_darker': 'Album jest ciemniejszy – o {v:.1f} dB mniej góry niż referencja',
    'hint_brighter': 'Album jest jaśniejszy – o {v:.1f} dB więcej góry niż referencja',
    'hint_less_bass': 'Album ma o {v:.1f} dB mniej basu niż referencja',
    'hint_more_bass': 'Album ma o {v:.1f} dB więcej basu niż referencja',
    'hint_more_dynamic': 'Album jest bardziej dynamiczny (LRA +{v:.1f} LU) – mocniejsza kompresja zbliży go do referencji',
    'hint_less_dynamic': 'Album jest mniej dynamiczny (LRA −{v:.1f} LU) – lżejszy mastering albo niższy poziom',
    'hint_master': 'Najbliżej referencji: mastering „{name}”',
    'project_open': 'Otwórz projekt…',
    'project_save': 'Zapisz projekt',
    'project_default': 'Projekt',
    'project_saved': 'Zapisano projekt {name}',
    'project_opened': 'Otwarto projekt {name}',
    'project_busy': 'Trwa praca – poczekaj, aż się skończy',
    'project_bad': 'to nie jest projekt Linux Project Mastering Audio',
    'project_missing_title': 'Brakuje niektórych plików',
    'project_missing_body': 'Tych plików nie ma już w zapisanym miejscu – pominięto je:',
    'project_filter': 'Projekty Mastering Audio',
})
S["en"].update({
    'bk_title': 'Backing track (instrumental)',
    'bk_sub': 'Hear the vocals against the music – the backing track plays unprocessed; listening only by default',
    'bk_none': 'No backing track',
    'bk_choose': 'Choose…',
    'bk_change': 'Change…',
    'bk_meta': '{dur} · level matched to the vocals (about 2 dB louder)',
    'bk_in_mix': 'Include the backing track in the merged file',
    'bk_in_mix_sub': 'Off: the merged file contains the vocals only',
    'merge_with_bk': 'Merge vocals with backing track',
    'offset': 'Offset',
    'offset_tip': 'Shift the track in time: + later, − earlier (milliseconds)',
    'one_file': 'Whole album in one file + CUE',
    'one_file_sub': 'Also a single WAV file with a CUE sheet (e.g. for burning a CD)',
    'one_file_busy': 'Joining the album into one file…',
    'one_file_name': 'album',
    'one_file_report': 'Album in one file: {name} + {cue} ({dur}, true peak {tp:.2f} dBTP)',
    'gap': 'Gap between tracks',
    'gap_sub': 'Seconds of silence in the album file (marked as pregap in the CUE)',
    'xfade': 'Crossfade',
    'xfade_sub': 'Seconds of smooth transition; > 0 replaces the gap',
    'codec_label': 'B as streamed:',
    'codec_tip': 'Hear version B after encoding and decoding, the way streaming services do',
    'codec_off': 'File (no codec)',
    'codec_busy': 'Encoding…',
    'codec_ok': '{name}: peak after decoding {tp:.2f} dBTP – no clipping',
    'codec_over': '{name}: peak after decoding {tp:.2f} dBTP – the codec clips! Choose a target with more headroom',
    'spec_tip': 'Live 1/3-octave spectrum: both versions loudness-matched, the heard one highlighted',
    'spec_diff': 'Tone after mastering (B vs A, average): bass {low:+.1f} dB · mids {mid:+.1f} dB · highs {high:+.1f} dB',
    'ref_title': 'Reference track',
    'ref_sub': 'Compare the album with a track that sounds the way you want – loudness, dynamics and tone',
    'ref_none': 'No reference',
    'ref_col_ref': 'Reference',
    'ref_col_album': 'Album',
    'ref_col_diff': 'Difference',
    'ref_lufs': 'Loudness',
    'ref_lra': 'Dynamics (LRA)',
    'ref_tp': 'Peak',
    'ref_low': 'Bass (< 250 Hz)',
    'ref_mid': 'Mids',
    'ref_high': 'Highs (> 4 kHz)',
    'ref_use_level': 'Use the reference level',
    'ref_use_master': 'Use suggested mastering',
    'ref_use_master_n': 'Mastering: {name}',
    'ref_level_set': 'Target set to {lufs:.1f} LUFS',
    'hint_level': 'Loudness: set the target to about {v:.1f} LUFS, like the reference',
    'hint_darker': 'The album is darker – {v:.1f} dB less top end than the reference',
    'hint_brighter': 'The album is brighter – {v:.1f} dB more top end than the reference',
    'hint_less_bass': 'The album has {v:.1f} dB less bass than the reference',
    'hint_more_bass': 'The album has {v:.1f} dB more bass than the reference',
    'hint_more_dynamic': 'The album is more dynamic (LRA +{v:.1f} LU) – firmer compression brings it closer',
    'hint_less_dynamic': 'The album is less dynamic (LRA −{v:.1f} LU) – lighter mastering or a lower level',
    'hint_master': 'Closest to the reference: “{name}” mastering',
    'project_open': 'Open project…',
    'project_save': 'Save project',
    'project_default': 'Project',
    'project_saved': 'Project {name} saved',
    'project_opened': 'Project {name} opened',
    'project_busy': 'Work in progress – wait until it finishes',
    'project_bad': 'this is not a Linux Project Mastering Audio project',
    'project_missing_title': 'Some files are missing',
    'project_missing_body': 'These files are no longer where they were saved – they were skipped:',
    'project_filter': 'Mastering Audio projects',
})


S["pl"].update({
    'tl_title': 'Oś czasu',
    'tl_sub': 'Złap klip łapką i przesuń w lewo / prawo · kliknięcie w linijkę przewija · Ctrl + kółko: zoom · Shift + kółko: przesuwanie widoku · ← →: ±1 ms (Shift ±10 ms) · zaznaczenie: Shift + ← → koniec, Ctrl + Shift + ← → początek (Alt: 1 ms) · podwójne kliknięcie: zero · głośność: pokrętło przy nazwie, środkowy przycisk w górę / w dół albo kółko nad nazwą',
    'tl_snap': 'Przyciągaj do 10 ms',
    'bk_short': 'Podkład',
})
S["en"].update({
    'tl_title': 'Timeline',
    'tl_sub': 'Grab a clip and drag it left / right · click the ruler to seek · Ctrl + wheel: zoom · Shift + wheel: pan · ← →: ±1 ms (Shift ±10 ms) · selection: Shift + ← → end, Ctrl + Shift + ← → start (Alt: 1 ms) · double-click: zero · volume: the knob next to the name, middle button up / down or the wheel over the name',
    'tl_snap': 'Snap to 10 ms',
    'bk_short': 'Backing track',
})


S["pl"].update({
    'level_all': 'Wyrównaj głośność',
    'level_all_tip': 'Każdy wokal jest już po masteringu na tym samym poziomie (−20 LUFS = suwak 0 dB). Ten przycisk ustawia wszystkie suwaki głośności z powrotem na 0 dB.',
    'level_all_done': 'Wszystkie wokale na wspólnym poziomie (0 dB = −20 LUFS)',
})
S["en"].update({
    'level_all': 'Level all',
    'level_all_tip': 'After mastering every vocal is already at the same level (−20 LUFS = slider at 0 dB). This button sets all volume sliders back to 0 dB.',
    'level_all_done': 'All vocals at a common level (0 dB = −20 LUFS)',
})


S["pl"].update({
    'project_clear': 'Wyczyść projekt',
    'project_clear_title': 'Wyczyścić projekt?',
    'project_clear_body': 'Obie zakładki zostaną opróżnione. Niezapisane zmiany przepadną – możesz najpierw zapisać projekt.',
    'tl_move': 'Przesuń',
    'tl_move_tip': 'Łapka: przeciąganie klipów w czasie',
    'tl_select': 'Zaznacz',
    'tl_select_tip': 'Zaznaczanie fragmentu ścieżki (albo przeciąganie z Shiftem)',
    'tl_cut': 'Wytnij',
    'tl_cut_tip': 'Kopiuje zaznaczenie i wycisza je na ścieżce (Ctrl+X)',
    'tl_copy': 'Kopiuj',
    'tl_copy_tip': 'Kopiuje zaznaczony fragment (Ctrl+C)',
    'tl_paste': 'Wklej',
    'tl_paste_tip': 'Wkleja w miejscu kursora (czerwona linia) na zaznaczonej ścieżce – zastępuje to, co tam było (Ctrl+V)',
    'tl_silence': 'Wycisz',
    'tl_silence_tip': 'Całkowita cisza na zaznaczeniu (Delete albo M)',
    'tl_undo': 'Cofnij',
    'tl_undo_tip': 'Cofa ostatnią edycję (Ctrl+Z)',
    'tl_zoom_in': 'Przybliż (Ctrl + kółko)',
    'tl_zoom_out': 'Oddal',
    'tl_zoom_fit': 'Cała ścieżka',
    'tl_need_sel': 'Najpierw zaznacz fragment: narzędzie „Zaznacz” albo przeciąganie z Shiftem',
    'tl_empty_clip': 'Schowek jest pusty – najpierw skopiuj fragment',
    'tl_src_missing': 'Ścieżka źródłowa jeszcze się przetwarza albo została usunięta',
    'tl_copy_done': 'Skopiowano {d:.2f} s',
    'tl_cut_done': 'Wycięto {d:.2f} s (zostaje cisza)',
    'tl_silence_done': 'Wyciszono {d:.2f} s',
    'tl_paste_done': 'Wklejono {d:.2f} s w {at}',
    'tl_undone': 'Cofnięto ostatnią edycję',
    'tl_nothing_undo': 'Nie ma czego cofać',
    'merge_dlg_title': 'Scal ścieżki',
    'merge_dlg_body': 'Wybierz, co ma się znaleźć w pliku i w jakim formacie.',
    'merge_what': 'Zawartość',
    'merge_vocals': 'Tylko wokale',
    'merge_with_bk': 'Wokale z podkładem (bitem)',
    'merge_no_bk': 'Dodaj podkład, żeby zmiksować z bitem',
    'merge_fmt': 'Format',
    'merge_choose_file': 'Wybierz plik…',
    'mf_wav24': 'WAV 24 bit (studyjny)',
    'mf_wav16': 'WAV 16 bit / 44,1 kHz (CD)',
    'mf_mp3_320': 'MP3 320 kbps',
    'mf_mp3_256': 'MP3 256 kbps',
    'mf_mp3_192': 'MP3 192 kbps',
})
S["en"].update({
    'project_clear': 'Clear project',
    'project_clear_title': 'Clear the project?',
    'project_clear_body': 'Both tabs will be emptied. Unsaved changes will be lost – you can save the project first.',
    'tl_move': 'Move',
    'tl_move_tip': 'Hand: drag clips in time',
    'tl_select': 'Select',
    'tl_select_tip': 'Select part of a track (or drag with Shift)',
    'tl_cut': 'Cut',
    'tl_cut_tip': 'Copies the selection and silences it on the track (Ctrl+X)',
    'tl_copy': 'Copy',
    'tl_copy_tip': 'Copies the selected part (Ctrl+C)',
    'tl_paste': 'Paste',
    'tl_paste_tip': 'Pastes at the cursor (red line) on the selected track – replaces what was there (Ctrl+V)',
    'tl_silence': 'Silence',
    'tl_silence_tip': 'Complete silence on the selection (Delete or M)',
    'tl_undo': 'Undo',
    'tl_undo_tip': 'Undoes the last edit (Ctrl+Z)',
    'tl_zoom_in': 'Zoom in (Ctrl + wheel)',
    'tl_zoom_out': 'Zoom out',
    'tl_zoom_fit': 'Whole track',
    'tl_need_sel': 'Select a part first: the Select tool or drag with Shift',
    'tl_empty_clip': 'The clipboard is empty – copy a part first',
    'tl_src_missing': 'The source track is still processing or was removed',
    'tl_copy_done': 'Copied {d:.2f} s',
    'tl_cut_done': 'Cut {d:.2f} s (silence remains)',
    'tl_silence_done': 'Silenced {d:.2f} s',
    'tl_paste_done': 'Pasted {d:.2f} s at {at}',
    'tl_undone': 'Last edit undone',
    'tl_nothing_undo': 'Nothing to undo',
    'merge_dlg_title': 'Merge tracks',
    'merge_dlg_body': 'Choose what goes into the file and in which format.',
    'merge_what': 'Content',
    'merge_vocals': 'Vocals only',
    'merge_with_bk': 'Vocals with backing track (beat)',
    'merge_no_bk': 'Add a backing track to mix with the beat',
    'merge_fmt': 'Format',
    'merge_choose_file': 'Choose file…',
    'mf_wav24': 'WAV 24 bit (studio)',
    'mf_wav16': 'WAV 16 bit / 44.1 kHz (CD)',
    'mf_mp3_320': 'MP3 320 kbps',
    'mf_mp3_256': 'MP3 256 kbps',
    'mf_mp3_192': 'MP3 192 kbps',
})


S["pl"].update({
    'merge_vocals_btn': 'Scal wokale',
    'merge_bk_btn': 'Scal z bitem',
})
S["en"].update({
    'merge_vocals_btn': 'Merge vocals',
    'merge_bk_btn': 'Merge with beat',
})


S["pl"].update({
    'tl_undone_ops': 'Cofnięto ostatnią edycję',
    'tl_undone_offset': 'Cofnięto przesunięcie ścieżki',
    'tl_undone_volume': 'Cofnięto zmianę głośności',
    'tl_undone_mute': 'Cofnięto wyciszenie',
})
S["en"].update({
    'tl_undone_ops': 'Last edit undone',
    'tl_undone_offset': 'Track move undone',
    'tl_undone_volume': 'Volume change undone',
    'tl_undone_mute': 'Mute undone',
})


S["pl"].update({
    'tl_undone_fx': 'Cofnięto zmianę pogłosu / echa',
})
S["en"].update({
    'tl_undone_fx': 'Reverb / echo change undone',
})


S["pl"].update({
    'sc_btn': 'Skrecz',
    'sc_tip': 'Skrecze DJ z początku zaznaczenia, w tempie bitu',
    'sc_need_sel': 'Najpierw zaznacz fragment wokalu (narzędzie „Zaznacz”) – skrecz powstanie z jego początku',
    'sc_title': 'Skrecze',
    'sc_body': 'Skrecz powstaje z początku zaznaczenia (ok. jedno uderzenie) i zastępuje fragment ścieżki od tego miejsca. Zacznij zaznaczenie na uderzeniu bitu.',
    'sc_bpm': 'Tempo (BPM)',
    'sc_style': 'Styl',
    'sc_beats': 'Długość (uderzenia)',
    'sc_apply': 'Zrób skrecz',
    'sc_detecting': 'Wykrywanie tempa z podkładu…',
    'sc_detected': 'Wykryte z podkładu – możesz poprawić',
    'sc_manual': 'Nie udało się wykryć – wpisz tempo',
    'sc_no_bk': 'Brak podkładu – wpisz tempo bitu',
    'sc_done': 'Skrecz: {n} uderzeń · {bpm:.1f} BPM · {style}',
    'sc_s_baby': 'Baby – tam i z powrotem',
    'sc_s_chirp': 'Chirp – szybko, z crossfaderem',
    'sc_s_transformer': 'Transformer – cięcia crossfaderem',
    'sc_s_mix': 'Mix – wszystkie po kolei',
})
S["en"].update({
    'sc_btn': 'Scratch',
    'sc_tip': 'DJ scratches from the start of the selection, in time with the beat',
    'sc_need_sel': 'Select part of a vocal first (Select tool) – the scratch is made from its start',
    'sc_title': 'Scratches',
    'sc_body': 'The scratch is made from the start of the selection (about one beat) and replaces the track from there. Start the selection on a beat.',
    'sc_bpm': 'Tempo (BPM)',
    'sc_style': 'Style',
    'sc_beats': 'Length (beats)',
    'sc_apply': 'Scratch it',
    'sc_detecting': 'Detecting the tempo of the backing track…',
    'sc_detected': 'Detected from the backing track – you can adjust it',
    'sc_manual': 'Could not detect – enter the tempo',
    'sc_no_bk': 'No backing track – enter the beat tempo',
    'sc_done': 'Scratch: {n} beats · {bpm:.1f} BPM · {style}',
    'sc_s_baby': 'Baby – back and forth',
    'sc_s_chirp': 'Chirp – fast, with the crossfader',
    'sc_s_transformer': 'Transformer – crossfader cuts',
    'sc_s_mix': 'Mix – all in turn',
})


S["pl"].update({
    'to_start': 'Na początek',
})
S["en"].update({
    'to_start': 'Back to start',
})


S["pl"].update({
    'vp_sample': 'Sample',
    'vp_sample_d': 'Bez obróbki – np. fragment innej piosenki do skreczu',
})
S["en"].update({
    'vp_sample': 'Sample',
    'vp_sample_d': 'Unprocessed – e.g. a piece of another song to scratch',
})


S["pl"].update({
    'sc_body': 'Skrecz powstaje w zaznaczeniu i kończy się płynnym przejściem w dalszy wokal – reszta ścieżki zostaje. Zaznacz początek frazy (1–2 uderzenia), zaczynając na uderzeniu bitu.',
    'sc_beats_sub': 'Najwyżej długość zaznaczenia ({s:.2f} s)',
    'sc_range': 'Próbka',
    'sc_range_start': 'Początek zaznaczenia (1 uderzenie)',
    'sc_range_all': 'Całe zaznaczenie',
})
S["en"].update({
    'sc_body': 'The scratch is made inside the selection and blends smoothly into the rest of the vocal – the rest of the track stays. Select the start of a phrase (1–2 beats), starting on a beat.',
    'sc_beats_sub': 'At most the selection length ({s:.2f} s)',
    'sc_range': 'Sample',
    'sc_range_start': 'Start of the selection (1 beat)',
    'sc_range_all': 'Whole selection',
})


S["pl"].update({
    'tl_clip_deleted': 'Usunięto klip (Ctrl+Z przywraca)',
    'unsaved_title': 'Zapisać zmiany w projekcie?',
    'unsaved_body': 'Projekt ma niezapisane zmiany. Jeśli nie zapiszesz, przepadną.',
    'unsaved_discard': 'Nie zapisuj',
})
S["en"].update({
    'tl_clip_deleted': 'Clip deleted (Ctrl+Z brings it back)',
    'unsaved_title': 'Save changes to the project?',
    'unsaved_body': "The project has unsaved changes. They will be lost if you don't save.",
    'unsaved_discard': "Don't save",
})


S["pl"].update({
    'sc_source': 'Źródło',
    'sc_src_sub': 'Zaznaczenie – skrecz z wokalu; preset – gotowy dźwięk na nowej ścieżce w miejscu kursora',
    'sc_src_sel': 'Zaznaczenie (wokal)',
    'sc_src_ahh': 'Preset: „Aaah” (wokalny okrzyk)',
    'sc_src_stab': 'Preset: Stab (akord)',
    'sc_src_fresh': 'Preset: „Fresh” (szum + głoska)',
    'sc_src_tone': 'Preset: Ton (miękki)',
    'sc_src_kick': 'Preset: Kick (stopa)',
    'sc_preset_added': 'Dodano skrecz {name} w {at} jako nową ścieżkę Sample',
})
S["en"].update({
    'sc_source': 'Source',
    'sc_src_sub': 'Selection – scratch the vocal; preset – a ready sound on a new track at the cursor',
    'sc_src_sel': 'Selection (vocal)',
    'sc_src_ahh': 'Preset: “Aaah” (vocal shout)',
    'sc_src_stab': 'Preset: Stab (chord)',
    'sc_src_fresh': 'Preset: “Fresh” (noise + vowel)',
    'sc_src_tone': 'Preset: Tone (soft)',
    'sc_src_kick': 'Preset: Kick',
    'sc_preset_added': 'Added {name} scratch at {at} as a new Sample track',
})


S["pl"].update({
    'tl_undone_track_add': 'Cofnięto dodanie ścieżki',
    'tl_undone_track_del': 'Przywrócono usuniętą ścieżkę',
    'ctx_delete_clip': 'Usuń klip',
    'ctx_delete_track': 'Usuń ścieżkę',
    'ctx_delete_bk': 'Usuń podkład',
    'ctx_track_deleted': 'Usunięto ścieżkę {name} (Ctrl+Z przywraca)',
})
S["en"].update({
    'tl_undone_track_add': 'Track addition undone',
    'tl_undone_track_del': 'Deleted track restored',
    'ctx_delete_clip': 'Delete clip',
    'ctx_delete_track': 'Delete track',
    'ctx_delete_bk': 'Remove backing track',
    'ctx_track_deleted': 'Deleted track {name} (Ctrl+Z brings it back)',
})


S["pl"].update({
    'sc_genre': 'Gatunek',
    'sc_g_basic': 'Podstawowe',
    'sc_g_rap': 'RAP / HIP-HOP',
    'sc_pattern': 'Wzorzec',
    'sc_len': 'Długość',
    'sc_len_2': '½ taktu (2 uderzenia)',
    'sc_len_4': '1 takt',
    'sc_len_8': '2 takty',
    'sc_len_16': '4 takty',
    'sc_len_32': '8 taktów',
    'sc_detected_grid': 'Wykryte z podkładu („raz” w {bar:.2f} s) – preset trafi na najbliższy takt',
    'sc_p_baby': 'Baby – tam i z powrotem',
    'sc_p_chirp': 'Chirp – z crossfaderem',
    'sc_p_transformer': 'Transformer – cięcia',
    'sc_p_mix': 'Mix – wszystkie po kolei',
    'sc_p_rap_boombap': 'Boom bap – baby w ósemkach',
    'sc_p_rap_chirps': 'Chirpy w szesnastkach',
    'sc_p_rap_transformer': 'Transformer (pół taktu tam, pół z powrotem)',
    'sc_p_rap_tear': 'Tear – powrót w dwóch szarpnięciach',
    'sc_p_rap_flare': 'Flare – klik crossfadera w każdą stronę',
    'sc_p_rap_scribble': 'Scribble – drgania na końcu taktu',
    'sc_p_rap_drop': 'Drop na „raz” + przewinięcie na końcu taktu',
    'sc_body': 'Wybierz źródło: zaznaczony wokal albo gotowy dźwięk. Wzorce RAP / HIP-HOP są ułożone na siatce szesnastek, a gotowy dźwięk trafia na najbliższy „raz” taktu podkładu.',
})
S["en"].update({
    'sc_genre': 'Genre',
    'sc_g_basic': 'Basic',
    'sc_g_rap': 'RAP / HIP-HOP',
    'sc_pattern': 'Pattern',
    'sc_len': 'Length',
    'sc_len_2': '½ bar (2 beats)',
    'sc_len_4': '1 bar',
    'sc_len_8': '2 bars',
    'sc_len_16': '4 bars',
    'sc_len_32': '8 bars',
    'sc_detected_grid': 'Detected from the backing track (“one” at {bar:.2f} s) – the preset lands on the nearest bar',
    'sc_p_baby': 'Baby – back and forth',
    'sc_p_chirp': 'Chirp – with the crossfader',
    'sc_p_transformer': 'Transformer – cuts',
    'sc_p_mix': 'Mix – all in turn',
    'sc_p_rap_boombap': 'Boom bap – baby in 8ths',
    'sc_p_rap_chirps': 'Chirps in 16ths',
    'sc_p_rap_transformer': 'Transformer (half a bar forward, half back)',
    'sc_p_rap_tear': 'Tear – return in two jerks',
    'sc_p_rap_flare': 'Flare – one crossfader click each way',
    'sc_p_rap_scribble': 'Scribble – shake at the end of the bar',
    'sc_p_rap_drop': 'Drop on the “one” + rewind at the end of the bar',
    'sc_body': "Choose the source: the selected vocal or a ready sound. RAP / HIP-HOP patterns sit on a 16th-note grid, and a ready sound lands on the nearest “one” of the backing track's bar.",
})


S["pl"].update({
    'tl_delete_done': 'Usunięto {d:.2f} s',
    'tl_silence_tip': 'Cisza na zaznaczeniu (M). Delete – usuń zaznaczenie',
})
S["en"].update({
    'tl_delete_done': 'Deleted {d:.2f} s',
    'tl_silence_tip': 'Silence on the selection (M). Delete – delete the selection',
})


S["pl"].update({
    'tl_h_s': 'Mała',
    'tl_h_m': 'Średnia',
    'tl_h_l': 'Duża',
    'tl_h_tip': 'Wysokość wszystkich torów (Ctrl+Shift+kółko). Jeden tor: przeciągnij jego dolną krawędź, podwójny klik = domyślna',
    'tl_focus': 'Zaznaczony większy',
    'tl_focus_tip': 'Tor, nad którym pracujesz, jest duży, pozostałe wąskie – jak w Audacity',
})
S["en"].update({
    'tl_h_s': 'Small',
    'tl_h_m': 'Medium',
    'tl_h_l': 'Large',
    'tl_h_tip': 'Height of all lanes (Ctrl+Shift+wheel). One lane: drag its bottom edge, double-click = default',
    'tl_focus': 'Selected larger',
    'tl_focus_tip': 'The lane you work on is large, the others narrow – like in Audacity',
})


S["pl"].update({
    'project_new': 'Nowy projekt',
    'project_new_done': 'Nowy, pusty projekt',
    'stop_tip': 'Stop – wraca do miejsca, z którego zacząłeś odtwarzać',
    'to_end': 'Na koniec',
    'loop_tip': 'Pętla: powtarza zaznaczenie (bez zaznaczenia – cały utwór)',
})
S["en"].update({
    'project_new': 'New project',
    'project_new_done': 'New, empty project',
    'stop_tip': 'Stop – back to where playback started',
    'to_end': 'To the end',
    'loop_tip': 'Loop: repeats the selection (without a selection – the whole song)',
})


def load_settings():
    try:
        with open(CONFIG) as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return {}


def save_settings(d):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    with open(CONFIG, "w") as f:
        json.dump(d, f, indent=2)


def system_lang():
    for var in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        v = os.environ.get(var, "")
        if v:
            return "pl" if v.lower().startswith("pl") else "en"
    try:
        return "pl" if (locale.getlocale()[0] or "").lower().startswith("pl") else "en"
    except Exception:  # noqa: BLE001
        return "en"


LANG = load_settings().get("language") or system_lang()
if LANG not in S:
    LANG = "en"


# ------------------------------------------------------------------ odmiana i liczby
WORDS = {
    "pl": {"song": ("utwór", "utwory", "utworów"), "stem": ("ścieżka", "ścieżki", "ścieżek")},
    "en": {"song": ("track", "tracks"), "stem": ("track", "tracks")},
}


def plural(n, kind, lang=None):
    """Poprawna forma: 1 utwór, 2–4 utwory, 5+ utworów (22 utwory, 12 utworów…); 1 track / 2 tracks."""
    lang = lang or LANG
    forms = WORDS.get(lang, WORDS["en"])[kind]
    n = abs(int(n))
    if lang == "pl":
        if n == 1:
            return forms[0]
        if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
            return forms[1]
        return forms[2]
    return forms[0] if n == 1 else forms[1]


def count(n, kind, lang=None):
    return f"{n} {plural(n, kind, lang)}"


class _Fmt(string.Formatter):
    """W polskiej wersji liczby dziesiętne z przecinkiem (−9,6 LUFS)."""

    def format_field(self, value, spec):
        out = super().format_field(value, spec)
        if isinstance(value, float):
            out = out.replace("-", "−")          # typograficzny minus (−2,0 dBTP)
            if LANG == "pl":
                out = out.replace(".", ",")
        return out


_FMT = _Fmt()


def num(value, spec=".1f"):
    return _FMT.format_field(float(value), spec)


def tr(key, **kw):
    s = S[LANG].get(key) or S["en"].get(key) or key
    return _FMT.format(s, **kw) if kw else s


S["pl"].update({
    'dj_title': 'Pulpit DJ',
    'dj_tip': 'Pulpit DJ: dwa decki, crossfader, skreczujesz myszką na żywo',
    'dj_presets': 'Gotowe wzorce skreczy',
    'dj_deck_a': 'Deck A – bit',
    'dj_deck_b': 'Deck B – skrecz',
    'dj_src_beat': 'Podkład (bez acapelli)',
    'dj_src_beat_aca': 'Podkład z acapellą',
    'dj_src_aca': 'Acapella (ścieżka wokalu)',
    'dj_src_file': 'Plik z dysku…',
    'dj_no_beat': 'Brak podkładu w projekcie – wybierz plik',
    'dj_no_aca': 'Brak ścieżki wokalu – wybierz plik albo dźwięk',
    'dj_loading': 'Wczytywanie…',
    'dj_play': 'Odtwórz / pauza',
    'dj_cue': 'Cue',
    'dj_cue_tip': 'Skocz do punktu cue',
    'dj_set_cue': 'Ustaw cue',
    'dj_set_cue_tip': 'Zapamiętaj obecne miejsce na płycie jako cue',
    'dj_loop': 'Pętla',
    'dj_pitch': 'Tempo %',
    'dj_gain': 'Głośność',
    'dj_mixer': 'Mikser',
    'dj_curve': 'Krzywa',
    'dj_curve_scratch': 'Skrecz (ostra)',
    'dj_curve_mix': 'Miks (łagodna)',
    'dj_xfader': 'Crossfader',
    'dj_cut': 'CUT B',
    'dj_cut_tip': 'Trzymaj = wycisz deck B (klik crossfadera)',
    'dj_master': 'Master',
    'dj_rec': 'Nagrywaj',
    'dj_rec_tip': 'Nagraj występ i dodaj jako nową ścieżkę',
    'dj_rec_added': 'Nagranie {s} s dodane jako nowa ścieżka',
    'dj_keys': 'Chwyć płytę myszką i kręć: w prawo = do przodu, w lewo = do tyłu.  Spacja – bit, B/Enter – deck B, '
               'C – cue B, A – automat, X (trzymaj) – cięcie crossfaderem, Z – crossfader A↔B',
})
S["en"].update({
    'dj_title': 'DJ booth',
    'dj_tip': 'DJ booth: two decks, crossfader, scratch live with the mouse',
    'dj_presets': 'Scratch pattern presets',
    'dj_deck_a': 'Deck A – beat',
    'dj_deck_b': 'Deck B – scratch',
    'dj_src_beat': 'Instrumental (no acapella)',
    'dj_src_beat_aca': 'Instrumental with acapella',
    'dj_src_aca': 'Acapella (vocal track)',
    'dj_src_file': 'File from disk…',
    'dj_no_beat': 'No backing track in the project – pick a file',
    'dj_no_aca': 'No vocal track – pick a file or a sound',
    'dj_loading': 'Loading…',
    'dj_play': 'Play / pause',
    'dj_cue': 'Cue',
    'dj_cue_tip': 'Jump to the cue point',
    'dj_set_cue': 'Set cue',
    'dj_set_cue_tip': 'Remember the current record position as cue',
    'dj_loop': 'Loop',
    'dj_pitch': 'Pitch %',
    'dj_gain': 'Volume',
    'dj_mixer': 'Mixer',
    'dj_curve': 'Curve',
    'dj_curve_scratch': 'Scratch (sharp)',
    'dj_curve_mix': 'Mix (smooth)',
    'dj_xfader': 'Crossfader',
    'dj_cut': 'CUT B',
    'dj_cut_tip': 'Hold = mute deck B (crossfader click)',
    'dj_master': 'Master',
    'dj_rec': 'Record',
    'dj_rec_tip': 'Record the performance and add it as a new track',
    'dj_rec_added': '{s} s take added as a new track',
    'dj_keys': 'Grab the record with the mouse and turn it: clockwise = forward, counter-clockwise = back.  '
               'Space – beat, B/Enter – deck B, C – cue B, A – auto, X (hold) – crossfader cut, Z – crossfader A↔B',
})

S["pl"].update({
    'dj_auto': 'Automat skreczu',
    'dj_auto_btn': 'AUTO',
    'dj_auto_tip': 'Wirtualna ręka DJ-a skreczuje deck B w rytm bitu z decku A (klawisz A)',
    'dj_reach': 'Zasięg ręki',
    'dj_bpm': 'Bit: {bpm} BPM',
    'dj_rest': 'przerwa – ręka cofa płytę po cichu',
    'dj_t_routine': 'Występ DJ-a – mieszanka technik z przerwami, jak na żywo',
    'dj_t_baby': 'Baby – płyta tam i z powrotem, crossfader otwarty',
    'dj_t_chirp': 'Chirp – krótkie „ćwierknięcia”, crossfader zamyka powrót',
    'dj_t_transformer': 'Transformer – wolny ruch, crossfader szybko tnie',
    'dj_t_tear': 'Tear – do przodu, powrót w dwóch szarpnięciach',
    'dj_t_flare': 'Flare – kliknięcie crossfadera w środku każdego ruchu',
    'dj_t_scribble': 'Scribble – drobne, szybkie drgania płyty',
    'dj_t_drop': 'Drop – sample wrzucony na „raz” taktu',
})

S["en"].update({
    'dj_auto': 'Auto scratch',
    'dj_auto_btn': 'AUTO',
    'dj_auto_tip': 'A virtual DJ hand scratches deck B in time with deck A (key A)',
    'dj_reach': 'Hand reach',
    'dj_bpm': 'Beat: {bpm} BPM',
    'dj_rest': 'rest – hand silently rewinds the record',
    'dj_t_routine': 'DJ routine – mix of techniques with rests, like live',
    'dj_t_baby': 'Baby – record back and forth, fader open',
    'dj_t_chirp': 'Chirp – short chirps, fader closes the return',
    'dj_t_transformer': 'Transformer – slow move, fader cuts fast',
    'dj_t_tear': 'Tear – forward, back in two jerks',
    'dj_t_flare': 'Flare – one fader click inside every move',
    'dj_t_scribble': 'Scribble – tiny fast record vibrations',
    'dj_t_drop': 'Drop – sample dropped on the one',
})

S["pl"].update({
    'dj_src_beat': 'Podkład z projektu',
    'dj_src_nobeat': 'Bez bitu',
    'dj_no_beat': 'Brak podkładu w projekcie – gra „Bez bitu”',
    'dj_no_aca': 'Brak ścieżek w projekcie – dodaj wokal (acapellę)',
})
S["en"].update({
    'dj_src_beat': 'Project backing track',
    'dj_src_nobeat': 'No beat',
    'dj_no_beat': 'No backing track in the project – playing “No beat”',
    'dj_no_aca': 'No tracks in the project – add a vocal (acapella)',
})

S["pl"].update({'dj_sync': 'Razem z bitem', 'dj_sync_tip': 'Acapella gra razem z bitem, w tym samym miejscu co w projekcie'})
S["en"].update({'dj_sync': 'With beat', 'dj_sync_tip': 'Acapella plays with the beat, aligned as in the project'})

S["pl"].update({'dj_auto_on': '● AUTO WŁĄCZONE', 'dj_seek_tip': 'Przeciągnij, aby przewinąć utwór'})
S["en"].update({'dj_auto_on': '● AUTO ON', 'dj_seek_tip': 'Drag to seek'})

S["pl"].update({
    'si_btn': 'Intro skrecz',
    'si_tip': 'Skrecz z pierwszego słowa zaznaczonej ścieżki wokalu, potem wokal leci dalej',
    'si_title': 'Skrecz na początku wokalu',
    'si_body': 'Automat DJ-a skreczuje pierwsze słowo ścieżki „{name}” w rytm podkładu, a reszta wokalu zostaje bez zmian.',
    'si_need_track': 'Najpierw kliknij ścieżkę wokalu (albo zaznacz jej fragment)',
    'si_place': 'Gdzie',
    'si_place_before': 'Przed wokalem – skrecz w taktach tuż przed wejściem, wokal nietknięty',
    'si_place_replace': 'Zamiast początku wokalu – pierwsze takty to skrecz, potem wokal',
    'si_bars': 'Długość skreczu',
    'si_bars_1': '1 takt', 'si_bars_2': '2 takty', 'si_bars_4': '4 takty', 'si_bars_8': '8 taktów',
    'si_tech': 'Technika',
    'si_reach_sub': 'Jak daleko ręka pcha płytę (sekundy wokalu)',
    'si_apply': 'Skreczuj',
    'si_working': 'Skreczowanie… (wykrywanie bitu i pierwszego słowa)',
    'si_done': 'Skrecz dodany jako nowa ścieżka od {at} ({bpm} BPM) – Ctrl+Z cofa',
})
S["en"].update({
    'si_btn': 'Intro scratch',
    'si_tip': 'Scratch the first word of the selected vocal track, then the vocal carries on',
    'si_title': 'Scratch at the start of the vocal',
    'si_body': 'The DJ hand scratches the first word of “{name}” in time with the beat; the rest of the vocal stays as is.',
    'si_need_track': 'Click a vocal track first (or select part of it)',
    'si_place': 'Where',
    'si_place_before': 'Before the vocal – scratch in the bars right before it comes in, vocal untouched',
    'si_place_replace': 'Instead of the vocal start – first bars are scratch, then the vocal',
    'si_bars': 'Scratch length',
    'si_bars_1': '1 bar', 'si_bars_2': '2 bars', 'si_bars_4': '4 bars', 'si_bars_8': '8 bars',
    'si_tech': 'Technique',
    'si_reach_sub': 'How far the hand pushes the record (seconds of vocal)',
    'si_apply': 'Scratch',
    'si_working': 'Scratching… (detecting the beat and the first word)',
    'si_done': 'Scratch added as a new track from {at} ({bpm} BPM) – Ctrl+Z undoes',
})
S["pl"]['si_fallback'] = 'Za mało miejsca przed wokalem – skrecz zastąpił jego początek.'
S["en"]['si_fallback'] = 'Not enough room before the vocal – the scratch replaced its start.'
S["pl"].update({'fx_menu': 'Efekty', 'fx_menu_tip': 'Efekty: skrecze DJ (intro skrecz, pulpit DJ, wzorce)'})
S["en"].update({'fx_menu': 'Effects', 'fx_menu_tip': 'Effects: DJ scratches (intro scratch, DJ booth, patterns)'})
S["pl"].update({'si_preview': 'Podgląd', 'si_preview_sub': 'Posłuchaj skreczu z bitem i wejściem wokalu przed dodaniem',
    'si_silent': 'W tym miejscu wokal jest cichy – zaznacz fragment, w którym słychać słowa'})
S["en"].update({'si_preview': 'Preview', 'si_preview_sub': 'Hear the scratch with the beat and the vocal coming in before adding',
    'si_silent': 'The vocal is silent here – select a part where words are audible'})
S["pl"].update({'fx_scratches': 'Skrecze', 'si_place_drop': 'Skrecz → potem wokal (jak DJ) – skrecz słowa, przejście w całą frazę',
    'si_place_replace': 'Zamiast początku wokalu – pierwsze takty to skrecz, dalej oryginał'})
S["en"].update({'fx_scratches': 'Scratches', 'si_place_drop': 'Scratch → then vocal (DJ drop) – scratch the word, hand off into the phrase',
    'si_place_replace': 'Instead of the vocal start – first bars are scratch, then the original'})
S["pl"]['si_bars_drop'] = 'Dopasowana do zaznaczenia: ok. połowa to skrecz, przejście „tyky tyky”, końcówka wokalu'
S["en"]['si_bars_drop'] = 'Fitted to the selection: about half is scratch, a “tyky tyky” hand-off, then the vocal ending'
S["pl"].update({'menu_file': 'Plik', 'menu_edit': 'Edycja', 'menu_recent': 'Ostatnio otwarte',
    'menu_recent_empty': '(brak)', 'menu_recent_clear': 'Wyczyść listę', 'project_save_as': 'Zapisz jako',
    'tl_h_xl': 'Wielka'})
S["en"].update({'menu_file': 'File', 'menu_edit': 'Edit', 'menu_recent': 'Open recent',
    'menu_recent_empty': '(none)', 'menu_recent_clear': 'Clear list', 'project_save_as': 'Save as',
    'tl_h_xl': 'Huge'})
S["pl"]['bk_no_copy'] = 'Podkładu nie da się skopiować na tor wokalu – zaznacz też wokal albo użyj Wycisz / Wytnij'
S["en"]['bk_no_copy'] = 'The backing cannot be copied onto a vocal lane – select a vocal too, or use Silence / Cut'
S["pl"].update({'fxm_quick': 'Szybki skrecz', 'fxm_quick_d': 'gotowy wzorzec na bicie → nowa ścieżka',
    'fxm_intro': 'Skrecz na wejściu wokalu', 'fxm_intro_d': 'zaznacz fragment wokalu → skrecz, potem wokal',
    'fxm_dj': 'Pulpit DJ', 'fxm_dj_d': 'skreczuj ręcznie lub auto, nagraj jako ścieżkę'})
S["en"].update({'fxm_quick': 'Quick scratch', 'fxm_quick_d': 'ready pattern on the beat → new track',
    'fxm_intro': 'Scratch into the vocal', 'fxm_intro_d': 'select part of a vocal → scratch, then the vocal',
    'fxm_dj': 'DJ booth', 'fxm_dj_d': 'scratch by hand or auto, record as a track'})
S["pl"]['fx_mastering'] = 'Mastering'
S["en"]['fx_mastering'] = 'Mastering'
S["pl"].update({'mdl_title': 'Ręczny – zaznaczony wokal', 'mdl_body': 'Ustawienia tylko dla „{name}”. Podgląd: {d} s od zaznaczenia (albo od kursora).',
    'mdl_preview_sub': 'Posłuchaj fragmentu z tymi ustawieniami przed zastosowaniem', 'mdl_apply': 'Zastosuj',
    'mdl_need_track': 'Najpierw kliknij albo zaznacz ścieżkę wokalu', 'mdl_done': 'Ręczny zastosowany do „{name}”',
    'mdl_menu_d': 'własne suwaki dla zaznaczonego wokalu, z podglądem'})
S["en"].update({'mdl_title': 'Manual – selected vocal', 'mdl_body': 'Settings only for “{name}”. Preview: {d} s from the selection (or the cursor).',
    'mdl_preview_sub': 'Hear the part with these settings before applying', 'mdl_apply': 'Apply',
    'mdl_need_track': 'Click or select a vocal track first', 'mdl_done': 'Manual applied to “{name}”',
    'mdl_menu_d': 'own sliders for the selected vocal, with preview'})
S["pl"]['mdl_sub'] = 'Podgląd ▶: {d} s od zaznaczenia (albo od kursora) · ustawienia tylko dla tej ścieżki'
S["en"]['mdl_sub'] = 'Preview ▶: {d} s from the selection (or the cursor) · settings for this track only'
# --- Mastering Doctor (0.24)
S["pl"].update({
    'dr_title': 'Mastering Doctor', 'dr_analyze': 'Analizuj', 'dr_item': 'Utwór / nagranie', 'dr_play': 'Odtwórz / pauza',
    'dr_before': 'Przed', 'dr_after': 'Po', 'dr_undo': 'Cofnij poprawki', 'dr_apply': 'Zastosuj poprawki',
    'dr_accept': 'Akceptuj', 'dr_busy': 'Analizuję…', 'dr_fixing': 'Stosuję poprawki (kopia – oryginał zostaje)…',
    'dr_accepted': 'Doctor: „{name}” będzie normalizowany z poprawionej kopii',
    'dr_undone': 'Doctor: „{name}” – wrócono do oryginału',
    'dr_press': 'Kliknij „Analizuj”.', 'dr_has_fix': 'Ten utwór ma już zaakceptowane poprawki – możesz je odsłuchać albo cofnąć.',
    'dr_after_verdict': 'Po korekcie – posłuchaj Przed / Po (ta sama głośność) i zaakceptuj albo cofnij.',
    'dr_verdict': 'Zalecane poprawki: {fix} · ostrzeżenia bez bezpiecznej poprawki: {warn}',
    'dr_verdict_ok': 'Nagranie jest poprawne – bez zmian.', 'dr_normal': 'norma',
    'dr_sev_ok': 'OK', 'dr_sev_info': 'informacja', 'dr_sev_fix': 'poprawka', 'dr_sev_warn': 'uwaga',
    'dr_intro_album': 'Analiza gotowego utworu: barwa, bas, dynamika, clipping, true peak, stereo i mono, głośność. '
                      'Poprawiane jest tylko to, co jest wadą i da się bezpiecznie naprawić – w kopii, z odsłuchem i cofnięciem. '
                      'Mocny bas, kompresja czy szerokie stereo to charakter, nie błąd.',
    'dr_intro_vocal': 'Diagnoza nagrania wokalu. Poprawki robi automatycznie Smart Vocal Processing – „Po” to wokal po obróbce.',
    'dr_album_sub': 'Diagnoza i bezpieczne poprawki utworów przed normalizacją',
    'dr_open': 'Sprawdź utwory', 'dr_open_sub': 'raport, poprawki jednym kliknięciem, odsłuch przed / po',
    'dr_no_tracks': 'Najpierw dodaj utwory (i poczekaj na analizę)', 'dr_no_vocals': 'Najpierw dodaj wokal',
    'dr_badge': 'Poprawione przez Mastering Doctor (kopia)', 'dr_menu_d': 'diagnoza jakości, bezpieczne poprawki, przed / po',
    'dr_export_head': 'Mastering Doctor – kontrola przed eksportem:', 'dr_export_ok': 'bez zastrzeżeń',
    'drk_silent': 'Cisza / za krótkie', 'drk_dc': 'Składowa stała (DC)', 'drk_polarity': 'Odwrócona faza kanału',
    'drk_clip': 'Clipping', 'drk_tp': 'True peak', 'drk_bass_phase': 'Bas w przeciwfazie', 'drk_mono': 'Zgodność z mono',
    'drk_wide': 'Szerokie stereo', 'drk_balance': 'Balans L/P', 'drk_sub': 'Dudnienie poniżej 30 Hz',
    'drk_bass': 'Bas', 'drk_thin': 'Mało basu', 'drk_mud': 'Zamulony dół-środek (200–500 Hz)',
    'drk_harsh': 'Ostrość (2,5–5 kHz)', 'drk_bright': 'Dużo góry', 'drk_dull': 'Mało góry',
    'drk_squashed': 'Nadmierna kompresja', 'drk_dense': 'Gęsta dynamika', 'drk_dynamic': 'Duża dynamika',
    'drk_quiet': 'Niska głośność', 'drk_vquiet': 'Bardzo cicho nagrane', 'drk_vhot': 'Nagranie na granicy 0 dBFS',
    'drk_all_ok': 'Brak problemów',
    'dr_silent_why': 'nie ma czego analizować.', 'dr_dc_why': 'przesunięcie zera zabiera zapas i daje trzaski przy cięciach.',
    'dr_polarity_why': 'jeden kanał jest odwrócony – w mono utwór prawie znika.',
    'dr_clip_why': 'płaskie, ścięte szczyty (cyfrowy przester).', 'dr_clip_few_why': 'pojedyncze ścięte szczyty – niesłyszalne.',
    'dr_tp_why': 'szczyty powyżej −1 dBTP mogą przesterować po kodeku.',
    'dr_bass_phase_why': 'bas w kanałach jest w przeciwfazie – w mono (telefon, klub) znika.',
    'dr_mono_why': 'po zsumowaniu do mono traci głośność – poszczególne partie mogą zniknąć. Bezpiecznej automatycznej poprawki nie ma (to decyzja miksu).',
    'dr_wide_why': 'bardzo szerokie stereo – to zwykle zamierzony charakter, mono działa.',
    'dr_balance_why': 'jeden kanał stale głośniejszy.', 'dr_sub_why': 'energia poniżej 30 Hz (dudnienie, wiatr, kroki) – niesłyszalna, a zjada zapas głośności.',
    'dr_vbass_why': 'dużo niskich częstotliwości w nagraniu (efekt zbliżeniowy / dudnienie).',
    'dr_bass_why': 'bas wyraźnie poza szerokim zakresem gotowych miksów, w całym utworze.',
    'dr_bass_char_why': 'mocny bas – mieści się w charakterze gatunku, bez zmian.',
    'dr_thin_why': 'mało basu – może być zamierzone (akustyka, mowa); Doctor nie dodaje basu.',
    'dr_mud_why': 'nadmiar 200–500 Hz w całym utworze – brzmi mętnie.', 'dr_harsh_why': 'nadmiar 2,5–5 kHz w całym utworze – męczy ucho.',
    'dr_vmud_why': 'mętny dół-środek w nagraniu.', 'dr_vharsh_why': 'ostre, nosowe pasmo w nagraniu.',
    'dr_section_why': 'występuje tylko w części utworu – to aranżacja, nie wada; bez zmian.',
    'dr_bright_why': 'nadmiar wysokich w całym utworze – syczy.', 'dr_bright_char_why': 'jasne brzmienie – w granicach charakteru.',
    'dr_dull_why': 'mało wysokich – może być zamierzone (lo-fi, vintage); Doctor nie podbija góry.',
    'dr_squashed_why': 'szczyty prawie na poziomie średniej głośności – kompresji nie da się cofnąć.',
    'dr_dense_why': 'mocno skompresowane – zwykle zamierzone (głośny gatunek).',
    'dr_dynamic_why': 'duże różnice cicho/głośno – naturalne np. w muzyce akustycznej.',
    'dr_quiet_why': 'utwór jest cichy.', 'dr_vquiet_why': 'bardzo słaby sygnał – po wzmocnieniu wyjdzie szum.',
    'dr_vhot_why': 'szczyty dotykają 0 dBFS (bez cyfrowego clippingu).',
    'dr_ok_why': 'nic nie wymaga poprawy – zalecam brak zmian.',
    'dr_limited_why': 'poprawione w bezpiecznym zakresie – resztę zostawiamy, żeby nie przesadzić.',
    'dr_dc_act': 'usunięcie DC', 'dr_polarity_act': 'odwrócenie fazy jednego kanału',
    'dr_clip_act': 'odtworzenie ściętych szczytów (krótkie ścięcia)', 'dr_tp_act': 'zrobi to automatycznie normalizacja (limiter do pułapu)',
    'dr_bass_phase_act': 'bas poniżej 120 Hz w mono (bez zmian fazy)', 'dr_balance_act': 'wyrównanie o połowę różnicy (max 1,5 dB)',
    'dr_sub_act': 'filtr 28 Hz bez przesunięcia fazy', 'dr_smart_act': 'Smart Vocal Processing poprawi to automatycznie',
    'dr_eq_act': 'łagodne obniżenie (max 2 dB), proporcjonalne do nadmiaru', 'dr_squashed_act': 'unikaj celu „Głośno”; najlepiej poprawić w miksie',
    'dr_dynamic_act': 'tryb „głośne fragmenty” albo lekki mastering wyrówna utwór, jeśli chcesz',
    'dr_quiet_act': 'normalizacja ustawi docelową głośność',
})
S["en"].update({
    'dr_title': 'Mastering Doctor', 'dr_analyze': 'Analyze', 'dr_item': 'Song / recording', 'dr_play': 'Play / pause',
    'dr_before': 'Before', 'dr_after': 'After', 'dr_undo': 'Undo fixes', 'dr_apply': 'Apply fixes',
    'dr_accept': 'Accept', 'dr_busy': 'Analyzing…', 'dr_fixing': 'Applying fixes (to a copy – the original stays)…',
    'dr_accepted': 'Doctor: “{name}” will be normalized from the corrected copy',
    'dr_undone': 'Doctor: “{name}” – back to the original',
    'dr_press': 'Click “Analyze”.', 'dr_has_fix': 'This song already has accepted fixes – listen to them or undo.',
    'dr_after_verdict': 'After correction – listen Before / After (same loudness), then accept or undo.',
    'dr_verdict': 'Recommended fixes: {fix} · warnings without a safe fix: {warn}',
    'dr_verdict_ok': 'The recording is fine – no changes.', 'dr_normal': 'normal',
    'dr_sev_ok': 'OK', 'dr_sev_info': 'info', 'dr_sev_fix': 'fix', 'dr_sev_warn': 'warning',
    'dr_intro_album': 'Analysis of a finished song: tone, bass, dynamics, clipping, true peak, stereo and mono, loudness. '
                      'Only real defects that can be fixed safely are corrected – in a copy, with listening and undo. '
                      'Strong bass, compression or wide stereo are character, not errors.',
    'dr_intro_vocal': 'Diagnosis of the vocal recording. Smart Vocal Processing fixes it automatically – “After” is the processed vocal.',
    'dr_album_sub': 'Diagnosis and safe fixes of the songs before normalization',
    'dr_open': 'Check the songs', 'dr_open_sub': 'report, one-click fixes, before / after listening',
    'dr_no_tracks': 'Add songs first (and wait for the analysis)', 'dr_no_vocals': 'Add a vocal first',
    'dr_badge': 'Corrected by Mastering Doctor (copy)', 'dr_menu_d': 'quality diagnosis, safe fixes, before / after',
    'dr_export_head': 'Mastering Doctor – check before export:', 'dr_export_ok': 'no issues',
    'drk_silent': 'Silence / too short', 'drk_dc': 'DC offset', 'drk_polarity': 'Inverted channel polarity',
    'drk_clip': 'Clipping', 'drk_tp': 'True peak', 'drk_bass_phase': 'Out-of-phase bass', 'drk_mono': 'Mono compatibility',
    'drk_wide': 'Wide stereo', 'drk_balance': 'L/R balance', 'drk_sub': 'Rumble below 30 Hz',
    'drk_bass': 'Bass', 'drk_thin': 'Little bass', 'drk_mud': 'Muddy low-mids (200–500 Hz)',
    'drk_harsh': 'Harshness (2.5–5 kHz)', 'drk_bright': 'Lots of top', 'drk_dull': 'Little top',
    'drk_squashed': 'Over-compression', 'drk_dense': 'Dense dynamics', 'drk_dynamic': 'Wide dynamics',
    'drk_quiet': 'Low loudness', 'drk_vquiet': 'Recorded very quietly', 'drk_vhot': 'Recording at 0 dBFS',
    'drk_all_ok': 'No problems',
    'dr_silent_why': 'nothing to analyze.', 'dr_dc_why': 'the offset wastes headroom and clicks at edits.',
    'dr_polarity_why': 'one channel is inverted – the song nearly vanishes in mono.',
    'dr_clip_why': 'flat, cut-off peaks (digital distortion).', 'dr_clip_few_why': 'a few clipped peaks – inaudible.',
    'dr_tp_why': 'peaks above −1 dBTP may distort after encoding.',
    'dr_bass_phase_why': 'the bass is out of phase between channels – it vanishes in mono (phone, club).',
    'dr_mono_why': 'loses loudness when summed to mono – parts may disappear. No safe automatic fix (a mix decision).',
    'dr_wide_why': 'very wide stereo – usually intended character, mono works.',
    'dr_balance_why': 'one channel constantly louder.', 'dr_sub_why': 'energy below 30 Hz (rumble, wind, steps) – inaudible but eats loudness headroom.',
    'dr_vbass_why': 'lots of low end in the recording (proximity effect / rumble).',
    'dr_bass_why': 'bass clearly outside the wide range of finished mixes, throughout the song.',
    'dr_bass_char_why': 'strong bass – within genre character, no change.',
    'dr_thin_why': 'little bass – may be intended (acoustic, speech); the Doctor does not add bass.',
    'dr_mud_why': 'too much 200–500 Hz throughout the song – sounds cloudy.', 'dr_harsh_why': 'too much 2.5–5 kHz throughout the song – fatiguing.',
    'dr_vmud_why': 'cloudy low-mids in the recording.', 'dr_vharsh_why': 'harsh, nasal band in the recording.',
    'dr_section_why': 'only in part of the song – arrangement, not a defect; no change.',
    'dr_bright_why': 'too much top throughout the song – hissy.', 'dr_bright_char_why': 'bright sound – within character.',
    'dr_dull_why': 'little top – may be intended (lo-fi, vintage); the Doctor does not boost highs.',
    'dr_squashed_why': 'peaks almost at the average loudness – compression cannot be undone.',
    'dr_dense_why': 'heavily compressed – usually intended (loud genre).',
    'dr_dynamic_why': 'big quiet/loud differences – natural e.g. in acoustic music.',
    'dr_quiet_why': 'the song is quiet.', 'dr_vquiet_why': 'very weak signal – amplifying it will bring up noise.',
    'dr_vhot_why': 'peaks touch 0 dBFS (no digital clipping).',
    'dr_ok_why': 'nothing needs fixing – no changes recommended.',
    'dr_limited_why': 'corrected within the safe range – the rest is left alone to avoid overdoing it.',
    'dr_dc_act': 'remove DC', 'dr_polarity_act': 'flip the polarity of one channel',
    'dr_clip_act': 'redraw clipped peaks (short clips)', 'dr_tp_act': 'normalization does it automatically (limiter to the ceiling)',
    'dr_bass_phase_act': 'bass below 120 Hz to mono (no phase shift)', 'dr_balance_act': 'balance by half the difference (max 1.5 dB)',
    'dr_sub_act': '28 Hz filter without phase shift', 'dr_smart_act': 'Smart Vocal Processing fixes this automatically',
    'dr_eq_act': 'gentle cut (max 2 dB), proportional to the excess', 'dr_squashed_act': 'avoid the “Loud” target; best fixed in the mix',
    'dr_dynamic_act': '“loud parts” mode or light mastering evens it out, if you want',
    'dr_quiet_act': 'normalization sets the target loudness',
})
# --- Smart Album Mastering (0.25)
S["pl"].update({
    'mp_smart': 'Smart (automatycznie)', 'mp_smart_d': 'Każdy utwór dostaje własną obróbkę, tak by cały album brzmiał spójnie',
    'sa_busy': 'Smart Album: analizuję cały album…', 'sa_wait': 'Smart Album jeszcze analizuje utwory – chwila',
    'sa_row_wait': 'Smart: analizuję…', 'sa_row_fits': 'pasuje do albumu – bez korekty barwy',
    'sa_row_dyn_more': 'trochę więcej sklejenia', 'sa_row_dyn_less': 'mniej kompresji',
    'sa_head': 'SMART ALBUM MASTERING – czy album brzmi spójnie?',
    'sa_tone': 'Barwa: różnice między utworami {before:.1f} dB → {after:.1f} dB po masteringu – {word}.',
    'sa_v_very': 'album brzmi bardzo spójnie', 'sa_v_ok': 'album brzmi spójnie',
    'sa_v_varied': 'utwory nadal brzmią dość różnie (część to zamierzony charakter)',
    'sa_loud': 'Głośność refrenów: od {lo:.1f} do {hi:.1f} LUFS (różnica {d:.1f} dB) – {word}.',
    'sa_lv_ok': 'utwory grają równo głośno', 'sa_lv_diff': 'część utworów jest celowo cichsza (np. ballady, intro)',
    'sa_dyn': 'Dynamika (LRA): najspokojniejszy utwór {lo_n:02d} ({lo:.1f}), najbardziej dynamiczny {hi_n:02d} ({hi:.1f}) – naturalne różnice zostały.',
    'sa_ref': 'Punkt odniesienia: barwa utworu referencyjnego.',
    'sa_top': 'Najwięcej poprawek dostały utwory: {tracks}.', 'sa_top_none': 'Żaden utwór nie wymagał korekty barwy – album był już spójny.',
    'sa_per_track': 'Utwory (końcowe LUFS · true peak · LRA) i co zostało zrobione:',
    'sa_fits': 'pasuje do reszty albumu – tylko wspólny, lekki mastering',
    'sa_eq': '{zone} {g:+.1f} dB – {why}', 'sa_more': 'było go o {d:.1f} dB więcej niż w reszcie albumu',
    'sa_less': 'było go o {d:.1f} dB mniej niż w reszcie albumu',
    'sa_dyn_more': 'trochę więcej kompresji – utwór był dużo bardziej skokowy niż reszta',
    'sa_dyn_less': 'mniej kompresji – utwór był już mocno ściśnięty',
    'sa_still': 'nadal się wyróżnia: {zones} – zostawione, żeby nie zmieniać charakteru utworu',
    'sa_z_sub': 'najniższy bas', 'sa_z_bass': 'bas', 'sa_z_lowmid': 'dół środka (buczenie)', 'sa_z_mid': 'środek',
    'sa_z_presence': 'wyrazistość (wokal, gitary)', 'sa_z_air': 'góra (powietrze)',
    'sa_explain': 'Smart poprawia tylko to, co wyraźnie odstaje od reszty albumu, i tylko o połowę różnicy – utwory zachowują swój charakter. '
                  'Głośność wyrównuje wybrany sposób normalizacji, a limiter pilnuje pułapu true peak.',
})
S["en"].update({
    'mp_smart': 'Smart (automatic)', 'mp_smart_d': 'Every song gets its own processing so the whole album sounds consistent',
    'sa_busy': 'Smart Album: analyzing the whole album…', 'sa_wait': 'Smart Album is still analyzing the songs – a moment',
    'sa_row_wait': 'Smart: analyzing…', 'sa_row_fits': 'fits the album – no tone correction',
    'sa_row_dyn_more': 'a little more glue', 'sa_row_dyn_less': 'less compression',
    'sa_head': 'SMART ALBUM MASTERING – does the album sound consistent?',
    'sa_tone': 'Tone: differences between songs {before:.1f} dB → {after:.1f} dB after mastering – {word}.',
    'sa_v_very': 'the album sounds very consistent', 'sa_v_ok': 'the album sounds consistent',
    'sa_v_varied': 'songs still sound fairly different (partly intended character)',
    'sa_loud': 'Chorus loudness: {lo:.1f} to {hi:.1f} LUFS (difference {d:.1f} dB) – {word}.',
    'sa_lv_ok': 'the songs play equally loud', 'sa_lv_diff': 'some songs are intentionally quieter (e.g. ballads, intro)',
    'sa_dyn': 'Dynamics (LRA): calmest song {lo_n:02d} ({lo:.1f}), most dynamic {hi_n:02d} ({hi:.1f}) – natural differences kept.',
    'sa_ref': 'Reference point: the tone of the reference track.',
    'sa_top': 'Most corrections went to songs: {tracks}.', 'sa_top_none': 'No song needed a tone correction – the album was already consistent.',
    'sa_per_track': 'Songs (final LUFS · true peak · LRA) and what was done:',
    'sa_fits': 'fits the rest of the album – only the shared light mastering',
    'sa_eq': '{zone} {g:+.1f} dB – {why}', 'sa_more': 'it had {d:.1f} dB more than the rest of the album',
    'sa_less': 'it had {d:.1f} dB less than the rest of the album',
    'sa_dyn_more': 'a little more compression – the song was far jumpier than the rest',
    'sa_dyn_less': 'less compression – the song was already squashed',
    'sa_still': 'still stands out: {zones} – left alone to keep the song’s character',
    'sa_z_sub': 'deep bass', 'sa_z_bass': 'bass', 'sa_z_lowmid': 'low-mids (boom)', 'sa_z_mid': 'mids',
    'sa_z_presence': 'presence (vocals, guitars)', 'sa_z_air': 'top (air)',
    'sa_explain': 'Smart only corrects what clearly sticks out from the rest of the album, and only by half the difference – songs keep their character. '
                  'Loudness is matched by the chosen normalization method and the limiter keeps the true-peak ceiling.',
})

# 0.26 Smart Vocal Cleanup + Smart Audio Repair
S["pl"].update({
    'fx_smartclean': 'Smart Cleanup i naprawa', 'scm_both': 'Wyczyść i napraw wokale',
    'scm_both_d': 'cisza na początku/końcu i w długich przerwach + kliknięcia, przester', 'scm_clean': 'Tylko Smart Cleanup',
    'scm_clean_d': 'szum w ciszy wyciszony łagodnie, oddechy i końcówki słów zostają',
    'scm_repair': 'Tylko Smart Repair', 'scm_repair_d': 'kliknięcia, trzaski, krótki przester – na kopii, oryginał nietknięty',
    'sc_ctx': 'Smart Cleanup i naprawa tej ścieżki', 'sc_busy': 'Smart Cleanup jeszcze pracuje – chwilka',
    'sc_working': 'Smart Cleanup: analizuję wokale…', 'sc_error': 'nie udało się przeanalizować pliku',
    'sc_head': 'cisza na początku {s:.1f} s', 'sc_tail': 'cisza na końcu {s:.1f} s',
    'sc_gaps': 'przerwy między frazami wyciszone: {n}', 'sc_already': 'już wyczyszczona wcześniej',
    'sc_clean_quiet': 'przerwy są już czystą ciszą – zostawione', 'sc_clean_noisy': 'głos ledwo nad szumem – przerw nie ruszam',
    'sc_clean_none': 'nic do wyciszenia', 'sc_fixed_click': 'naprawione kliknięcia: {n}',
    'sc_fixed_clip': 'naprawione krótkie przesterowania: {n}', 'sc_no_problems': 'bez kliknięć i przesteru',
    'sc_warn_click': 'dłuższe kliknięcie – odsłuchaj (nie ruszane, mogłoby uciąć głoskę)',
    'sc_warn_crackle': 'seria trzasków / zniekształcenie – odsłuchaj, najlepiej nagrać ponownie',
    'sc_warn_clip_long': 'mocny przester – nie da się bezpiecznie odtworzyć',
    'sc_warn_dropout': 'dziura w nagraniu (cyfrowa cisza) – odsłuchaj',
    'sc_title': 'Smart Cleanup i naprawa', 'sc_ok': 'OK', 'sc_undo': 'Cofnij',
    'sc_body': 'Oryginalne pliki są nietknięte. Ctrl+Z cofa całość. ⚠ = miejsca do odsłuchania.',
    'tl_undone_repair': 'Cofnięto naprawę (Smart Repair)',
})
S["en"].update({
    'fx_smartclean': 'Smart Cleanup & Repair', 'scm_both': 'Clean up and repair vocals',
    'scm_both_d': 'silence at start/end and in long pauses + clicks, clipping', 'scm_clean': 'Smart Cleanup only',
    'scm_clean_d': 'noise in pauses faded out gently, breaths and word endings kept',
    'scm_repair': 'Smart Repair only', 'scm_repair_d': 'clicks, crackles, short clipping – on a copy, the original stays',
    'sc_ctx': 'Smart Cleanup & Repair this track', 'sc_busy': 'Smart Cleanup is still working – a moment',
    'sc_working': 'Smart Cleanup: analyzing vocals…', 'sc_error': 'the file could not be analyzed',
    'sc_head': 'silence at the start {s:.1f} s', 'sc_tail': 'silence at the end {s:.1f} s',
    'sc_gaps': 'pauses between phrases muted: {n}', 'sc_already': 'already cleaned earlier',
    'sc_clean_quiet': 'pauses are already clean silence – left alone', 'sc_clean_noisy': 'voice barely above the noise – pauses left alone',
    'sc_clean_none': 'nothing to mute', 'sc_fixed_click': 'clicks repaired: {n}',
    'sc_fixed_clip': 'short clipping repaired: {n}', 'sc_no_problems': 'no clicks or clipping',
    'sc_warn_click': 'longer click – listen (left alone, fixing could cut a consonant)',
    'sc_warn_crackle': 'crackle / distortion – listen, re-recording is best',
    'sc_warn_clip_long': 'heavy clipping – cannot be restored safely',
    'sc_warn_dropout': 'dropout (digital silence) – listen',
    'sc_title': 'Smart Cleanup & Repair', 'sc_ok': 'OK', 'sc_undo': 'Undo',
    'sc_body': 'Original files are untouched. Ctrl+Z undoes everything. ⚠ = spots to listen to.',
    'tl_undone_repair': 'Repair undone (Smart Repair)',
})

# 0.26 Smart Batch Processing
S["pl"].update({
    'sb_title': 'Smart Batch – wiele wokali', 'sb_menu_d': 'wiele plików naraz → gotowe wokale + raport, oryginały nietknięte',
    'sb_intro': 'Wybierz nagrania i kliknij Start. Każdy plik jest analizowany osobno: śpiew dostaje styl wybrany w projekcie, '
                'mowa – Podcast (w projekcie Rap – Rap), a nagranie, które nie jest wokalem (instrument, gotowy miks), '
                'tylko wyrównanie poziomu. Wyniki trafiają do nowego folderu jako WAV 24 bit.',
    'sb_sources': 'Materiały', 'sb_pick': 'Wybierz pliki', 'sb_tracks': 'Wokale z projektu', 'sb_clear': 'Wyczyść listę',
    'sb_audio': 'Pliki audio', 'sb_clean': 'Smart Cleanup i naprawa',
    'sb_clean_d': 'cisza/szum w przerwach, kliknięcia i krótki przester – bezpiecznie, bez odszumiania',
    'sb_out': 'Folder wyników', 'sb_out_auto': 'nowy folder „PMA Batch …” obok pierwszego pliku',
    'sb_out_change': 'Zmień', 'sb_out_err': 'Nie można zapisać w folderze wyników: {err}',
    'sb_start': 'Start', 'sb_stop': 'Zatrzymaj', 'sb_auto': 'automatyczny dobór', 'sb_working': 'przetwarzanie…',
    'sb_progress': '{d} z {n}', 'sb_cancelled': 'zatrzymane – nie przetworzono', 'sb_skipped': 'pominięty',
    'sb_why_too_short': 'za krótki (poniżej 0,5 s)', 'sb_why_silent': 'sama cisza',
    'sb_why_unreadable': 'nie da się odczytać pliku (uszkodzony lub nieobsługiwany format)',
    'sb_kind_singing': 'śpiew', 'sb_kind_speech': 'mowa', 'sb_kind_other': 'nie wokal (bez obróbki)',
    'sb_kind_track': 'wokal z projektu',
    'sb_fixed': 'naprawione kliknięcia/przester: {n}',
    'sb_cleaned': 'wyciszone: początek {head:.1f} s, koniec {tail:.1f} s, przerwy {gaps}',
    'sb_rep_head': 'SMART BATCH – gotowe {ok} z {n} plików. Oryginały nie zostały zmienione.',
    'sb_was_cancelled': 'Przetwarzanie zatrzymane – część plików pominięto.', 'sb_time': 'Czas: {s:.0f} s.',
    'sb_open': 'Otwórz folder z wynikami', 'sb_done': 'Smart Batch: gotowe {ok} z {n}',
})
S["en"].update({
    'sb_title': 'Smart Batch – many vocals', 'sb_menu_d': 'many files at once → finished vocals + report, originals untouched',
    'sb_intro': 'Choose recordings and click Start. Every file is analyzed on its own: singing gets the style chosen in the '
                'project, speech – Podcast (Rap in a Rap project), and a recording that is not a vocal (instrument, '
                'finished mix) only gets its level evened. Results go to a new folder as WAV 24 bit.',
    'sb_sources': 'Material', 'sb_pick': 'Choose files', 'sb_tracks': 'Vocals from the project', 'sb_clear': 'Clear the list',
    'sb_audio': 'Audio files', 'sb_clean': 'Smart Cleanup & Repair',
    'sb_clean_d': 'silence/noise in pauses, clicks and short clipping – safely, no noise reduction',
    'sb_out': 'Results folder', 'sb_out_auto': 'a new “PMA Batch …” folder next to the first file',
    'sb_out_change': 'Change', 'sb_out_err': 'Cannot write to the results folder: {err}',
    'sb_start': 'Start', 'sb_stop': 'Stop', 'sb_auto': 'automatic choice', 'sb_working': 'processing…',
    'sb_progress': '{d} of {n}', 'sb_cancelled': 'stopped – not processed', 'sb_skipped': 'skipped',
    'sb_why_too_short': 'too short (under 0.5 s)', 'sb_why_silent': 'silence only',
    'sb_why_unreadable': 'the file cannot be read (damaged or unsupported format)',
    'sb_kind_singing': 'singing', 'sb_kind_speech': 'speech', 'sb_kind_other': 'not a vocal (left unprocessed)',
    'sb_kind_track': 'vocal from the project',
    'sb_fixed': 'clicks/clipping repaired: {n}',
    'sb_cleaned': 'muted: start {head:.1f} s, end {tail:.1f} s, pauses {gaps}',
    'sb_rep_head': 'SMART BATCH – {ok} of {n} files done. Original files were not changed.',
    'sb_was_cancelled': 'Processing stopped – some files were skipped.', 'sb_time': 'Time: {s:.0f} s.',
    'sb_open': 'Open the results folder', 'sb_done': 'Smart Batch: {ok} of {n} done',
})

S["pl"].update({'sb_accept': 'Akceptuj', 'sb_accept_d': 'zaznaczone wyniki do projektu: wokale z projektu podmienione, nowe pliki jako nowe ścieżki (Ctrl+Z cofa)',
                'sb_take': 'weź do projektu', 'sb_accepted': 'Smart Batch: w projekcie {n} wyników (Ctrl+Z cofa)',
                'sb_review': 'Kliknij wynik, aby odsłuchać cały utwór: Przed / Po'})
S["en"].update({'sb_accept': 'Accept', 'sb_accept_d': 'checked results into the project: project vocals replaced, new files as new tracks (Ctrl+Z undoes)',
                'sb_take': 'take into the project', 'sb_accepted': 'Smart Batch: {n} results in the project (Ctrl+Z undoes)',
                'sb_review': 'Click a result to listen to the whole track: Before / After'})
S["pl"]['sb_review_wait'] = 'Odsłuch Przed / Po – dostępny po przetworzeniu (▶ przy wyniku)'
S["en"]['sb_review_wait'] = 'Before / After listening – available after processing (▶ next to a result)'
S["pl"]['sb_review'] = 'Odsłuchaj cały utwór: Przed / Po'
S["en"]['sb_review'] = 'Listen to the whole track: Before / After'
S["pl"].update({'sb_all': 'Wszystkie razem', 'sb_all_d': 'zaznaczone wokale grane razem (z przesunięciami i podkładem): Przed = oryginały, Po = wyniki',
                'sb_all_wait': 'przygotowuję odsłuch całości…', 'sb_all_name': 'Wszystkie razem ({n})', 'sb_all_err': 'nie udało się przygotować odsłuchu całości'})
S["en"].update({'sb_all': 'All together', 'sb_all_d': 'checked vocals played together (with offsets and the backing): Before = originals, After = results',
                'sb_all_wait': 'preparing the whole-set listening…', 'sb_all_name': 'All together ({n})', 'sb_all_err': 'could not prepare the whole-set listening'})
