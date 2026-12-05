# linux-project-mastering-audio — Linux Project Mastering Audio

A focused mastering app for Ubuntu with two tabs:

1. **Vocals** – master your vocal tracks (lead, ad-libs, backing vocals…), listen live with per-track volume and
   reverb/echo sliders, then **MERGE VOCALS** or **MERGE WITH BEAT** → a single WAV or MP3.
2. **Album** – finished, mixed songs: optional light **mix mastering**, **loudness normalization of the whole album**,
   an album chart and fair **A/B listening**, then **NORMALIZE**.

It is not another Audacity – just what you need. The interface is available in **English and Polish**.

---

## Vocals tab

1. Drop **1–20 audio files** – WAV, FLAC, AIFF, **MP3**, M4A/AAC, OGG or Opus (mono or stereo; the same goes for the
   backing track and the Album tab). Tracks get the letters **A, B, C…** by file name.
   They should all start at the same moment (the way a DAW exports stems).
2. Pick a **mastering option** – the tile sets every track, and each track can be changed on its own:

   | Option | Character | Reverb / echo (start) |
   |---|---|---|
   | **Studio** | clean and clear | subtle plate reverb (15%) |
   | **Radio** | upfront, bright, firmer compression | short slap echo + small reverb (20%) |
   | **Warm** | soft and full, light saturation | velvet, longer reverb (28%) |
   | **Space** | lots of air | big reverb + ping-pong echo (40%) |
   | **Rap** | hard, crisp, close | dry, very short echo (12%) |
   | **Pop** | bright and upfront, dense compression | reverb + short echo (22%) |
   | **Acoustic** | natural, light compression | small room (18%) |
   | **R&B / Soul** | warm and smooth | long reverb + ping-pong echo (30%) |
   | **Speech** | podcast, voice-over – dry and clear | no effect (0%) |
   | **Lo-fi** | narrow band, saturation, vintage | small reverb + echo (25%) |
   | **AUTO-TUNE** | hard pitch correction – the robotic vocal effect | reverb + ping-pong echo (22%) |
   | **Sample** | no processing at all – e.g. a piece of another song to scratch | – (0%) |
   | **MANUAL** | you set everything with sliders | – |

   Every option is a chain of: low-cut filter, mud/presence correction, a two-pass **de-esser** (tames s / sh / ch),
   compression, saturation and air on top; the effect (reverb/echo) is sent after filtering, as in a pro mix.
   **AUTO-TUNE** detects the pitch every 10 ms and snaps it hard to the nearest semitone (A = 440 Hz) using its own
   TD-PSOLA engine – no extra libraries.

   **Smart Vocal Processing** (automatic, every option except MANUAL and Sample): before processing, each recording is
   analyzed – tonal balance, boom / mud / harshness / air, sibilance and where it sits, dynamics and crest, clipping,
   an inverted channel, noise. The option's chain is then gently adapted to that recording: a higher low-cut (never
   above the lowest sung note), up to three corrective EQ bands (max ±3 dB, only for clear deviations), de-esser
   threshold and band, compressor threshold / ratio (less on an already squashed take), less saturation on clipped or
   noisy takes, clipped peaks redrawn, audible **breaths** between phrases turned down (before and after the compressor, about −15 dB in total; not removed) and a
   final peak guard (−1 dBTP). The option's own EQ stays, so its character is
   kept; the analysis is deterministic and the original files are never touched. What was changed is in the log.

   With **MANUAL**, slider tiles appear under the tracks (2–4 per row depending on window width):
   **Tone (EQ)** – low cut, body 200 Hz, mud 350 Hz, presence 3.5 kHz, air 12 kHz; **Compression** – threshold, ratio,
   attack, release; **De-esser & saturation**; **Space** – reverb, pre-delay, echo and echo repeats. Changes are heard
   about a second after you release a slider, and the settings are remembered.
3. For every track: **Volume** (−24…+12 dB), **Reverb / echo** (0–100%; 0 = off), **Offset** (up to ±10 min – drag the clip anywhere
   on the timeline; + later, − earlier; the slider covers ±30 s for fine moves), **Mute** (muted tracks are left out).
   **Backing track (instrumental)** – a card above the vocal tracks: load the music and hear the vocals against it.
   It plays unprocessed, levelled to about 2 dB above the vocals, with its own **volume**, **offset** and **mute**; it is
   for listening only unless you switch on **Include the backing track in the merged file**.
   **Timeline** – above the tracks, Audacity-style: the backing track and every vocal as a clip with its waveform.
   Grab a clip and drag it left / right to set its offset (snaps to 10 ms, can be switched off); click the ruler to seek,
   Ctrl + wheel zooms (a **scrollbar** under the timeline appears when zoomed in, and the view follows playback),
   Shift + wheel pans, ← → move the selected clip by 1 ms (Shift: 10 ms), double-click resets it.
   Each lane has a **volume knob** next to its name: drag it up / down, drag with the **middle mouse button** anywhere on
   the lane, or scroll over the name (±0.5 dB); double-click the knob for 0 dB. It is the same value as the Volume slider. The **M** button next to it mutes the lane
   (red = muted), the same as the mute button on the track card. **S** (solo) plays only the lanes with S switched on (several
   at once, the backing track too) – for listening only, the merged file is not affected.
   Waveforms are drawn at their real level, including the volume slider and mute. Every vocal comes out of mastering at
   the same level (−20 LUFS = slider at 0 dB); **Level all** sets every volume slider back to 0 dB.
   **Editing on the timeline** – the toolbar has **Move** (hand) and **Select** tools (or drag with Shift):
   **Cut** (Ctrl+X – copies and leaves silence, so the vocal stays in time with the beat), **Copy** (Ctrl+C),
   **Paste** (Ctrl+V – a **separate clip** at the red cursor on the selected track's lane; it moves and trims on its own,
   follows the lane's volume / reverb / M / S, Delete removes it; e.g. duplicate a chorus),
   **Delete** (Delete / Backspace – removes clips inside the selection, trims or splits clips it touches; on the track itself
   the part becomes silence so the vocal stays in time), **Silence** (M – complete silence on the selection) and **Undo** (Ctrl+Z – also undoes moving a clip, the
   volume knob and the M button); Space plays / pauses.
   **Scratch** (toolbar): DJ scratches made from the start of the selection (about one beat, e.g. the first syllable),
   in time with the beat – the tempo is detected from the backing track (and can be adjusted); styles Baby, Chirp,
   Transformer or Mix, up to 8 beats; the scratch stays **inside the selection** and blends into the rest of the vocal
   (60 ms crossfade), so select just the start of a phrase. Sample: the start of the selection (1 beat) or the whole
   selection. To scratch a piece of another song, add it as a track with the **Sample** option (no processing).
   **Genres and patterns:** the scratch window has a **Genre** (Basic, **RAP / HIP-HOP**) and a **Pattern** – RAP / HIP-HOP:
   Boom bap baby, Chirps in 16ths, Transformer, Tear, Flare, Scribble, Drop on the “one” – laid out on a 16th-note grid,
   1/2–8 bars long. The backing track's tempo, beat phase and “one” are detected (rap tempo kept within 80–110 BPM), so a
   ready sound lands exactly on the nearest bar.
   **Scratch presets** (no vocal needed): “Aaah”, Stab, “Fresh”, soft tone or Kick – synthesized sounds scratched in the
   detected tempo and the chosen style / length, added as a new **Sample** track at the cursor.
   **Right-click** on the timeline opens a menu: Cut, Copy, Paste, Silence, Scratch… and **Delete** (the clip, the track
   or the backing track); Ctrl+Z brings a deleted track / clip back and also undoes adding a scratch preset track.
   **Lane height** (toolbar): Small / Medium / Large (40 / 80 / 130 px, also Ctrl+Shift+wheel); drag a lane's bottom edge
   to resize just that lane (double-click it for the default); **Selected larger** makes the lane you work on large and the
   others narrow, like in Audacity. Heights are saved in the project.
   **Trim a clip:** with the Move tool, grab the left / right edge of a clip (the cursor turns into ↔) and drag it in –
   the audio outside the frame is removed (with short fades), leaving room to paste something right next to it.
   **Several tracks at once:** drag the selection up / down across lanes – Copy / Cut take the part from every selected
   track and Paste puts each back on its own track at the cursor, keeping their exact arrangement (Cut + Paste moves a
   whole block); one Ctrl+Z undoes the whole block.
   Fine-tune a selection from the keyboard: **Shift + ← →** moves its end, **Ctrl + Shift + ← →** its start (10 ms,
   with Alt 1 ms); the selection shows its start, end and length in milliseconds.
   Edits work on the processed audio, keep 5 ms fades at the edges and are saved in the project.
   Vocal tracks are shown in **two columns**.
4. **Live listening** (bar at the bottom): transport buttons ⏮ to start (Home) · ▶ play / pause (Space) · ■ stop (back to
   where playback started) · ⏭ to the end (End) · 🔁 loop (repeats the selection, or the whole song without one); sliders work during playback, the meter shows the peak of the sum and warns
   when it is too loud. Seeking is safe: the jump happens when the slider stops, and if playback ever stalls the
   player rebuilds itself at the same position.
5. **MERGE VOCALS** or **MERGE WITH BEAT** (two buttons side by side) – then choose the
   format (**WAV 24 bit**, **WAV 16 bit / 44.1 kHz** with dither, **MP3 320 / 256 / 192 kbps**); the file sounds exactly
   like the live preview. If the sum goes above −1 dBTP, a true-peak limiter protects the peaks.

Processed tracks are cached in `~/.cache/linux-project-mastering-audio/vocal/`, so going back to an option you have
already heard is instant (the cache is safe to delete).

## Album tab

Two equal columns – tracks and the chart on the left, settings on the right – with A/B listening below at full width
(a single column in a narrow window).

1. Drop finished tracks (order = file names). Each one shows its loudness (LUFS), true peak (dBTP) and the
   **predicted change** for the chosen settings.
2. **The album in numbers** – a chart of every track's loudness before and after (LUFS), the target line and the
   loudness range (LRA). Before normalizing, the "after" bars are predicted; afterwards they are measured.
3. **Mix mastering** (optional, before normalization): **No mastering**, **Gentle**, **Warm**, **Modern**, **Punchy** –
   subsonic filter, tone correction, glue compression and gentle saturation. The track's loudness stays the same,
   so album levelling works exactly as before. **Listen to preview** plays 20 s of the loudest part of the chosen
   track with that mastering and level straight in the A/B player – before you normalize the whole album.
4. **Target level** (with a peak ceiling matched to the target):
   - Streaming – Spotify, YouTube (−14 LUFS) – peaks up to −1 dBTP
   - Apple Music (−16 LUFS) – peaks up to −1 dBTP
   - CD / store (−10 LUFS) – peaks up to **−2 dBTP**
   - Loud – club, rap (−8 LUFS) – peaks up to **−2 dBTP**
   - **Custom (MANUAL)** – type any level from −30 to −5 LUFS (a hint with typical values is shown below the field);
     ceiling −1 dBTP up to −14 LUFS, louder −2 dBTP

   Loud masters gain higher peaks when streaming services re-encode them (Ogg, AAC, Opus), so they get 1 dB more
   headroom – as Spotify recommends for material louder than −14 LUFS.
5. **Matching method:**
   - **Equal choruses (recommended)** – the loud parts of all songs at the same level; quiet verses keep their dynamics,
   - **Equal average** – identical LUFS for every song,
   - **One album gain** – the loudest song hits the target and the rest get the same gain (mix differences stay).
6. **Output:** WAV (CD 16 bit / 44.1 kHz with dither, or Hi-Res 24 bit), MP3 320 kbps, MP4 (AAC 256 kbps, FDK
   encoder) – with PNG cover art and tags (title from the file name, artist, album, track number).
7. **NORMALIZE** → a **`normalized/`** folder next to the originals + a report (before/after, chorus level, LRA and how
   many dB the limiter cut). If the limiter cut more than 3 dB on a track, the app warns you – the master may sound flat.
8. **Reference track** – load a song that sounds the way you want: the app compares the album with it (loudness, LRA,
   peak, bass / mids / highs), draws both average 1/3-octave spectra, explains the differences and suggests a correction:
   **Use the reference level** (sets a custom target) and a suggested **mastering** style.
9. **Whole album in one file + CUE** (Output): one extra WAV with a CUE sheet, with a **gap** between tracks (silence,
   marked as pregap) or a **crossfade** (equal-power).
10. **A/B listening** (after normalizing or with a preview): pick a track and switch **A · original** / **B · after**
   while it plays. Both versions play at **the same loudness** (the louder one is turned down), so you hear only the
   difference in sound – no "louder = better" illusion. Below the player: precise **EBU R128** readings for A and B
   at once – **momentary** (400 ms), **short-term** (3 s) and **integrated** – refreshed every 100 ms, plus **two meters
   side by side** in the style of the current theme (the heard version is highlighted), a live **1/3-octave spectrum
   analyzer** of both versions with the average tone change (bass / mids / highs), and **B as streamed** – version B
   after AAC 256, Opus 160, Ogg Vorbis 320 or MP3 128 encoding and decoding, with the peak after the codec. Changing the mastering,
   target, method or track list stops an outdated A/B with a hint; going back to the last settings restores it.

Without mix mastering the sound does not change: only gain + peak protection (soft clipper and true-peak limiter).
MP3 and MP4 files are checked **after encoding** and corrected automatically if the codec pushed the peaks too high.

## Themes

Menu (☰) → **Theme** – switches live, no restart, and is remembered:

- **System** – the standard Ubuntu/GNOME look (light or dark like the system),
- **Aurora** – pastel glass in light mode, an aurora glow on deep navy in dark mode; follows the system light/dark setting,
- **Neon Studio** – dark glass and the cyan → violet → pink gradient of the app icon, glowing bars and meters,
- **Hologram** – a cockpit HUD: grid, sharp edges, fixed-width digits, segmented meters,
- **Analog console** – graphite and amber, hardware-style buttons, needle VU meters in A/B,
- **Studio Pro (ergonomic)** – made for long sessions: no pure black or white, panels separated by slightly lighter
  backgrounds instead of bright frames, a single muted amber accent, tabular digits that don't jitter, translucent
  chart bars with a thin outline, and calm meter zones (green – safe, amber – caution, red only at the very top).

## Mini terminal

The terminal button in the title bar (top right) opens a small window that shows live what the engine is doing:
loading and measurements (LUFS, true peak), every vocal processing step (filter, EQ, de-esser, compression, reverb,
echo), the GStreamer mixer, gain and limiter iterations during normalization, peak checks after MP3/MP4 encoding and
file writes. It is hidden at start-up and opens only when you click the icon.

## Projects

Closing the app with unsaved changes asks whether to save them (Save / Don't save / Cancel).

Buttons in the title bar (and menu ☰): **New project** (Ctrl+N – asks to save unsaved changes), **Save project** (Ctrl+S)
and **Open project…** (Ctrl+O) – a `.pmaproj` file keeps both tabs: vocal tracks with
their options, volumes, effects and offsets, the backing track, MANUAL sliders, album tracks, mastering, target, method,
output settings, cover, reference and codec. Missing files are listed and skipped. A project can also be opened from
the command line.

## Other

- Splash screen with the version; **English / Polish** interface (follows the system, switch in the menu).
- The icon in the app menu and dock follows the system **dark / light** theme, even while the app is closed.
- Closing the window quits the app (asks first while work is in progress). A notification when work is done.
- Original files are never changed.

## Installation

Download the latest `linux-project-mastering-audio_<version>_all.deb` from the
[Releases page](https://github.com/jgu-linux-apps/linux-project-mastering-audio/releases/latest):

```bash
sudo apt install ./linux-project-mastering-audio_<version>_all.deb
```

Requirements: Ubuntu 24.04+ (libadwaita ≥ 1.5). Dependencies install automatically: GTK4/libadwaita, GStreamer,
numpy, scipy, python3-soundfile, ffmpeg, fdkaac (from the *multiverse* repository, enabled on standard Ubuntu).

```bash
linux-project-mastering-audio --version
linux-project-mastering-audio --icon-sync      # switch the icon once
linux-project-mastering-audio files*.wav       # open with files (they go to the active tab)
```

## Building from source

The source code lives in the repository's `src/` folder; `.deb` packages are not in git, they are on
[Releases](https://github.com/jgu-linux-apps/linux-project-mastering-audio/releases). Pushing a `vX.Y.Z` tag that matches
`VERSION` in `src/src/pma/__init__.py` runs GitHub Actions (`.github/workflows/release.yml`), which build the package
and publish the release. Run the commands inside `src/`:

```bash
python3 tools/make_assets.py data          # icons + splash screen
./packaging/build-deb.sh                    # -> dist/linux-project-mastering-audio_<version>_all.deb
./bin/linux-project-mastering-audio         # run without installing
```

Layout: `src/pma/engine/vocal.py` (vocal mastering, effects, auto-tune, merging), `src/pma/engine/master.py`
(mix mastering), `src/pma/engine/normalize.py` (album normalization), `src/pma/engine/dsp.py` (BS.1770-4 LUFS,
true peak, compressor, limiter), `src/pma/engine/export.py` (WAV/MP3/MP4), `src/pma/ui/` (GTK4/libadwaita, themes,
live GStreamer mixer and A/B player), `tests/` (test track generators).

## Smart Vocal Cleanup & Repair

**Effects → Smart Cleanup & Repair** (all vocals) or right-click a vocal track → *Smart Cleanup & Repair this track*. No settings.

- **Cleanup** – mutes only pure noise: before the first phrase, after the last one and in pauses longer than 1.5 s. Breaths, soft word endings and short (musical) pauses are kept; 0.25 s before and 0.4 s after every phrase stay untouched, fades are placed inside the noise. Quiet intros/ambience (louder than −45 dBFS) and recordings whose pauses are already clean silence are left alone. The reverb/echo of a phrase may ring 1.5 s into a muted pause. Stored as one timeline edit.
- **Repair** – isolated clicks (≤ 1.5 ms) and short clipped tops are re-drawn in a **copy** in the cache; longer clicks, crackle, heavy clipping and dropouts are only listed with their time so you can listen. No noise reduction, no EQ.
- One Ctrl+Z (or *Undo* in the report) reverts everything; original files are never written; works with every preset, Manual and Smart Vocal Processing; saved in the project.

## Smart Batch Processing

**File → Smart Batch – many vocals…** (also in Effects → Smart Cleanup & Repair). Choose files (or *Vocals from the project*), click **Start**.

- Each file is analyzed on its own: **singing** → the vocal style chosen in the project, **speech** → Podcast (Rap in a Rap project), **not a vocal** (instrument, finished mix, wide stereo) → Sample, i.e. level only – its sound is not touched. Project vocals keep their own preset.
- Smart Audio Repair + Smart Vocal Processing 0.23 + Smart Vocal Cleanup (one switch, on by default); the preset's own reverb/echo amount.
- Results: new WAV 24-bit files in a new `PMA Batch <date>` folder next to the first file (or a folder you choose); nothing is ever overwritten (`(2)` suffix); the report is shown and saved as `PMA Batch report.txt`.
- **Review**: click a finished file – the whole track plays with **Before / After** (original vs. result, level-matched, in sync – switching never jumps in time) and a position slider.
- **All together**: the checked vocals play together as in the project (offsets, volumes, with the backing) – Before = originals, After = results, same level-matched switch.
- **Accept**: checked results go into the project – project vocals are replaced in place (offset, volume, mute and edits kept), new files become new tracks; preset Sample (the processing is already in the file). One Ctrl+Z reverts it.
- Queue: up to 4 files in parallel, limited by CPU cores and free RAM (long files wait for each other); broken / silent / too-short files are skipped and listed; **Stop** finishes the files in progress and skips the rest.

## Smart Export & Quality Check

Runs by itself when you click **Normalize / Export** in the Album tab. The export itself always starts only by your click; Smart Export QC never re-exports, never changes the format, target, true-peak ceiling or any other export setting on its own.

- **Before export** – source format (lossy source, low sample rate, bit depth, mono / multichannel), length (CD 4 s minimum, 79:57 disc limit), silence at the start/end, peaks over 0 dBTP, how much the limiter will have to cut for the chosen profile, LRA vs. profile, duplicate file names, tags and cover (size, square), existing files in the output folder. Profile requirements can be corrected with **Apply advice and export** (CD → WAV 16 bit / 44.1 kHz, Apple Music → WAV 24 bit) – only after your click. Without warnings the export starts straight away.
- **After export** – every written file is decoded and checked against the settings you chose. Each finding is marked *critical* (the file does not meet the chosen settings) or *information*, with a likely cause and a suggested fix. **Check again** re-checks the written files without exporting again.

| Check | WAV | MP3 / MP4 (AAC) |
|---|---|---|
| File present, readable (decodes) | ✓ | ✓ |
| Container / codec of the chosen format | ✓ | ✓ (+ bitrate 320 / 256 kbps) |
| Sample rate and bit depth of the WAV quality setting (16 bit 44.1 kHz / 24 bit source rate) | ✓ | – (lossy) |
| Cut-short file (incomplete write) | ✓ by the WAV header's data size | only indirectly: length vs. the source |
| Length vs. the source | ✓ (±0.08 s) | ✓ (±0.15 s, codec padding) |
| Integrated LUFS vs. target, true peak vs. ceiling, LRA (measured, shown) | ✓ | ✓ |
| Clipping (flat full-scale runs only) | ✓ | ✓ (after decoding) |
| Silent holes inside a song (≥ 2 s, information only) | ✓ | ✓ |
| Tags, embedded cover, one-file album CUE | tags ✓ / CUE ✓ | tags + cover ✓ |

The checker also understands FLAC (header frame count) and 32-bit / float WAV, but the app does not export those formats.

## Smart Assistant ★

The ★ button in the header bar – one place for the whole project. It is a guide, not another processor: it reads the project and the results of the existing analyzers and only opens / runs an existing feature after your click. The number is how many steps are open; the colour shows errors / warnings.

- **Vocals** – missing files and render errors, Smart Cleanup & Repair done or not, tracks without a preset or with *Reject Smart* (shown as your choice, never changed), and – measured when you open the ★ panel, read-only – the **role of every vocal** (lead, second lead, double, ad-lib, backing, unclear) and whether the ad-libs / backing are too loud against the lead (doubles are never called too loud).
- **Album** – loudness and dynamics spread between songs (measured values), tone spread when Smart Album has analysed the songs, a Reference Track that was not compared yet, Mastering Doctor, missing artist / album title, warnings of the last pre-export check, export state.
- **Modes** – in MANUAL it only informs; in SMART AUTO / SMART ASSISTED it can start the run of *that* mode. It never switches modes, presets, levels, the reference, the target or export settings by itself.
- Remembers what was done with a fingerprint of each file (size + modification time), saved in the project – a finished operation is not offered again until the material changes. Every line says why (with the measured value); nothing that was not measured is claimed. *Project report* shows the same in SMART REPORT form.

## SMART REPORT

Every Smart feature reports in the same window and the same order (VOCALS, Smart Doctor, Smart Album, SMART AUTO, SMART ASSISTED, Reference Matching, Smart Batch, Export, Project):

1. **Assessment** – one plain status: *Ready*, *Partly improved*, *No correction needed*, *Needs listening*, *Could not be improved safely*; for the export *Export correct*, *Export has warnings*, *Export does not meet the chosen settings*. There is no 0–100 score.
2. **Detected** – each area with its state.
3. **Plan** – what SMART intended to do.
4. **Done** – corrections really applied.
5. **Skipped** – what was left unchanged and why (your choice, not safe, not needed, rolled back).
6. **Verification** – the result of the check (see *Smart Verification*), round by round.
7. **Before / After** – measured values.
8. **Charts** – Spectrum Before / After / Reference (reference only when one was really used) plus Waveform, Dynamics, Stereo and Loudness, with loudness-matched A/B listening that the charts follow. When a report has no audio Before/After (project, pre-export check) it says so instead of drawing anything.
9. **Recommendation** – with **Accept / Reject** where something can be applied.

Technical details stay under *Technical details*; internal ids are never shown. The window works down to 420 px width.

**Analyze all vocals** (Effects → Smart Cleanup & Repair ▸, also the Assistant): Smart Vocal, Repair, Cleanup and Mastering Doctor for every vocal, **nothing is changed yet** – one report with a *Summary* page and a page per vocal. **Apply** makes all planned changes at once (one Ctrl+Z step); **Reject** changes nothing.

**Cleanup section** – before you click, the report lists what will be removed after *Accept* and after *Reject*: working copies in the cache (always recreatable) are deleted, visible files you did not take go to the **system trash**. Original files and everything the project uses are never removed.

## Smart Album Mastering

In **Album → Mastering** choose **Smart (automatic)**. The whole album is analyzed together (tone in six zones –
deep bass, bass, low-mids, mids, presence, air – plus dynamics), a common reference is found (the median of the
songs, outliers left out; or the **Reference Track** if one is set) and **every song gets its own chain**: the
light “Gentle” glue (or the style the Reference Track suggests) plus corrective EQ only in the zones where that song
clearly sticks out – more than 1.5 dB and more than the album's usual spread, through most of the song – and only by
half the difference (max ±2–2.5 dB). Compression changes only for a song far jumpier (a bit more glue) or already
squashed (less compression, less saturation) than the rest. Songs that already fit get no tone correction, a
bass-heavy *album* stays bass-heavy, a quiet intro stays quiet. Loudness is then matched by the chosen method and
profile (CD / Streaming / Apple / Loud / custom) with the true-peak ceiling, as before. Each song row shows what Smart
will do; the 20 s preview and A/B work per song; the originals are never changed. The report ends with a
plain-language album summary: how consistent the tone and loudness are (before → after), dynamics, which songs got
the most corrections, what was done to each song and its final LUFS / true peak / LRA, and what still stands out.

## Mastering Doctor

**Effects → Mastering Doctor…** (and *Check the songs* on the Album page) – one engine for both tabs:
**Analyze** → a readable report → **Apply fixes** → listen **Before / After** (same loudness) → **Accept** or **Undo**.

- **Album** – checks a finished song: tonal balance (bass, mud, harshness, air), sub-30 Hz rumble, dynamics (PLR, LRA),
  digital clipping, true peak, stereo (inverted channel, out-of-phase bass, mono compatibility, L/R balance), DC
  offset, loudness. Only real defects with a safe fix are corrected: DC, polarity, short clipped peaks, rumble (28 Hz,
  zero-phase), bass below 120 Hz to mono, balance (max 1.5 dB), gentle EQ cuts (max 2 dB, half of the excess). A tonal
  deviation must be outside a wide window of finished mixes **and** present in most of the song – one bright chorus is
  arrangement, not a defect. Strong bass, compression, saturation and wide stereo are character: at most an
  *info* line. Over-compression and poor mono compatibility are reported as warnings without automatic changes. A good
  song gets **“no changes”**. Fixes go into a copy in the cache (level-matched); the original file is never touched,
  the accepted copy is what gets normalized, and the choice is saved in the project.
- **Vocals** – the same diagnosis for a vocal recording; *After* is the vocal processed by Smart Vocal Processing.
- **Export** – the report after normalization ends with a Mastering Doctor quality check of every song.

## Charts (0.28)

**Show charts** in a SMART REPORT (Reference Compare / Smart match, Smart Vocal, Analyze all vocals, Cleanup & Repair, Smart Batch) opens one panel:

- **Spectrum** – the main view: 1/3-octave bands 20 Hz – 20 kHz on a logarithmic axis, Before / After / Reference, BASS / MID / HIGH areas, one shared dB scale. Curves are loudness-matched for viewing only (the export does not change). Every curve is measured the same way and averaged over the whole song. Notes under the chart say what it can and cannot tell – e.g. the reference is another song, so an identical curve is not a better master.
- **More views** (one at a time, click again to close): **Waveform** (Before and After lanes, peaks of every channel + RMS, red marks for samples at full scale), **Dynamics** (short-term loudness over time; LUFS, LRA, crest with *preserved / limited / changed*), **Stereo** (L/R correlation over time, width, mono-sum loss; a warning only when measured; hidden for mono material), **Loudness** (LUFS, true peak, LRA; the album export target shown separately as a setting).
- **Chart** next to Before / After listening (SMART REPORT, Smart Batch review bar, Album A/B): the same panel follows the player – *Listening to: Before · playing*, the heard version is highlighted, and a vertical line on Waveform / Dynamics / Stereo shows the real playback position. Spectrum and tables describe the whole file. In Smart Batch *All together* the chart is labelled as the mix you hear.

Charts use real measurements only, are computed once in the background (the first time a long file is measured the panel says so) and then read from the cache; audio files are never written. A legend switches curves on and off on every chart.

Known limitations (0.28): Smart Album mastering without a reference, Export check, Mastering Doctor and the Project report have no charts yet; the reference appears only in Spectrum and Loudness (it is another song with another length); the first measurement of a 6-minute song takes about 15–20 s; the decision engine is not yet connected to the existing SMART modules (planned for 0.29, Full Smart Automation).

## Three ways of working: MANUAL, SMART AUTO, SMART ASSISTED

Both tabs have a mode row. **MANUAL** is the default and works exactly as before – nothing runs automatically, all options stay visible. The SMART modes never force each other and never take the final decision away from you.

- **SMART AUTO** – analyses the material, decides within what you allowed, runs the planned steps, verifies the result, rolls back what made it worse and shows one report with Before / After. Nothing is applied before **Accept**; **Reject** leaves the project as it was. One Accept = one Ctrl+Z step.
- **SMART ASSISTED** – the same analysis, but first a **plan**: every proposed operation with its reason, value and risk, each one can be approved, changed or rejected. Only the approved operations run, then the same verification and report.

**Your choices always win** – in this order: your explicit choice, saved settings, then a SMART decision only where you left freedom. SMART never changes presets, per-track settings, offsets, the backing track, mute/solo, levels you locked (padlock), *Reject Smart*, the reference, the loudness target, export format / quality / metadata / cover, song order, gaps or crossfades.

### VOCALS
New files load **without a preset** (*No preset*, decoded only); choosing a preset masters the track with a message and progress in the bottom bar. Older projects keep their saved presets. SMART AUTO / ASSISTED for vocals use Smart Cleanup & Repair (and keep the preset's sound: level, sibilance and dynamics of the voice are verified to stay the same) plus the **lead / ad-libs balance**:

- Roles are recognised from the audio (envelope, coverage, phrase length; the file name is only a hint): *lead*, *second lead*, *double*, *ad-lib*, *backing*, *unclear*.
- Ad-libs and backing are lowered only (never raised) to ≥ 6 dB under the lead, together ≥ 3 dB under it, max 12 dB, always audible.
- **Doubles are never lowered by the ad-lib rule** – a double of the lead, of a second lead or of a chorus, and layers of a sung part (several tracks singing the same phrases) keep their proportion; in ASSISTED you may set another value yourself.
- A name that contradicts the audio (e.g. a *ref* / *chorus* / *hook* track that measures like backing) makes the role unclear – no automatic change. Locked tracks and tracks outside the chosen selection are only used as reference, never changed.
- **VOCALS → ALBUM** sends the mix to the Album tab.

### ALBUM
SMART AUTO / ASSISTED for one song (*Sample*) or the whole album: Mastering Doctor fixes + Reference Matching (if a reference is set) + loudness target check as one plan with a shared EQ budget (±2.5 dB per zone), album character kept (a song is corrected only where it is a real outlier). Full-song A/B. Export is never started automatically.

## Smart Verification

Every SMART module judges its own result the same way – *improved*, *no change*, *worse*, *not enough data*, *uncertain*, *problem that cannot be corrected safely*. More correction is never treated as better. A correction that made a measured problem worse or created a new one is rolled back and the safer version is kept (Mastering Doctor does not even offer it). At most **two rounds**: a second round runs only after a concrete rejection and only without the rolled-back corrections. The report lists every round: what was done, what the check showed, what was kept or rolled back. If the material was already fine the report says that SMART made no unnecessary changes.

## Supported formats

- **Input** – anything soundfile / FFmpeg decodes: WAV, FLAC, AIFF, OGG, MP3, M4A/AAC, … (lossy sources are flagged before export).
- **Album export** – WAV 16 bit / 44.1 kHz (CD) or 24 bit at the source rate (Hi-Res), MP3 320 kbps, MP4 (AAC 256 kbps, with cover), optional one-file album WAV + CUE.
- **Vocals** – merged vocals / vocals with the beat as WAV or MP3.

## Known limitations (1.2.0)

- Vocal effects: the 10 effects are checked with synthetic signals (tails, swell, no clicks, determinism); how they sound is up to your listening. An effect pasted into a clip is trimmed with the clip; a later silence over an effect tail mutes that tail (your edit).

- Vocal roles: recognition thresholds are checked on synthetic material; your listening decides. Chorus is recognised by name only (an unnamed layered chorus is treated as a double – never lowered either). The role question appears in SMART AUTO; SMART ASSISTED shows the roles in its plan.

- The quality of SMART results is only measured – your listening decides; nothing is claimed to *sound* better.
- Role recognition is checked on synthetic material and a few real projects; an unnamed chorus stack with weakly correlated layers can still be taken as backing (use ASSISTED to check, or lock it).
- Cancel stops the run between steps; a step already running in a worker finishes first (its result is discarded).
- An album song is decoded twice (analysis + render); one match / AUTO job needs about 1.5 GB for a 6-minute song, jobs are queued by free RAM.
- Export QC detects a cut-short file directly only for WAV; MP3 / MP4 only by length.
- No resume of an interrupted SMART run (it starts again; finished analyses come from the cache).

## Version history

- **1.2.1** – Effect **Preview** starts at once: the vocal with its other effects is taken from the cache (the file the mixer already plays) and only the previewed effect is applied, on its own region (same sound as after Apply); the preview no longer waits behind the project's renders.
- **1.2.0** – **Vocal Effects**. Ten non-destructive vocal effects – Echo / Delay, Reverb, Telephone / Radio, Distortion / Saturation, Tape echo, Reverse reverb, Lo-Fi, Pitch shifter, Doubler, Stutter / Glitch – on the whole vocal or on a timeline selection (one or more tracks / clips), from **Effects → Vocal effects** or the right-click menu. Each has its own parameter window (amount + its own settings) with Preview, Apply, Cancel and Reset; effects can be edited, switched off or removed later (by a stable id, any position) with full Undo / Redo, and are saved in the project. Echo, Reverb and Tape echo ring past the selection (e.g. echo on the last word of a rap line), Reverse reverb swells in before it; the preset's own reverb / echo is lowered there so it is not doubled. Coloured markers on the timeline show where the effects are. SMART never changes, removes or repeats your effects; Smart Cleanup keeps their tails; Mastering Doctor analyses what is heard. Automatic lowering by SMART AUTO is now limited to 12 dB **in total** per track (repeated runs do not stack; the report says when the safety limit was reached). Faster: projects reopen from the cache without re-mastering (stale edit files are pruned first, repair results are cached), edits are no longer recomputed when another track changes, up to 6 parallel render jobs (by CPU and free RAM).
- **1.1.0** – **Smart Vocal Role Assignment**. Every vocal track has a role chosen next to its preset (card list and a coloured pill on the timeline; the lane and its waveform take the role colour): Automatic, Lead vocal (several allowed), Second lead, Double, Ad-libs, Backing, Chorus (PL: Refren), Role uncertain. Roles are stored in the project per track (stable track id + audio fingerprint: survive reopening, renaming / moving the file, new tracks and app updates; a changed file asks for confirmation). The lead is recognised from the structure of the singing, not from how long a track plays; when SMART is not sure, SMART AUTO pauses before the balance and asks only about those tracks, then continues the same run. SMART ASSISTED, Smart Assistant ★ and the report use the same roles and say why nothing was lowered. Undo / Redo for every role change. Moved files can be pointed to from the missing-files dialog.
- **1.0.1** – **First stable release**. The tested 1.0.0-rc2 code, released as stable (numbered 1.0.1 so apt upgrades from the release candidates normally).
- **1.0.0-rc2** (release candidate 2) – **Final GUI pass**. ALBUM tab: compact track list (scrolls inside its card above 8 songs), click a song to hear it in A/B, smaller album chart, A/B listening moved under the chart (spectrum and meters fold out), and the right column is now **Album steps** – work mode on top, then five expandable steps in working order (Doctor, Reference, Mix mastering, Loudness normalization, Output) with one-line summaries. A/B is rebuilt whenever the song or the settings change, also while playing. The whole tab fits one screen without scrolling. New splash screen drawn in code: light or dark following the system theme, texts in Polish or English.
- **1.0.0-rc** (release candidate, development line 0.29) – **Full Smart Automation**. Three modes in VOCALS and ALBUM: MANUAL (unchanged), **SMART AUTO** (analyse → decide → run → verify → report, nothing applied before Accept) and **SMART ASSISTED** (a plan with reasons; you approve, change or reject each step). One automation core with a shared EQ budget for Doctor, Reference Matching and loudness; whole-album AUTO keeping the album's character; **lead / ad-libs balance** with doubles, chorus and sung layers protected; **Smart Verification** (one verdict for every module, rollback of what got worse, max two rounds, rounds shown in the report); **Smart Export QC** checks the real written files against your settings (rate, bit depth, codec, cut-short WAV, length, LUFS / true peak / LRA, clipping, silent holes, tags) with *Check again*; **one SMART REPORT standard** in nine sections without a 0–100 score, charts for Doctor, Export and Smart Album, readable at 420 px; **Smart Assistant ★** knows the vocal roles, presets, modes, album consistency and export state. VOCALS: new files load without a preset; preset choice masters with progress; padlock level lock. ALBUM: full-song A/B.
- **0.28.0** – **Smart Audio Intelligence**. **Charts in SMART REPORT**: Spectrum Before / After / Reference as the main view, plus Waveform, Dynamics, Stereo and Loudness views – real measurements, loudness-matched where it matters, honest notes; **Chart** next to Before / After listening (report, Smart Batch, Album A/B) that follows the player (heard version + real playback position). **Smart Intelligence Core** (one material profile per file with its own cache, one result model: detected / needs action / corrected / skipped / unsafe, confidence and severity) and a **decision engine** (material recognition, diagnosis from the existing analyzers, decisions with a shared EQ budget, preset character protected, "nothing to change" as a valid result) – the base for 0.29; the existing SMART modules keep their behaviour. Smart Reference Matching: the recommendation now says what still differs (tone, dynamics, stereo) and what you can do. Vocals: the preset of each track is shown and can be changed right on its timeline lane; preset changes can be undone / redone (a tile = one step).
- **0.27.0** – **Smart Reference Matching**. The Reference Track (Album) now understands how a song should sound: **Compare** (analysis only: tone in 6 zones, dynamics, stereo, loudness – loudness matched, significance and confidence of every difference, what cannot be compared) and **Smart match** (an individual, partial correction per song – gentle EQ, glue only for uneven material, careful stereo width; the chosen mastering style keeps the direction and character presets are protected; every correction is re-analyzed, softened or withdrawn if it does not help, and SMART says plainly when nothing needs changing). One **SMART REFERENCE REPORT** (reference, analysis, actions, result, recommendation, technical details on demand) with loudness-matched **Before / After** listening; Apply / Leave unchanged / Undo; the original and the reference are never modified and the reference is never exported; results are cached and invalidated by any change. The reference never imposes loudness – the export profile still sets the level. **Redo** (Ctrl+Shift+Z / Ctrl+Y, Edit → Redo). Fixes: MP3 / M4A analyzed at their real sample rate, Smart mastering progress in the bottom bar, A/B Play after Mastering Doctor, no double tone correction with Smart mastering, memory-aware matching queue.
- **0.26.0** – **Smart Studio Automation**. **Smart Vocal Cleanup & Smart Audio Repair** (Vocals): automatic, settings-free trimming of noise in silences and safe repair of clicks / short clipping, risky spots reported with times. **Smart Batch Processing**: many vocal files → per-file analysis (singing / speech / not a vocal) and preset choice, repair + cleanup, memory-aware queue, report. **Smart Export & Quality Check** (Album): technical check before export with safe profile corrections and verification of every generated file. **Smart Project Assistant** (★ in the header bar): project state, next step with one click, remembers finished work per file. **SMART REPORT**: one report standard for every Smart feature (score with shown calculation, found / done / result / recommendation, Accept / Reject, history). **Analyze all vocals → Apply** (one plan for every vocal, one undo step), **Cleanup** section in reports (working copies removed, unused results to the system trash, originals never touched), progress in the bottom bar. Stability: self-healing worker pool, memory-aware Batch queue, automatic cache pruning, NaN/Inf-safe loading, damaged projects load partially. Fix: song preview, row and chart for songs corrected by Mastering Doctor.
- **0.25.0** – **Smart Album Mastering**: the album is analyzed as a whole and every song gets its own mastering chain (corrective EQ only where it sticks out from the album, compression only when its dynamics are far off), Reference Track support, per-song notes, plain-language album report.
- **0.24.2** – breaths are much quieter: turned down before and again after the compressor (the compressor used to lift them almost to the singing level).
- **0.24.1** – performance: opening a project with 10–20 vocals no longer freezes the computer – pitch detection, loudness, de-esser, compressor and reverb work in small chunks (render peak about 0.4 GB instead of ~3 GB per track, same sound), and the number of parallel renders follows free RAM.
- **0.24.0** – **Mastering Doctor** (Effects menu + Album): analysis, report, safe one-click fixes in a copy, Before / After listening, Accept / Undo, quality check in the export report; Smart Vocal Processing turns down audible breaths between phrases (−9 dB). Fix: export always goes next to the original songs.
- **0.23.0** – Smart Vocal Processing: every vocal option (except MANUAL / Sample) analyzes the recording and adapts its chain automatically (low-cut, corrective EQ, de-esser, compressor, saturation, clip repair, peak guard) within safe limits – no new sliders; MANUAL and older projects work as before.
- **0.22.1** – compact Manual dialog: wide window, two columns of cards, one line per slider (name · slider · value), preview bar on top, Cancel / Apply in the header.
- **0.22.0** – Effects → Mastering → Manual… opens a dialog for the selected vocal: all manual sliders, ▶ preview of the selected part (or 10 s from the cursor), Apply; settings are per track and saved in the project.
- **0.21.4** – fix: Effects submenus no longer freeze the app; opening one closes the other, closing the menu closes both.
- **0.21.3** – Effects → Mastering ▸ submenu: every vocal style (same as the cards on the Vocal tab, current one ticked) and Level all.
- **0.21.2** – Effects → Scratches ▸ submenu (room for more effect groups).
- **0.21.1** – clearer Effects menu: Quick scratch, Scratch into the vocal, DJ booth – each with its own icon and a one-line description.
- **0.21.0** – the backing lane can be selected (alone or together with vocals) and edited: Silence, Cut / Delete (silence), Ctrl+Z; edits are saved in the project.
- **0.20.3** – fix: Move / Select tool buttons back on the timeline bar (in sync with Edit menu), so lanes can be selected and edited again.
- **0.20.2** – fix: scratch effects visible again in the Effects menu (section “Scratches” with icons).
- **0.20.1** – everything in the menu bar with icons (move / select tools in Edit); timeline bar keeps only lane size and zoom; header keeps Vocal / Album.
- **0.20.0** – standard menu bar (File: new, open, open recent, save, save as, quit; Edit: undo, cut, copy, paste, silence; Effects), Vocal / Album switcher next to Open, lane size under one icon with a new **Huge** size; transport buttons removed from the timeline bar (bottom transport stays).
- **0.16.1** – fix: Small / Medium / Large also work with “Selected larger” on (selected lane = size + 50 px, others = half).
- **0.16.0** – more natural scratches (minimum-jerk hand motion, platter inertia, speed-dependent anti-aliasing instead of harsh digital artefacts, darker and quieter slow moves, light vinyl noise only while the record moves, ±5 ms human timing); transport bar with rectangular buttons (to start, play / pause, stop, to end, loop of the selection); **New project** button (Ctrl+N).
- **0.15.1** – the window scales properly when not maximized (the toolbar scrolls and shows icons only in a narrower window); smaller option tiles; a click anywhere on a lane moves the playback cursor there, like in Audacity.
- **0.15.0** – taller timeline lanes like in Audacity: Small / Medium / Large (default Medium, 80 px), drag a lane's bottom edge to resize it, “Selected larger” mode, Ctrl+Shift+wheel; saved in the project.
- **0.14.2** – Delete removes the selection instead of silencing it: clips inside are deleted, touched clips are trimmed or split (the track itself gets silence); Cut works the same after copying; M silences; one Ctrl+Z undoes it.
- **0.14.1** – fix: dragging one of several selected clips (e.g. pasted choruses) moves all selected clips together again (grab a clip → the selected clips move, grab a track → the selected tracks move); preset scratches are much softer (no harsh top end, soft tone instead of 1 kHz, −6 dBFS).
- **0.14.0** – scratch genres and patterns: **RAP / HIP-HOP** library (boom bap baby, chirps, transformer, tear, flare, scribble, drop) on a 16th-note grid; beat grid detection (tempo, phase, “one”) so preset scratches land exactly on the nearest bar.
- **0.13.1** – right-click menu on the timeline (Cut, Copy, Paste, Silence, Scratch…, Delete clip / track); Ctrl+Z undoes adding a scratch preset track and deleting a track.
- **0.13.0** – scratch presets: ready synthesized sounds (“Aaah”, Stab, “Fresh”, 1 kHz tone, Kick) scratched in the beat's tempo and added as a new Sample track at the cursor – no vocal needed.
- **0.12.3** – fix: tracks with clips could stay empty after opening a project (two workers wrote the same temporary file); live listening has automatic headroom, so many vocals + the beat no longer clip (the whole mix is turned down evenly, the vocal / beat balance stays).
- **0.12.2** – fix: a pasted clip contains exactly what was heard in the copied selection, including earlier edits (pastes, scratches, silences) – it could come out empty before.
- **0.12.1** – fix: scratch, cut, copy and silence also work on pasted clips covered by the selection (since 0.12.0 they only changed the track underneath).
- **0.12.0** – timeline: pasted parts are **separate clips** on the lane – they move, trim and delete on their own (undoable, saved in the project); the app asks to save unsaved changes before closing.
- **0.11.1** – timeline: trim a clip by dragging its left / right edge (undoable, saved in the project), so you can paste right next to it.
- **0.11.0** – **Sample** track option (no processing – e.g. a piece of another song to scratch); scratches stay inside the selection and blend smoothly into the rest of the vocal; scratch sample can be the start or the whole selection.
- **0.10.1** – ⏮ Back to start button next to Play (toolbar and player bar) and the Home key.
- **0.10.0** – Vocals: **Scratch** – DJ scratches from the start of a selection, synced to the tempo detected from the backing track (Baby, Chirp, Transformer, Mix; 1–8 beats).
- **0.9.2** – the timeline toolbar is pinned at the top of the Vocals tab (always visible, like in Audacity); dragging a clip that is part of a multi-track selection moves all selected tracks together (one Ctrl+Z undoes it).
- **0.9.1** – timeline: select several tracks at once (drag across lanes) and cut / copy / paste / silence them as one block, keeping their exact arrangement; one Ctrl+Z undoes the block.
- **0.9.0** – faster: the timeline keeps its waveform layer and redraws only the playback cursor (about 200× less work while playing), the mixer is rebuilt once when several tracks finish together; Ctrl+Z works anywhere in the Vocals tab and also undoes the Volume, Reverb / echo and Offset sliders on the track cards; slider handles are straight bars again.
- **0.8.14** – sliders have bar-shaped handles (easier to grab); the mouse wheel over a slider or number field scrolls the page instead of changing the value.
- **0.8.13** – timeline: clips can be dragged anywhere on the lane (offset up to ±10 minutes instead of ±2 s).
- **0.8.12** – desktop entry without `TryExec`, so the Ubuntu dock (a snap that cannot see /usr/bin) lists the app again.
- **0.8.11** – the Open project button in the title bar uses an open-folder icon (it looked like Copy).
- **0.8.10** – the app icon is shown in the Ubuntu dock again (the light / dark icon switch now uses the icon name instead of a file path).
- **0.8.9** – timeline: horizontal scrollbar when zoomed in; the zoomed view follows the playback cursor.
- **0.8.8** – timeline: precise selection with the keyboard (Shift + arrows = end, Ctrl + Shift + arrows = start, Alt = 1 ms steps), start / end / length shown on the selection.
- **0.8.7** – timeline: **S** (solo) button for every lane; other lanes go quiet and their waveforms dim (listening only).
- **0.8.6** – timeline: Ctrl+Z / Undo also restores a moved clip, a volume knob change and the M (mute) button.
- **0.8.5** – timeline: **M** (mute) button for every lane next to the volume knob.
- **0.8.4** – timeline: volume knob for every lane (drag, middle-button drag up / down, wheel over the name, double-click = 0 dB), dB value under the name.
- **0.8.3** – timeline readable in light mode: darker waveforms and outlines, softer clip fill and selection.
- **0.8.2** – both tabs use the full window width (no more empty side margins); option tiles in one row and vocal tracks in up to three columns on wide screens.
- **0.8.1** – MP3 / M4A / OGG / Opus input; two merge buttons (**Merge vocals** / **Merge with beat**) with WAV or MP3 output; Space starts / stops playback anywhere in the window; up to 20 vocal tracks in the docs.
- **0.8.0** – Vocals: timeline **select, cut, copy, paste, silence and undo** (e.g. duplicate a chorus), timeline toolbar with play and zoom, vocal tracks in **two columns**; **merge dialog** – vocals only or with the beat, WAV 24 / WAV 16 / MP3 320–192; **Save / Open / Clear project** buttons in the title bar.
- **0.7.1** – Vocals: timeline waveforms at their real level (follow the volume slider and mute); **Level all** button.
- **0.7.0** – Vocals: **timeline** with waveform clips of the backing track and vocals – drag clips to shift them in time, seek, zoom and nudge with the arrow keys.
- **0.6.1** – Vocals: up to **20 tracks** (letters A–T); splash screen corners are transparent again with the Aurora theme.
- **0.6.0** – Vocals: **backing track** (instrumental) on top of the vocal tracks – listening only or in the merged
  file, with volume, offset and mute; **per-track offset** in milliseconds. Album: **reference track** with comparison
  and suggested correction, live **spectrum analyzer** in A/B, **B as streamed** (AAC / Opus / Vorbis / MP3 preview),
  **whole album in one file + CUE** with gaps or crossfade. **Save / open project** (`.pmaproj`).
- **0.5.4** – new dark-mode app icon in the series style: the app's own symbol on a deep navy tile, the same as the other apps of the series.
- **0.5.2** – new **Aurora** theme (menu → Theme): pastel glass in light mode, an aurora glow on deep navy in dark mode; unlike the other themes it follows the system light/dark setting by itself. Chart bars and A/B meters use its cyan → violet → pink gradient.
- **0.5.1** – Vocals: new **AUTO-TUNE** option – hard pitch correction to the nearest semitone (own TD-PSOLA engine,
  no extra libraries); the **MANUAL** tile moved to the end. New **Studio Pro (ergonomic)** theme. README in English only.
- **0.5.0** – Album: **mastering preview** – 20 s of the loudest part of a chosen track with the selected mastering and
  level, straight in A/B; **two meters side by side** (A and B, themed, heard version highlighted); changing the
  settings **stops an outdated A/B** with a hint (going back restores it); the button now reads **NORMALIZE**.
- **0.4.0** – Vocals: 5 new options (Pop, Acoustic, R&B / Soul, Speech, Lo-fi) and **MANUAL** with slider tiles,
  wider page; Album: **custom target level (MANUAL)** with a hint, **live LUFS readings in A/B** (momentary /
  short-term / integrated), short list labels with a description underneath (no truncated text), vocal file names on
  two lines. Also everything developed as 0.3.0 (never published on its own): **mix mastering** (Gentle, Warm,
  Modern, Punchy), **target-based peak ceiling** (−2 dBTP for CD and Loud), **album chart** (LUFS before/after, LRA),
  **loudness-matched A/B listening**, LRA and limiter cut in the report with a warning above 3 dB, the **Neon Studio,
  Hologram and Analog console themes**, the Album tab in **two equal columns**, robust seeking (debounced, with a
  stall watchdog), typographic minus in numbers, project link in About and in the package.
- **0.2.5** – licence: the app is now under the Freeware License (No Modifications), see `LICENSE` – free to use and
  share unchanged, no right to modify; no other changes.
- **0.2.4** – no app changes: source code in the repository's `src/` folder, the `.deb` on GitHub Releases (built
  automatically for every version tag); README: installing from Releases.
- **0.2.3** – mini terminal hidden at start-up, opens only after clicking its icon.
- **0.2.2** – "made by: JGu / Supported by Claude" on the splash screen and in About; correct plural forms
  (1 track / 2 tracks, and the Polish forms) and a decimal comma in the Polish version.
- **0.2.1** – the name **Linux Project Mastering Audio** everywhere (splash, window, menu, report); mini terminal showing
  the engine at work; a "Chorus" column in the album report.
- **0.2.0** – new layout: a **Vocals** tab (5 vocal mastering options with reverb/echo, volume and effect sliders, live
  listening with a meter, merge into one WAV) and an **Album** tab (normalization only: 4 targets, 3 matching methods).
- **0.1.1** – tray icon removed; closing during work asks for confirmation.
- **0.1.0** – first version.

---

made by: JGu · Supported by Claude
