# Stream Deck Macro — project context for Claude

## Who's building this

Electrical/instrumentation engineer, beginner in programming. This project is
explicitly a **learning exercise**: the goal is to learn Git, GitHub, and
Python along the way — not just to reach a finished result. Prioritize
teaching over speed.

## How to work on this project

- **Every decision that matters goes in BOTH places, always: this repo and
  ai-memory** (requested 2026-10-03). Not one or the other. The repo holds it
  where the code lives; ai-memory (project `stream-deck`, workspace `default`)
  holds it where a session that never opens the repo can still find it.
  - This rule exists because of a concrete failure: the ENC2/ENC3 pin
    assignment was decided, written only into a "RETOMAR AQUI" section of this
    file, and then deleted in a repo-trimming commit. It was gone. The same
    pattern bit us a second time the same day — a stale `NOTAS-DESIGN.md`
    claimed the case's encoder hole was an unconfirmed placeholder when
    `case_params.scad` had it caliper-confirmed, and that produced a wrong
    priority list for the user.
  - **Record the reasoning, not just the conclusion.** "Pinout closed" was
    written down; the actual pin map was not, so the decision could not be
    reconstructed from the note. A decision without its constraint is not
    recoverable.
  - **Before deleting or trimming anything from this file, check whether it is
    the only copy of a decision.** If it is, move it — don't drop it.
  - When a documented decision and the code disagree, say so and resolve it;
    never silently trust either one.

- Explain in 1-3 sentences what you're about to do and why, *before* doing it
  — especially for new Python concepts (classes, decorators, async, context
  managers, etc.). Explain the "why", not just the "how", without turning
  every reply into a lecture — follow the pace requested.
- **Never run git commands automatically or offer to.** The user runs
  `git init/add/commit/push` by hand, in the VS Code integrated terminal, as
  part of the learning process. When a git step is needed, describe what
  needs to happen conceptually and ask which command represents it; correct
  with an explanation if wrong, then wait for explicit confirmation before
  anything is actually run.
- **Never execute, build, delete, or modify anything without explicit
  permission.** Show paths/options and the next step, let the user decide.
- No praise on what the user writes or asks — be direct.
- Answers must be grounded in real sources (docs/API) — never invent library
  or API behavior.
- Don't assume automatic progression to the next step — the user signals when
  a topic is "under consideration" and resumes when ready.
- **Answer short. Always.** The user said plainly on 2026-10-12: "voce manda
  muito texto e eu nao leio tudo, quero sempre o resumo do resumo de tudo".
  Conclusion first, in one or two lines; tables instead of paragraphs; no
  preamble, no discarded alternatives, no long source lists unless asked.
  Offer the detail in one line rather than delivering it. A long answer is
  not more complete - it is less read. Short does not mean vague: exact
  numbers still required, just fewer words around them.
- **Talk to the user in Portuguese** (settled 2026-10-03). An earlier request
  from 2026-07-18 made this project double as English practice, with English
  mistakes corrected in a blockquote. That lapsed in practice months ago and
  the user has now confirmed Portuguese is what he wants — so don't switch to
  English and don't correct his English unless he asks again. This file and
  the code/comments stay in English.
- **Format action steps separately from explanation** (requested 2026-07-19):
  put the "why"/explanation as prose first, then a clear separator, then the
  actual steps to do as a bare numbered list — no explanation mixed into the
  steps themselves. Keep step items to just the action, nothing else.
- **Always give the entire file, never partial snippets/diffs** (requested
  2026-07-19) — when Python code changes, paste the full, current contents
  of the file being edited, not just the changed piece. Applies to all code
  files in this project from here on.
- **The repo is public and must contain only what the project needs** —
  no personal data, ever (requested 2026-09-01). Specifically: `config.json`
  is the user's own runtime data and stays gitignored; documentation
  screenshots must be rendered from a **neutral demo config** (see
  `show_main_demo.py` pattern — instantiate the window, swap `app.config`
  for sample values, then capture), never from the real one, which contains
  personal sound-file names and paths; `tests/obs_secrets.json` holds a real
  password and must never be committed (verified: it never has been). Check
  any new screenshot or example for personal content before committing it.
  - **`config.json` IS in the git history, and that is fine — do not rewrite
    history over it** (audited 2026-10-03). It was committed early on (added
    in `4f28dd7`, present in 11 commits, removed in `c2caded` when the
    gitignore rule landed). The committed content is a development test
    config: 917 bytes, no absolute paths, no username, and the only media
    reference is the placeholder `sounds/applause.mp3`. **Nothing personal is
    exposed.** A `filter-repo` purge would carry real risk for zero benefit —
    the last one is what destroyed the uncommitted v3.4.0 work.
- **The 3D case is a separate commercial product — keep it out of this
  repo** (requested 2026-09-01). Its STL/SCAD files were purged from the
  whole git history so they cannot be recovered from old commits. Never
  re-add case files, renders or design parameters here; they live outside
  the repo in the sibling folder `../case-3d-comercial/`. Point people to the
  marketplace listing instead.
- **No teaching for Arduino/C++ firmware code** (requested 2026-07-19) — the
  user does not want to learn Arduino/C++, only Git, GitHub, and Python (the
  original scope). For firmware work: just give the code and the steps, no
  concept explanations. Python still gets brief "why" context as before.

## Architecture (decided, closed)

### Hardware
- MCU: Arduino Pro Micro (ATmega32U4), **5V / 16MHz variant** (confirmed via
  crystal marking). No level shifter needed for the WS2812B LEDs — both run
  on 5V logic.
- 4x4 button matrix (16 positions = 15 buttons + 1 "2FX" key), 1N4148 diode
  per position for anti-ghosting. **Cathode toward the ROW, anode toward the
  COLUMN** — this corrects a long-standing error in this file, which said
  "cathode toward the column" until 2026-10-11.
  Derived from the firmware, not from a diagram: `scanMatrix()` sets the rows
  `OUTPUT` and drives the active one `LOW`, while the columns are
  `INPUT_PULLUP` and read `LOW` when pressed. So the column sits at 5 V and
  the row is pulled to 0 V, and current flows **column → switch → row**. A
  diode only conducts anode → cathode, so the anode has to be on the column
  side. Wired the way this file used to say, the diode would block that
  current and **no key would ever register**.
  This is the standard COL2ROW arrangement (driven rows, read columns).
  If diodes are already installed on the protoboard build, check one before
  trusting either text — the bench build may have been tested without diodes
  at all, since ghosting only shows up with 3+ simultaneous presses.
- 3 incremental rotary encoders (KY-040/EC11) with push-button; each click =
  real mute (not zero-volume) of its associated audio channel.
- Individually addressable WS2812B-family LEDs, 1 per key, single chain on 1
  data pin (D16/MOSI); ~330Ω resistor in series on data, ~1000µF capacitor
  near the first LED (skippable for small bench tests, needed on the real
  16-LED build); brightness capped in software (USB current budget).
- **LED colour order: `NEO_GRB`, settled on hardware 2026-10-12.** This file
  used to claim a bench test had confirmed `NEO_RGB` while the firmware used
  `NEO_GRB` — a contradiction that sat unresolved from 2026-10-03. Settled by
  asking the lit strip for solid red (`LED:MODE:SOLID:255,0,0`) and looking:
  it showed **red**, so the firmware was right and the note was the stale
  side. Red is the discriminating request — with the strip declared
  `NEO_GRB` the library transmits G,R,B = `0,255,0`, which RGB hardware would
  display as green. Blue is useless for this test: it is the last byte in
  both orders and looks identical either way. Re-verify per batch if the LED
  source changes.
- The original 100+ LED reel (WS2812B DC5V, confirmed via listing) did not
  light in testing (ruled out: wiring, continuity, resistor, pin, board
  health, timing frequency, color order — all checked). Root cause not yet
  confirmed, most likely a dead first LED in the chain. A bare spare LED
  wired the same way worked correctly, isolating the fault to the reel
  itself. Unresolved: either find a working segment further down the reel,
  or the reel needs replacing before the final 16-LED build.
- Pinout closed, 18/18 pins used, no spares. **The full map is below — it was
  asserted as "closed" for a long time without ever being written down, and
  the ENC2/ENC3 half was lost once in a repo cleanup. It is recorded here now
  because it is not recoverable from the firmware alone.**

#### Pin map (complete, closed)

The Pro Micro exposes 18 usable I/O pins. All 18 are allocated:

| pins | use | status |
| --- | --- | --- |
| `7, 8, 9, 10` | matrix — driven bus (OUTPUT, idle HIGH) | in firmware |
| `3, 4, 5, 6` | matrix — read bus (INPUT_PULLUP) | in firmware |
| `1, A3, A2` | ENC1 — CLK, DT, SW | verified on hardware |
| `0, A1, A0` | ENC2 — CLK, DT, SW | verified on hardware |
| `2, 15, 14` | ENC3 — CLK, DT, SW | verified on hardware |
| `16` | WS2812B data (D16/MOSI) | in firmware |

**The two matrix buses are listed by electrical role, not as "rows" and
"columns".** This table used to say `3-6` were the rows (OUTPUT) and `7-10`
the columns (INPUT_PULLUP), which is backwards from the firmware and was
corrected on 2026-10-12. On the real build the bare bus carrying the diode
cathodes landed on `7-10`, so those are the pins the firmware drives LOW;
`3-6` sit on the internal pull-ups and are read. Which axis of the pad each
bus physically selects was established by measurement — see `docs/WIRING.md`.

**The encoders are numbered top-to-bottom as they sit on the deck**, and the
pin map follows that order: ENC1 takes the topmost pins on both edges, ENC3
the lowest. Reassigned on 2026-10-12 once the wire colours were chosen (ENC1
was previously on `0`/`A0`/`A1`); nothing was given up, because `DT`/`SW` are
plain reads and the three `CLK` pins are interchangeable interrupt pins. Wire
colours and the ground bus are in `docs/WIRING.md`.

**Why the CLK pins land exactly there — this is forced, not a preference.**
On the ATmega32U4 only five pins can raise an external interrupt:
`0, 1, 2, 3, 7`. Of those, `3` and `7` are both matrix pins (one on each
bus). That leaves **exactly `0`, `1` and `2`** for three encoder clocks, and
an encoder's CLK must be interrupt-driven (polling loses steps at speed). So
the CLK assignment is forced; only which of the three goes to which encoder
is a free choice. DT and SW are plain reads, so they take the six remaining
free pins (`14, 15, A0, A1, A2, A3`) and the split between them is
arbitrary.

Consequence: there is no room for a fourth encoder, nor for any other
interrupt-driven peripheral. Adding one means giving something up.

**Verified on hardware 2026-10-12.** All three encoders wired, flashed
(12766 bytes, 44% of flash) and measured: each turns both ways in the correct
direction, each push toggles mute, and each emits **exactly one event per
detent**. Measurement method and the two defects found on the way are in the
"Encoder decoder" section below.

### Encoder decoder — why it is not a simple edge count

The obvious implementation (interrupt on CLK, read DT on the falling edge,
guard with a time filter) was written first and **failed on hardware**. Two
distinct defects, both measured on 2026-10-12:

1. **Direction inverted on all three.** Turning clockwise reported `CCW`.
   Expected, not a bug in itself: the A and B terminals were landed the same
   way round on all three encoders, and A/B are interchangeable. Fixed by
   inverting the sign mapping, not by resoldering.
2. **Roughly four events per detent, with spurious reversals.** ENC3 emitted
   two `CW` events in the middle of one continuous counter-clockwise turn.
   On a volume knob that means the sound jumping the wrong way at random,
   and the app would have been blamed.

The cause of (2) was the `5000 us` filter between accepted edges. A time
filter is the wrong tool here and fails in both directions at once: 5 ms is
longer than the gap between the two CLK edges of a single detent on a fast
turn, so it discards real steps, and it is shorter than contact bounce, so
bounce still gets through and lands with DT in an arbitrary state.

**The fix is structural, not a tuned constant.** `encTick()` now emits one
step per *complete* CLK cycle and only when both halves of that cycle agree
on the direction. The interrupt fires on CHANGE, so each detent is seen
twice; on a falling edge a high DT means one direction, on a rising edge the
same DT level means the opposite, because the edge itself carries a sign.
This rejects bounce by construction: chatter produces extra edges while DT
sits still, so a bounced edge computes the opposite direction to the real
one, the two halves disagree, and the step is discarded rather than counted.

A `1000 us` chatter filter remains, and **it cannot cost steps at any human
speed**: for it to swallow a needed edge, two consecutive CLK edges would
have to fall inside 1 ms, which means half a detent period under 1 ms, i.e.
over 500 detents per second — 25 revolutions per second on a 20-detent
encoder. Measured for comparison: a deliberately fast spin produced detents
30 ms apart, 30x the filter.

**Measured result after the fix** — read from the Windows audio API rather
than the serial link, so the whole chain from contact to volume is covered:
two clicks each way on each of the three encoders gave exactly +1,+1 and
-1,-1; a counted run of ten clicks gave exactly ten events, and another ten
in the other direction gave exactly ten. Ten pushes gave ten mute toggles,
no double-fires. One self-cancelling reversal (-1 then +1 within 60 ms)
appeared during unstructured fiddling but **never in a controlled run** —
consistent with the knob rocking across a detent boundary by hand, not with
a decoding error, and net zero either way.

**How to measure this again without the serial port.** The app holds the
port, so closing it changes what is under test. Instead poll
`AudioUtilities.GetSpeakers().EndpointVolume` and log every change: each
encoder click is exactly `VOLUME_STEP` (0.05), so the step count is
arithmetic. Start the volume low — a reading clamped at 100% hides a surplus,
which is the one thing worth detecting. Note that Windows' own volume OSD
does **not** appear for changes made through the audio API, only for its own
volume keys, so there is nothing on screen to read; and Windows' own keys
move in 2% steps, which is how to tell them apart from pad events in the log.

### Case / component decisions (from a separate conversation, folded in 2026-07-21)
- **Switches**: Outemu, cheapest available, plate-mount (clip into 14mm
  square holes). Deliberately **not transparent** — lighting comes only from
  the LED strip/case diffusion, not through the switch itself.
- **Encoders**: EC11 with a **threaded bushing + nut** (not the bare/glue-mount
  kind) — this is the confirmed purchased variant. Because of this, the case
  Lid uses a simple **square anti-rotation recess**, not the earlier printed
  collar + retainer-clip mechanism (that approach is abandoned).
- **Keycaps**: DSA profile, PBT, bought in **both gray and white** (50pcs
  each). Whether this is intentional (e.g. a distinct color for the 2FX
  layer) or an accidental duplicate order is **unresolved** — don't assume
  either way, ask before designing around it.
- **Case screws**: M3 self-tapping, driven directly into printed pilot holes
  — no nuts or heat-set inserts anywhere except the encoders (which use their
  own nut for retention).
- **LED reconfirmed as WS2812B** (addressable), explicitly **not** a cheaper
  analog RGB strip — needed for the rainbow/per-LED effect, which an analog
  strip can't physically do. (This reverses an earlier cost-driven
  recommendation toward analog, from before the rainbow requirement came up.)

### Purchases / BOM (AliExpress, confirmed 2026-07-21)
Total paid: R$381,23 (coin/loyalty discount excluded from that figure).

| Item | Pack size | Qty bought |
|---|---|---|
| 1N4148 diodes | 100/pack | 2 packs (200 total) |
| Copper wire kit | 5×10m rolls | 1 kit (50m total) |
| EC11 rotary encoder (bushing+nut) | 5/pack | 2 packs (10 total) |
| Outemu switch, Brown | 70/pack | 1 pack |
| Keycap DSA, Gray | 50/pack | 1 pack |
| Keycap DSA, White | 50/pack | 1 pack |
| WS2812B LED strip | 2m / 120 LEDs | 1 |
| Arduino Pro Micro (USB-C) | 1/unit | 4 |

**User bought deliberately more than needed, for spares on future projects —
don't treat the surplus (diode count, encoder count, 4 Pro Micros, etc.) as a
mistake or suggest reducing it.**

### Firmware source (2026-07-22)
**`firmware/stream_deck_macro.ino` now exists and is git-tracked.** Until
this point every firmware version only ever lived pasted into the Arduino
IDE's own sketch, never saved into the repo — a real gap, since it meant
firmware had no version history unlike `app.py`/the case files. This file
holds the last version the user confirmed uploaded and working (matrix +
encoder debounce, `LED:MODE:SOLID/BREATHE/RAINBOWWAVE/COLORCYCLE` serial
commands). **Keep this file in sync going forward** — when firmware changes
get made (in the Arduino IDE, per this project's rule of never touching
Arduino/C++ teaching but still giving full-file code), also update this
saved copy so it doesn't drift out of sync with what's actually on the
board again.

### Disconnect indicator (2026-08-08)
LEDs go solid red when the app isn't running/connected — a heartbeat/watchdog,
not DTR. First attempt checked `if (Serial)` directly, relying on Windows'
USB-CDC driver propagating DTR-low on a clean `pyserial` close — **unreliable
in practice**, didn't fire on Quit. Replaced with: `app.py` sends `"PING\n"`
once a second (`heartbeat_timer`, decoupled from anything else); firmware
tracks `lastHostContact` (updated by *any* line received, not just PING) and
treats no contact for `HOST_TIMEOUT_MS` (3000ms) as disconnected. Catches
crashes/hangs too, not just clean closes. **Lesson learned the hard way**:
an Arduino upload with no visible error banner is *not* proof it succeeded —
this board's `avr109` bootloader upload is flaky and silently-failed once
mid-session, leaving stale firmware running while debugging why the "fix"
wasn't taking effect. Always wait for the explicit "Done uploading." toast,
not just the absence of a red error.

### Performance pass (2026-08-08)
App was burning ~14% of one CPU core even sitting idle, traced to
`AnimatedBorder.paintEvent`: it drew the rainbow border as 150 separate line
segments at 20fps, every frame, in Python — even in solid-color mode where
every segment was the same color. Fixed by drawing the border as one
`QPainterPath` (cached, rebuilt only on resize) stroked with Qt's native
`QConicalGradient` for the rainbow case, instead of manually computing 150
`colorsys.hsv_to_rgb` calls per frame. Also split the animation off the 50ms
input-polling timer into its own 100ms timer that skips entirely when
`window.isVisible()` is false — idle-in-tray CPU dropped to ~0.5%. Measured
before/after on the actual packaged exe, not just source.

### Custom icon (2026-08-08)
`assets/icon.ico` / `icon.png` — a keycap with a lightning bolt, generated
programmatically via `tools/make_icon.py` (Pillow, not hand-drawn) so the
design can be regenerated/tweaked by re-running the script. Wired into the
window title bar, the system tray icon, and the exe itself (PyInstaller
`--icon`). Bundled read-only assets need `sys._MEIPASS` at runtime, NOT
`dirname(sys.executable)` like `config.json` — see `bundled_resource_dir()`
vs `resource_base_dir()` in `app.py`, they resolve differently on purpose.

### Installer (2026-08-08)
Switched packaging from PyInstaller `--onefile` to `--onedir` — onefile
self-extracts to a temp folder on *every* launch, which is both slower and a
known Windows Defender false-positive trigger for PyInstaller apps
specifically. Wrapped the onedir output in a proper installer built with
**Inno Setup** (`installer/setup.iss`), installed via `winget install
JRSoftware.InnoSetup`. Installer targets `{localappdata}\Programs\...`
(`PrivilegesRequired=lowest`) — **no admin/UAC prompt**, since it's a
per-user install. Creates a Start Menu shortcut + uninstaller; desktop
shortcut is an opt-in checkbox. Compile with:
`"E:\Inno Setup\ISCC.exe" installer\setup.iss`
— output lands in `dist_installer/` (gitignored, ~51MB, distribute via
GitHub Releases, not committed to the repo).

This forced a real fix, not just a packaging change: **`config.json` can no
longer live next to the exe** (an installed app's own folder isn't
guaranteed writable). It now lives in `%APPDATA%\NeoCraft Macro
Desk\config.json` always when frozen (`user_data_dir()` in `app.py`) — dev
runs from source still use the repo-root `config.json` as before. Verified
end-to-end: silent install (`/VERYSILENT`), launch from the installed path,
silent uninstall (confirms the install folder is removed but `%APPDATA%`
config survives), reinstall (confirms real config reloads correctly).

### User manual (2026-08-08)
`docs/MANUAL.md` (source of truth, viewable on GitHub) + `docs/MANUAL.pdf`
(generated). Three parts: what it does, how to install, how to use each
function — screenshots in `docs/images/` captured from the running app via
`tools/screenshot.ps1` (native window-rect capture, not the AI screenshot
tool — that one doesn't save files to disk). PDF built via
`tools/build_manual_pdf.py` (markdown → HTML with images inlined as base64
→ headless Edge print-to-pdf; needs `--headless=new` specifically, the
older `--headless` flag ignores `--no-pdf-header-footer` and leaves
timestamp/URL header-footer junk on every page). Build-time tools
(`pillow`, `markdown`, `pymupdf`) are in `tools/requirements-tools.txt`,
deliberately kept out of the real `requirements.txt` since they're not
`app.py` runtime dependencies. **Regenerate screenshots + PDF whenever the
UI changes** — same staleness risk as the firmware file, don't let this one
drift either.

### Language selection — English/Português (2026-08-08, v2.0.0)
Hand-rolled dict-based i18n (`TR` dict + `tr(key, **kwargs)` in `app.py`),
not Qt's `.ts`/`.qm` Linguist workflow — the UI text is small and static
enough that a lookup table is simpler to maintain than a separate
translation-file toolchain. `config["settings"]["language"]` is `"en"` or
`"pt"`, default `"pt"` (existing users get Portuguese by default, matching
what a few labels — the 2FX timeout, the encoder mode dropdown — already
hardcoded before this). Switch it via Settings (click the `2FX` button in
the app window) → Language dropdown.

**How live-switching works without an app restart**: every dialog
(`ConfigDialog`, `SettingsDialog`, `ColorSettingsDialog`,
`EncoderConfigDialog`) is torn down and rebuilt from scratch each time it's
opened, so it reads `tr()` fresh and picks up a language change
automatically. Only 3 widgets are built once at startup and therefore need
an explicit push after a language change: the "Color Settings" button and
the tray menu's Open/Quit actions — see `refresh_static_ui()`, called from
`on_settings_clicked()` right after saving.

**Real refactor forced by this, not just a text swap**: combo boxes that
used to read `.currentText()` directly as the stored/logic value (action
type: `keyboard`/`macro`/`obs_scene`/`sound`/`empty`; LED pattern;
encoder mode) would have broken the moment their *displayed* text became
translatable. All of them now use `addItem(display, value)` +
`.currentData()` for the stored value, decoupled from what's shown —
`layer_box` already did this before, the pattern's just applied
consistently now. Button grid labels (`BTN0`, `2FX`, `ENC1`) and the brand
name are deliberately **not** translated — they're short device-reference
codes, not sentences.

**Not translated (accepted gap, not an oversight)**: `QDialogButtonBox`'s
OK/Cancel buttons stay in Qt's default English — translating them needs a
`QTranslator` with Qt's own bundled locale files, which isn't confirmed to
survive PyInstaller packaging; not worth the risk for two words on every
dialog. The installer wizard itself also offers a language choice now
(`[Languages]` in `installer/setup.iss` — English + `BrazilianPortuguese.isl`,
bundled with Inno Setup), but the one "Create a desktop shortcut" task
description inside it is still English-only (Inno Setup's `[Tasks]`
descriptions aren't auto-translated by `MessagesFile`).

**Verification**: GUI click-through wasn't reliably possible this session
(computer-use access kept getting stuck attributing clicks to a read-tier
browser that was visually behind the app window — an environment quirk,
not an app bug). Verified instead via a headless smoke test that imports
`app.py` with `QApplication.exec` monkeypatched to a no-op, instantiates
every dialog under both `language` values, and asserts every label/item
text — stronger coverage than a manual click-through since it touches every
string, not just what's convenient to click. Script isn't checked in
(one-off, lives in the session's scratch dir) — rewrite it if this needs
re-verifying later, the pattern is straightforward.

Version bumped to **2.0.0** (`installer/setup.iss`) for this release —
same `AppId`, so the installer upgrades an existing install in place
rather than creating a duplicate entry.

### Bottom button row split into 3 (2026-08-08, v2.1.0)
Was one "Color Settings" button; now `color_settings_button` /
`settings_button` / `help_button` side by side in a `QHBoxLayout`
(`bottom_row`). `APP_VERSION` constant added to `app.py` (currently
`"2.1.0"`) — **kept in sync with `MyAppVersion` in `installer/setup.iss`
by hand, not read from there automatically**; bump both together.

- **Settings** now opens `SettingsDialog` directly (2FX timeout + language)
  — same dialog as before, just reachable from an obvious button instead of
  the undiscoverable "click the 2FX tile in the app window" shortcut that
  used to live at `on_button_clicked(15)`. That special-case was removed;
  clicking the 2FX tile is now a genuine no-op (it was never a mappable
  button — no layer/action exists for it — the settings shortcut there was
  always a workaround, not a real feature).
- **Help** opens a new `HelpDialog`: app name, `APP_VERSION`, and two
  clickable links (`QLabel` with HTML `<a href>` + `setOpenExternalLinks
  (True)`, no `QDesktopServices` needed) — one to the manual on GitHub
  (`MANUAL_URLS[language]`, see next section), one to the repo itself
  (`REPO_URL`). Constants near `APP_NAME`, assume the `master` branch.
- `refresh_static_ui()` extended to also push new text into
  `settings_button`/`help_button` on a language change, alongside the
  existing `color_settings_button`/tray actions.

Verified the same way as the language feature — headless smoke test
(dialogs instantiated directly, `QApplication.exec` stubbed out), not a
live click-through; same Opera-frontmost environment quirk blocked
computer-use all session (this time the user was actively watching a
Twitch stream in it, so forcing focus away would've been actively
disruptive, not just inconvenient — didn't attempt it).

### Portuguese manual + language-aware Help link (2026-08-08, v2.1.1)
`docs/MANUAL_PT.md` / `MANUAL_PT.pdf` — full Portuguese translation of the
manual, terminology matched to the app's own `TR` dict (Camada, Tipo de
ação, Configurações de Cor, etc.), not translated loosely. `HelpDialog`'s
manual link now picks the right one for the current UI language:
`MANUAL_URLS = {"en": .../MANUAL.md, "pt": .../MANUAL_PT.md}` replaced the
old single `MANUAL_URL` constant.

`tools/build_manual_pdf.py` generalized to take a source filename
(`python tools/build_manual_pdf.py MANUAL_PT.md`) instead of being
hardcoded to `MANUAL.md` — with no args it builds both
(`DEFAULT_SOURCES = ["MANUAL.md", "MANUAL_PT.md"]`). Same
markdown-with-inlined-images → headless-Edge-print-to-pdf pipeline as
before, just parameterized.

**Git note**: this round is the one exception to "never run git
automatically" in this file — the user explicitly said "commit everything"
and was asked directly whether that meant deviating from the standing
guided-steps workflow for this one request; they confirmed yes. Treat this
as a one-time authorization for this round, not a standing change — default
back to guided steps (describe what needs to happen, hand over the exact
commands, let the user run them) next time unless told otherwise again.

### COM port auto-detection (2026-08-08, v2.2.0 — SUPERSEDED by v3.0.0 below)
`PORT = "COM5"` was a hardcoded constant — if the board ever enumerated on
a different COM number (any different USB port/hub, a driver reinstall,
another PC), the app didn't just show a wrong "disconnected" indicator, it
genuinely couldn't talk to the pad at all. First fix: match the board's
**USB VID:PID** (`VID:PID=1B4F:9206`, SparkFun's registered vendor ID for
this Pro Micro variant — confirmed via `serial.tools.list_ports.comports()`
on the real board, not guessed) instead of a fixed port number.

**This alone had a real gap, caught by the user**: VID:PID identifies the
board *model*, not a specific unit — if a second Pro Micro (of the same
kind) is plugged in at the same time, matching by VID:PID alone can't tell
them apart and may grab the wrong one. `find_pad_port()`/`connect_serial()`
from this v2.2.0 pass no longer exist — replaced by the probing state
machine below. Kept this entry so the "why not just VID:PID" reasoning
isn't lost, but don't reference `find_pad_port()` — it's gone.

### Device identity handshake (2026-08-08, v3.0.0)
Full fix for the multi-board gap above: the firmware now answers an
identity query, and the app only trusts a connection once that's
confirmed — matches the standard pattern for this exact problem (verified
against pyserial's own docs/community guidance before implementing, not
assumed).

**Firmware** (`firmware/stream_deck_macro.ino`): `#define DEVICE_ID
"ID:NEOCRAFT_MACRO_DESK:v1"` — on receiving the line `ID?`, replies
`Serial.println(DEVICE_ID)`. The `:v1` suffix is a protocol-version tag,
separate from `APP_VERSION` — bump it only if the identity/handshake
scheme itself changes shape later, not on every app release.

**App** (`app.py`): connecting is now a 3-state machine, not one `open()`
call — `connection_state` is `"disconnected"` / `"probing"` / `"connected"`.
- `find_candidate_ports()` — same VID:PID scan as before, but returns
  **all** matches now, not just the first.
- `start_probe_cycle()` / `try_next_candidate()` — pop one candidate,
  open it, send `DEVICE_ID_QUERY` (`b"ID?\n"`), set `probe_deadline = now +
  IDENTIFY_TIMEOUT_S` (3.0s), state → `"probing"`. On timeout with no
  matching response, close that port and try the next candidate; when the
  candidate list is exhausted, back to `"disconnected"` (the normal
  `RECONNECT_INTERVAL_S`-gated retry in `poll_serial` re-scans from
  scratch next cycle, so a board plugged in later, or one that changes
  port, still gets found).
- `confirm_connected(port)` — called the moment a line starting with
  `DEVICE_ID_RESPONSE_PREFIX` arrives while `"probing"`. State →
  `"connected"`, calls `on_serial_connected()` **immediately** — no more
  blind `QTimer.singleShot(2000, ...)` delay guessing when the board's
  done resetting; the handshake response IS the proof it's alive and
  processing commands correctly.
- `send_led_command()` and `send_heartbeat()` are both gated on
  `connection_state == "connected"` now, not just "the port is open" —
  deliberate: never send our commands to a candidate that hasn't been
  identity-confirmed yet, since it might genuinely be a different project
  on a different board.

**Verified end-to-end, not just "uploaded without error"**: this session's
own established lesson (uploads to this board are flaky, silence isn't
proof) applied again — the first several upload attempts failed with the
usual `butterfly_recv`/`initialization failed` errors, and even after one
attempt showed no error, no explicit "Done uploading" toast was ever
caught on screen. Instead of trusting that, verified functionally: ran
`app.py` from source and confirmed the actual log sequence `Probing COM5
for device identity...` → `Connected to COM5` — the second line only ever
prints from `confirm_connected()`, which only runs after a real firmware
response matched, so this is proof the new firmware genuinely made it onto
the board. Repeated the same proof-by-function-not-by-toast for the
packaged exe too: after installing and launching v3.0.0, confirmed a
second process gets `PermissionError: Access is denied` trying to open
COM5 — the port is held, meaning the packaged build's handshake logic
also actually connected.

**Not yet built** (mentioned to the user as future scope, not started):
if it's ever needed, `p.serial_number` from `list_ports.comports()` was
checked on the real board and found to be `9&AD4A0DA&0&4` — this is a
**Windows-synthesized ID based on physical USB port position**, not a
genuine per-device factory serial (this Pro Micro variant doesn't have
one). It changes if the same board moves to a different USB port, and
could collide across different boards plugged into the same port at
different times — don't use it as a persistent per-device identifier, the
identity handshake above is the correct mechanism for that.

### Single-instance guard (2026-08-09, v3.1.0)
**Real bug, reported by the user and reproduced**: after a reboot, the user
found the app showing an old config — turned out to be a stale, long-running
instance holding an outdated in-memory copy of `config.json` (the app only
reads the file once, at startup — it never watches for external changes).
Root cause traced to something already half-documented in this file: the
"two duplicate python.exe processes" quirk from dev-mode `python app.py`
launches. Fix: a Windows named mutex (`NeoCraftMacroDesk_SingleInstance`)
at the very top of `app.py`, before any other import — a second launch
gets `MessageBoxW`'d and exits immediately via `sys.exit(0)`, before ever
touching the serial port or `config.json`.

**Implementation gotcha, worth remembering**: `ctypes.windll.kernel32.
GetLastError()` is NOT reliable for reading a Win32 call's error code —
ctypes' own internal argument marshaling can issue further Win32 calls
between your function call and reading the error, clobbering it. Confirmed
this the hard way (first version silently failed to detect the conflict).
Correct pattern: `_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)`,
then `ctypes.get_last_error()` (not the raw `GetLastError()` API call) —
this is documented ctypes behavior, not a workaround.

**A second, purely investigative false alarm along the way, worth
remembering so it isn't repeated**: after the fix, testing looked like it
had failed — two processes, both reporting a window titled "NeoCraft Macro
Desk" via `Get-Process`. It hadn't failed. `MessageBoxW`'s caption was set
to the same string (`"NeoCraft Macro Desk"`) as the real app window's
title — **`Get-Process`'s `MainWindowTitle` can't tell a modal dialog from
the real app window if they share the same caption text.** Resolved by
comparing actual window dimensions via `GetWindowRect` (P/Invoke) — the
real window is 576×599 (matches `window.resize(560, 560)` plus chrome),
the dialog is 426×192. Don't trust title-only window identification again
without checking size/class too.

### "Minha config sumiu" — causa real: a grade nunca mostrou a config (2026-09-01, v3.2.0)
Reported twice. **My first diagnosis was wrong** and should not be repeated:
I blamed a stale second instance holding an outdated in-memory config, shipped
a single-instance mutex (v3.1.0), and told the user it was fixed. It wasn't the
cause — the report came back identical.

**Actual cause**: the 4x4 grid rendered `label = "2FX" if idx == 15 else
f"BTN{idx}"` — a hardcoded generic label. **A fully-configured pad looked
byte-for-byte identical to an empty one.** The only way to see any mapping was
to open each button's dialog one at a time. So "o programa subiu limpo sem
nada" was an accurate description of what the UI showed, while the config was
loading perfectly the whole time.

**Verified before changing anything** (all of this was true and still the user
was right): config.json intact with 8 buttons at the correct `%APPDATA%` path,
readable AND writable, no crash in the Windows event log, installed exe was the
current build, only one config.json on the whole machine, pad connected fine
(it had moved COM5 -> COM8; the VID:PID auto-detect handled it).

**Fixes shipped:**
- `button_label()` / `action_summary()` / `is_configured()` — each key now shows
  its assigned action (`BTN0 / Ctrl+C / 2FX>applause.mp3`), and assigned keys
  render green. Refreshed at startup, after every save, and on language change.
- **`app.log` next to config.json.** The app is a `--windowed` build, so every
  `print()` was discarded — which is why each past field problem needed a
  rebuild with temporary instrumentation just to see anything. The log answered
  this one in a single run. Keep it; do not go back to print-only.
- `save_config()` is now atomic (temp file + `os.fsync` + `os.replace`). The old
  `open(path, "w")` truncated the real file *before* writing, so any crash mid-
  save left an empty/half-written config and destroyed every mapping.
- `load_config()` never silently falls back to defaults over an existing file:
  a damaged config is renamed `.corrompido-<timestamp>` and reported, instead of
  being overwritten once the user reconfigures. Save failures now raise a
  message box too — a silent failed save is invisible data loss.

**Lesson worth keeping**: when the user says data is missing, confirm *what they
are actually looking at* before theorizing about storage. The file was never the
problem; the display was.

### Brilho próprio do indicador 2FX (2026-09-01, v3.3.0)
New slider in Settings: **"Brilho do indicador 2FX" / "2FX indicator
brightness"** (`config["settings"]["fx2_brightness"]`, range 10-150, same
scale as the Color Settings brightness slider).

**No firmware change** — deliberately reused the existing `LED:BRIGHTNESS:`
command the firmware already handles, rather than adding a new one. Uploads
to this board are flaky enough (see the V3.0 handshake notes) that avoiding
a reflash is worth real design effort.

`set_2fx_override()` now sends brightness *before* the mode command, both on
arm and disarm. The order matters: Adafruit_NeoPixel's `setBrightness()`
rescales the pixel buffer that's already loaded, so changing brightness
after a colour has been written re-scales existing values and loses
precision. Setting it first means the following command writes fresh pixels
at the new brightness. Disarm restores `led_brightness` and then re-applies
the idle pattern.

Default is `led_brightness` (not a fixed number), via
`setdefault("fx2_brightness", config["settings"]["led_brightness"])` — the
2FX indicator previously just inherited the normal brightness, so an
existing config looks *exactly* the same until the user actually moves the
new slider. No surprise visual change on upgrade.

**Screenshots regenerated without computer-use** (that MCP server dropped
mid-session): the dialogs were instantiated standalone from a script that
imports `app.py` with `QApplication.exec` stubbed out, then captured with
Win32 `GetWindowRect` + `CopyFromScreen` from PowerShell. Worth remembering —
manual screenshots do NOT depend on the screenshot MCP being available.
Gotcha hit along the way: passing an accented window title (`Configurações`)
through bash to PowerShell mangles the encoding and the match fails; match on
an accent-free fragment (`onfigura`) instead.

### v4.0.0 (2026-10-03) — autostart rebuilt + silent-failure hardening

Rebuilds what v3.4.0 had and lost, and fixes the class of bug that made the
loss so hard to see in the first place.

**Start with Windows** (`autostart_supported` / `is_autostart_enabled` /
`set_autostart`, checkbox in the Settings dialog):
- Per-user `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`, value name =
  `APP_NAME`, value = the quoted `sys.executable`. No admin, no UAC, no
  scheduled task.
- **The checkbox reads the real registry, never a mirror in `config.json`** —
  it can't claim "on" while Windows disagrees. This matters: the user spent
  two reboots believing autostart was active.
- Gated on `sys.frozen`. Running from source the box is disabled, because
  registering `python.exe` would launch a bare interpreter at boot and would
  break as soon as the tree moved.
- **`set_autostart()` reads the value back after writing** and returns an
  error if it doesn't match. A write that silently doesn't take is exactly
  the failure mode this release exists to eliminate.
- Applied only when it actually changed, so OK doesn't rewrite the Run key
  every time. Failures surface via `warn_user`, not a swallowed exception.

**Silent-failure hardening:**
- `log()` no longer ends in a bare `except: pass`. A failure is recorded in
  `_log_error` and the line still goes to `FALLBACK_LOG_PATH` (the temp dir),
  so a diagnostic line is never lost entirely.
- `check_data_dir_writable()` writes and deletes a probe file in the data
  directory **at every startup**, proving the folder really accepts writes
  instead of finding out when a save quietly does nothing.
- `report_startup_problems()` runs once after the window exists and tells the
  user outright if settings will not persist.
- Startup now logs the autostart state, so the log alone answers "was it
  supposed to start with Windows?".

**Why this release is 4.0.0 and not 3.4.1:** 3.4.0 was built, ran, and was
lost before being committed (see "Open items"). Reusing the number would make
the log ambiguous about which build produced a line.

### v4.1.0 (2026-10-03) — silent boot into the tray

Requested right after v4.0.0 shipped: starting with Windows should bring up a
tray icon only, with no window.

- A `--tray` flag on the command line, nothing stored in `config.json`. The
  Run key launches `"<exe>" --tray`; the Start Menu and desktop shortcuts have
  no flag and behave exactly as before. **The distinction is the command line,
  not a setting, so the two cases cannot drift out of sync** — there is no
  stored "start minimized" value that could disagree with reality.
- Skipping `window.show()` is safe because `setQuitOnLastWindowClosed(False)`
  was already set and the tray icon is live by then: the app keeps running
  with nothing on screen, and clicking the tray icon opens the window.
- `sync_autostart_command()` repairs an existing Run entry whose command no
  longer matches what this version writes — an entry made before `--tray`
  existed, or one pointing at an older install path. Without it the user would
  have to uncheck and recheck the box, and nothing in the UI would ever say so.
  Verified live: an entry written by hand without the flag was upgraded
  automatically on the next launch.
- Startup now logs `estado da inicialização automática: ligada/desligada`
  *before* the repair runs, so a run that fixed the key doesn't print two
  identical-looking lines.

Verified on the installed build, both paths: launched with `--tray` the
process has `MainWindowHandle=0` (no window); launched normally the window is
visible with the right title. Both connect to the pad.

### v4.2.0 (2026-10-06) — the `--tray` flag alone was not enough

v4.1.0 decided tray-vs-window purely from `--tray` on the command line. On the
first real boot after it shipped, **the app came up with a window anyway**.

What the evidence showed, and it ruled out the obvious suspects:
- The Run key was correct: `"<exe>" --tray`, verified byte for byte.
- The Startup folder was empty; no scheduled task existed; the Run entry was
  not disabled in StartupApproved.
- The surviving process had been started by **explorer.exe at boot + 41 s**
  with **no flag at all**, and only one process existed.
- That process never wrote a startup line to `app.log` — yet relaunching the
  same binary by hand logged normally, so logging itself was fine.

Windows restores apps that were running at shutdown, reusing their *previous*
command line. An app that lives permanently in the tray is therefore always a
candidate to be relaunched at logon with a stale command line, at which point
the flag silently stops meaning anything. **The root cause of that specific
boot was never fully established** — the missing log line is still
unexplained — so the fix deliberately does not depend on knowing it.

`should_start_in_tray()` now uses two independent signals:
1. `--tray` present → tray. Explicit, and still what the Run key writes.
2. Otherwise, if autostart is enabled **and** the process started within
   `LOGON_WINDOW_S` (120 s) of boot → tray. Uptime comes from
   `GetTickCount64()` via ctypes: stdlib, no dependency, immune to clock
   changes.

The cost is that opening the app by hand in the first two minutes after
booting also goes to the tray. That is the accepted trade: **the reason is
always written to the log** (`motivo: flag --tray` or `motivo: 41s após o
boot, com início automático ligado`), so the behaviour can never again be a
mystery.

Verified on the installed build: with `--tray`, no window and the flag reason
logged; without it at 699 s of uptime, the window is visible. **The third path
(a real boot) was confirmed working by the user on 2026-10-06** — the app came
up in the tray with no window. All three paths are now verified on hardware.

### v4.3.0 (2026-10-11) — the VID:PID no longer vetoes the handshake

`find_candidate_ports()` filtered strictly on `1B4F:9206`, so a pad presenting
any other VID was invisible to the app however well it worked. That let the
**weak** check (VID:PID, which identifies only the board MODEL) veto the
**strong** one (the `ID?` handshake, which identifies this actual product).

It bit us for real while assembling the first unit: the Pro Micro clone
arrived from the factory presenting Arduino's `2341:8037`, not SparkFun's
`1B4F:9206`. A VID-gated scan would never have probed it.

Now the VID:PID is a **priority hint**. Matching ports are probed first, then
any other USB serial port, and whatever answers the handshake is the pad.
Ports with **no VID at all** are skipped — those are motherboard legacy/ACPI
ports (`COM1`), they cannot be the pad, and probing one burns a full
`IDENTIFY_TIMEOUT_S`.

Flashing with the SparkFun FQBN *does* normalise the VID:PID (the sketch's USB
descriptors come from whatever board definition compiled it, not from the
bootloader — so every unit presents `1B4F:9206` regardless of which bootloader
the clone shipped with). But relying on that alone leaves one unverifiable
assumption between the user and a device that simply never appears.

Also adds the diagnostics whose absence stretched that investigation: the
probe cycle logs which ports it will try and in what order, and says so
outright when nothing answered.

**`tools/flash_pad.ps1`** is new, for building several units: it flashes one
pad and then *proves* it works. avr109 can report success on an unprogrammed
board, and a batch of clones reliably contains boards that never enumerate, so
"no error" is not evidence. The script waits for the board to come back as
`1B4F:9206`, requires an answer to `ID?`, then walks all 16 keys and names the
indices that never arrived. It also pins the FQBN, including the **16 MHz**
processor option — the core's default is 8 MHz, and flashing a 5V/16MHz board
at 8 MHz breaks USB enumeration and looks exactly like a dead board.

### v4.4.0 (2026-10-12) — sound into the microphone, Apply button, config migration

#### Sound into the microphone (`MicMixer`)

**The constraint, established by research rather than assumed.** Windows gives
a program no way to inject audio into *another* program's microphone stream.
Applications enumerate capture *endpoints*; there is no user-space hook. The
only two supported routes are:

1. a **virtual audio driver** that registers its own capture endpoint —
   kernel-mode, so it needs an EV certificate plus Microsoft attestation
   signing through Partner Center (Azure Trusted Signing does not sign
   drivers, and Microsoft removed trust for cross-signed drivers in the April
   2026 update), or
2. an **APO** (Audio Processing Object) attached to an existing capture
   endpoint — a user-mode COM DLL, no kernel driver, registered by writing
   `PKEY_FX_StreamEffectClsid` (`{D04E05A6-594B-4fb6-A80D-01AF5EED7D1D},5`)
   under `HKLM\...\MMDevices\Audio\Capture\{endpoint}\FxProperties`.

**This is how Soundpad does it.** Its developer describes the installer as
installing "a user-mode audio driver extension", setting registry keys, and
needing admin plus a restart — and the product installs **no new device**,
which only an APO explains. The decisive tell: if you have no recording
device at all, its developer tells you to install a virtual cable first and
then install Soundpad *onto* it. An APO needs an endpoint to attach to.

**Why we did not take the APO route.** Stock Windows 11 `audiodg.exe` is a
protected process and loads only Microsoft-signed APOs; Microsoft's own docs
say an APO fails to load once the `DisableProtectedAudioDG` test key is
removed **even if WHQL-signed**. Equalizer APO and the Relay project both work
around this by setting that key, which is a system-wide security downgrade.
The user ruled out both cost and anything needing Microsoft approval, which
leaves no path to a fully self-contained virtual microphone. Recorded so this
is not re-litigated from scratch.

**What was built instead.** The app became the mixer: it reads the real
microphone, adds whatever the pad is playing, and writes the result to a
second output device — a virtual audio cable such as VB-CABLE. Discord or a
game is pointed at the cable instead of at the microphone and hears both.
Only a dumb pipe is needed, so **VoiceMeeter is not required** and there is no
mixer window for the user to learn: two dropdowns in Settings and a checkbox.

Design notes worth keeping:

- **Two independent streams, not one duplex stream.** The mic and the cable
  are different devices with different clocks; PortAudio's duplex mode wants
  one clock. A 12-block (~120 ms) queue absorbs the drift.
- **Output stream starts before the input stream.** Started the other way
  round, the queue fills to its cap before anything drains it, which shows up
  as a permanent 120 ms of delay on your own voice.
- **No lock on the audio path.** The queue is a `deque`; `append` and
  `popleft` are atomic in CPython. A lock in a callback can stall it and
  cause exactly the dropout it was meant to prevent. The *sound* list is
  locked, because the GUI thread mutates it on a key press.
- **Underrun emits silence, never repeated audio.**
- **Mono to stereo duplicates, it does not average** — averaging makes every
  mono clip quieter than every stereo one.
- **The mix is clipped**; voice plus a clip at full scale overflows, and
  overflow in float audio is an audible crackle.
- **Devices are stored by NAME, not index.** PortAudio indices are
  per-process and shift whenever hardware is plugged, removed or disabled, so
  a saved index silently starts pointing at different hardware. Resolution
  prefers the WASAPI entry.
- A key sound goes to **both** `sd.play()` (the local monitor, so you hear
  what you triggered) and `feed_sound()` (the mix, so everyone else does).
- The whole feature is **inert until both devices are chosen**, so an install
  with no virtual cable behaves exactly as before.

**Verified.** `tests/test_mic_mixer.py` lifts the mixer section out of
`app.py` and runs it against stubs — it tests the shipping code, not a copy,
and fails loudly if the section markers move. 15 checks, all passing. On real
hardware: 279 input callbacks against ~280 expected over 2.8 s, queue empty
at the end (no latency creep), and a 440 Hz test tone arrived on the output at
0.3076 against the 0.30 requested. Confirmed again in the **frozen** build,
which logs `mixer de microfone: ligado`. The only untested link is VB-CABLE
itself, which was not installed — and it is just another output device.

#### Installer: the virtual-cable page

A final page (`InfoAfterFile`, `vbcable_pt.txt` / `vbcable_en.txt`) explains
the optional cable and links to it, plus an unchecked `[Run]` entry that opens
the download page. **Bundling VB-CABLE itself would be redistribution**, which
needs a paid licence from VB-Audio (their webshop lists 3.61 EUR/unit at 100,
2.92 at 1000, 2.50 at 10000, with redistribution under their General Terms
3.4). Linking is free, so the installer links.

Also fixed: `setup.iss` had **no BOM**, so Inno Setup read it as the system
ANSI codepage and any accented character in it came out as mojibake. It now
carries a BOM, like the info pages already did.

#### Uninstall left the autostart entry behind

The uninstaller removed the program folder, the shortcuts and the registry
uninstall key, but **not** the `HKCU\...\Run` value - which the app writes
itself, so Inno Setup had never been told about it. The result was Windows
trying to launch a deleted exe at every boot, on any machine that had ever
uninstalled the app.

Found by actually uninstalling and looking at what was left, which no earlier
release had done. Fixed with a `[Registry]` entry carrying `ValueType: none`
(so nothing is created or touched at install time, leaving the app in charge)
plus `uninsdeletevalue`. Verified by a full install, run, uninstall cycle: the
app re-creates the value, and the uninstaller now removes it.

#### `fill_missing_defaults()`

`load_config()` returned the parsed file as-is, with no merge against
`DEFAULT_CONFIG` — so a config written by an older version was missing every
setting added since. Each new setting had to remember `.get()` with a default,
and the first one that forgot would crash **only on upgraded installs, never
on a fresh one**, which is the worst place for that bug to hide. Missing keys
are now filled on load.

Only **absent** keys are filled; an existing value is never touched, and keys
the defaults no longer mention (`led_speed_ms`, from v2) are left alone —
deleting data on load is how settings get silently lost. Verified idempotent.

#### Apply button in Color Settings

`QDialogButtonBox.Apply` alongside OK and Cancel, so a pattern can be judged
on the real LEDs without closing the dialog. It calls
`apply_color_settings()`, the **same** function OK uses — two copies of
"write config, push to the board, redraw" would drift apart the first time
either changed. Qt supplies its own text for standard buttons, but this
project hand-rolls i18n, so the label is set explicitly from `TR`.

Note that **Cancel does not undo an earlier Apply**; Apply commits, as it does
elsewhere in Windows. Reverting would mean snapshotting the config on open and
pushing the old state back to the board.

### v4.7.0 (2026-12-30) — a configured path is not a file that exists

Reported as "o som do macro desk não tá saindo". It was **two** faults at the
same time, which is why it looked like dead hardware:

1. `D:\6 - Jogos` was renamed to `D:\Jogos`. All ten configured sounds
   pointed into the old name. Every one of them failed to open.
2. The **Windows default playback device** had been set to `CABLE Input` —
   the virtual cable. `sd.play()` plays to the default device, so even a
   sound that loaded went into the cable and nowhere a human could hear it.
   (Fault 2 silences all Windows audio, not just this app; only the
   *Communications* role still pointed at the real speakers, which is why
   Discord kept working and made the problem look app-specific.)

Fault 1 was repaired in the user's `config.json` (10 paths, backup kept).
Fault 2 is a Windows setting and was left to the user to click.

**What the code learned.** The old sound branch did this:

```python
except Exception as e:
    print(f"Sound playback failed: {e}")
```

The app ships `--windowed`. `print()` goes nowhere. So the one thing that
could have explained the silence — "I cannot find this file" — was generated,
discarded, and the user spent the afternoon suspecting the pad, the USB cable
and the mixer instead. **A caught exception that is only printed is a caught
exception that is hidden.** Every failure the user can act on goes through
`log()`.

Three changes:

- **The path is checked before the file is opened**, so "the file is gone"
  is reported as itself rather than as a generic read error.
- **`check_sound_files()` at startup** names every configured sound that is
  not on disk, in the log, plus one balloon with the count. A renamed folder
  is now one log line instead of ten dead buttons.
- **`notify_tray()`** — a balloon, deliberately not `warn_user()`'s modal
  MessageBox. This fires on a key press; a modal dialog would steal focus
  from the game or call the user is in the middle of. Failures are also
  reported **once per path per run** (`_sound_warned`): a dead button pressed
  twenty times is one problem, not twenty notifications.
- In the button's settings dialog, a path that no longer resolves gets a
  **red line under it** instead of looking like any other saved path.

Tested in `tests/test_sound_paths.py` (20 checks) by lifting the real
functions out of `app.py`, same trick as `test_mic_mixer.py`. Proven
end-to-end too: a dev config with one bogus and one real sound produced
exactly one `som ausente:` line naming the right button.

**The pattern, again.** v4.5.0 closed with *"identify external resources by
whatever the system guarantees is stable, and treat the human-readable name
as a label."* A filesystem path is the same mistake in a different coat:
nothing guarantees it keeps resolving, and the user reorganising their own
drive is not a bug on their part. The app cannot prevent the break — it has
no stable handle for a file the user picked — so the requirement is to
**notice and say so**, immediately and by name.

### v4.6.0 (2026-10-13) — mix volume for the key sounds

A slider for how loud the key sounds are **inside the microphone mix** only.
It is the third volume control in this feature and the three must not be
confused:

| control | affects what you hear | affects what the call hears |
| --- | --- | --- |
| per-sound `sound_volume` (in the button's config) | yes | yes |
| `mic_mix_sound_volume` (this slider) | **no** | yes |
| the microphone itself | n/a | never touched by this app |

0% silences the sounds in a call without disturbing the voice, which is the
case that justified a separate control rather than reusing the per-sound one.
200% is allowed because a quiet clip is real; the mix is clipped at 1.0
regardless, so a boost trades headroom rather than overflowing.

Two implementation details that are easy to get wrong:

- The gain is read **per sound in `feed_sound()`**, not cached when the mixer
  starts, so moving the slider takes effect on the next key press instead of
  needing the streams restarted.
- The scaling **copies** the buffer. `buf` can still be the caller's array
  when no resampling was needed, and scaling in place would change the volume
  of what the user hears in their own headphones too — the exact thing this
  control is supposed not to do. There is a test for it.

### v4.5.0 (2026-10-13) — a device name is not an identity

Three defects, all found by watching a real user configure the thing rather
than by testing it myself.

#### The dropdown offered devices nothing should ever open

`audio_device_names()` listed every PortAudio device across every host API.
PortAudio enumerates each endpoint once per API, and the names differ per API,
so collapsing by name was not enough:

- **MME truncates names to 31 characters**, so "CABLE Input (VB-Audio Virtual
  Cable)" appeared as "CABLE Input (VB-Audio Virtual C" — looking like a
  second, different device next to the real one.
- **WDM-KS exposes raw kernel endpoints** under names that mean nothing:
  "Output (VB-Audio Point)", "SPDIF Out (Realtek HDA SPDIF Out)", and
  "Output ()" with no name at all.

The user picked a WDM-KS entry, which no voice application would have
listened to. Now filtered to **WASAPI only** — the same list the Sound
control panel shows, full untruncated names, and the API `find_audio_device`
already preferred, so the list and the resolution finally agree. Two entries
per dropdown instead of ten.

#### Renaming a device in Windows broke the configuration

Devices were stored by name. The user renamed the cable to "CABLE Input (o
app escreve aqui)" — sensible, and it silently broke the saved selection,
with the combo box falling back to "(none)" as though nothing had ever been
configured.

**Windows endpoint ids are the stable identity** and pycaw (already a
dependency, for volume control) exposes them: a GUID assigned when the device
is first seen, unchanged by renaming, replugging, or PortAudio renumbering.
The `FriendlyName` it reports matches PortAudio's WASAPI device name exactly,
so an **id resolves to a name resolves to an index**.

`resolve_audio_device()` tries the id first and falls back to the saved name
(for configs written before ids existed, and if the COM lookup is
unavailable). When the id resolves to a *different* name than the one saved,
the config **heals itself**: the new name is written back and logged. Proven
end to end by writing a deliberately non-existent name next to a correct id
and restarting the installed build — it found the device, corrected the name,
saved, and started.

The log says which path each device took: `(microfone por nome, cabo por id)`.

Auto-detection matches on the **device description** — the trailing
`(VB-Audio Virtual Cable)` that Windows appends from the driver and the user
*cannot* rename — not on "CABLE Input", which they can.

#### The feedback loop that was one click away

Once the cable is the default recording device, "my microphone" and "the
Windows default" look like the same safe choice — but selecting `CABLE
Output` as the mixer's input means the app reads what it just wrote, adds the
mic, and writes it back. The level reaches full scale in well under a second,
in the user's own headphones.

`same_virtual_cable()` compares the driver descriptions of the two selected
devices; if they match and name a cable, `start()` **refuses** and says why.
Auto-detection never proposes a virtual cable as the microphone.

#### Help button

A dialog, not a tooltip, because the half people get wrong happens **outside
this app**: picking the *other* end of the cable in Discord. It states which
end the app writes to, which end Discord must read, that monitoring is
unaffected, that the app must stay running, and that renaming is now safe.

#### Rule worth keeping

**Identify external resources by whatever the system guarantees is stable,
and treat the human-readable name as a label.** Device names, COM port
numbers and PortAudio indices are all display or session detail. This project
has now been bitten by the index version (ports), the name version (audio
devices), and the VID:PID version (the pad itself).

### RESOLVED: the app "starting without logging anything" was two log files

**This was recorded here for over a week as unexplained. It is explained.**

The symptom: the app would start, connect to the pad, and `app.log` would
show no new lines - not an error, not a truncated line, nothing. It was never
reproducible on demand, and both launch paths (Start Menu shortcut and
`Start-Process`) logged correctly when tested back to back.

**The cause is MSIX path redirection, and it only appears when an agent is
involved.** Claude Code runs inside the Claude desktop app's MSIX container,
so `%APPDATA%` writes from a process it launches are redirected to:

```
C:\Users\<user>\AppData\Local\Packages\Claude_<id>\LocalCache\Roaming\
```

An app launched by the agent therefore reads and writes a **different**
`config.json` and a **different** `app.log` from the same app launched by the
user from their Start Menu. Two parallel data stores, each one looking
perfectly silent from the other side.

Confirmed on 2026-10-12 by renaming the redirected copy, which made the real
folder visible, and comparing:

| store | log starts | buttons configured | last entry that day |
| --- | --- | --- | --- |
| real `%APPDATA%` (user's launches) | 2026-09-01 17:36, v3.3.0 | 10 | 10:09, COM7 |
| MSIX-redirected (agent's launches) | 2026-09-01 16:38, v3.2.0 | 8 + 1 encoder | 11:27, COM9 |

They had been diverging since **1 September**. The redirected copy is the one
every agent-side investigation had been reading, which is why a user-launched
run looked like it logged nothing.

**Consequences worth remembering:**

- **An agent verifying "the installed app works" is not verifying what the
  user sees.** The binary is the same; the config and log are not. Any claim
  about settings persisting, or about log contents, has to say which store it
  came from.
- `%LOCALAPPDATA%\Programs` did **not** get redirected in practice - install
  and uninstall both landed on the real path, verified by checking for the
  folder, the Start Menu shortcut and the `HKCU` Run entry in both views.
  Redirection is copy-on-write, so only paths actually written by a contained
  process get a shadow copy.
- The two stores explain why the user's button count and the agent's never
  matched during this period. Neither was corrupt.
- **Check both before concluding anything about app state**, and prefer
  asking the user what they see over trusting an agent-side read.


### Firmware ↔ app protocol
- Firmware is "dumb": only reports raw events over serial (`BTN:5:DOWN`,
  `ENC:2:CW`, `ENC:2:PUSH`). The app decides actions.
- Exception: LED animation runs locally on the firmware (rainbow, breathing,
  1s touch flash, solid 2FX indicator) — timing is incompatible with a serial
  round-trip. The app only sends high-level config commands (e.g.
  "mode: rainbow").
- No on-device audio storage — explicitly decided against: no SD card, no
  USB Mass Storage. Sounds live in a folder on the PC.

### 2FX mode (second function / one-shot layer)
- Tapping the 2FX button arms layer 2. Configurable timeout in the app
  (default 10s, max 60s) — auto-disarms if no other button is pressed.
- A second tap on 2FX while armed cancels manually, no action executed.
- Any other button pressed while armed executes its layer-2 mapped action,
  then automatically returns to layer 1.
- This state logic (current layer, timeout, cancel) lives in the **app**, not
  the firmware. Already went through several refinement iterations — don't
  simplify without flagging it.

### Companion app (Python)
- GUI: PySide6 (Qt) — clickable visual 4x4 grid (`app.py`, project root).
  Per-key config popup: layer (1/2) + action type (`keyboard`, `macro`,
  `obs_scene`, `sound`, `empty`) + value. **`macro` type records a live key
  combo via `QKeySequenceEdit`** instead of typing it — same execution path
  as `keyboard` (both end up calling `pyautogui.hotkey`), only the input UX
  differs. Settings screen: just the 2FX timeout for now (label is in
  Portuguese: "Tempo de espera da segunda função (segundos)" — deliberate
  user choice, don't revert to English). Encoder config is a **separate
  dialog** ("Configure Encoders"), one row per encoder (1-3): a mode
  dropdown ("Volume Geral" = system / "Aplicativo" = per-app), and an
  app-picker (native file dialog filtered to `.exe`) that's only enabled in
  "Aplicativo" mode — writes `target: "system"` or `target: "app:<exe
  name>"` into config, matching the schema.
- **Python interpreter: must be a standalone python.org install, NOT
  Anaconda.** Discovered 2026-07-19 — `PySide6` fails to import under
  Anaconda's Python with `ImportError: DLL load failed while importing
  QtWidgets: The specified procedure could not be found`, even inside an
  isolated venv (venv doesn't isolate away from the base interpreter's
  DLL/PATH environment). This is a known, documented conflict — the Qt
  Project's own guidance is to avoid Anaconda for PySide6 projects. Fixed by
  installing a separate standalone Python (via `py install`, the
  `python.org` install manager) and recreating `.venv` from that interpreter
  instead (`py -V:3.14 -m venv .venv`). Anaconda itself was left untouched —
  this project's venv just now points at a different base interpreter.
- Serial: `pyserial`.
- Real per-process mute (Windows Core Audio API): `pycaw`.
- Audio playback: **`sounddevice`** (decided — supports targeting a specific
  output device per call, `pygame.mixer` doesn't; needed for routing sound
  effects into a call/stream, not just local playback). Needs `soundfile`
  alongside it for decoding. **Confirmed working**, routed a tone through
  VB-Cable's "CABLE Input" (WASAPI) and heard it via Windows' "Listen to this
  device" loopback on "CABLE Output." Gotcha: the WASAPI CABLE Input device
  requires **48000Hz** specifically (`PortAudioError: Invalid sample rate` at
  44100Hz) — check `sd.query_devices(index)['default_samplerate']` per
  device rather than assuming 44100.
- **Routing sound into OBS/streams: solved for free, nothing to build.** OBS
  28+'s built-in "Application Audio Capture" source grabs audio from a
  specific process directly — no virtual device needed, works automatically
  since Windows separates audio per-process.
- **Routing sound into Discord (or anything without OBS's capture feature):
  requires a virtual microphone driver — no way around it, Discord has no
  per-app capture equivalent.** Investigated whether one could be bundled
  into our own installer (2026-07-18):
  - VB-Audio VB-Cable: free for personal use, but commercial
    bundling/redistribution requires a paid, negotiated license directly
    with VB-Audio (not a flat fee).
  - `VirtualDrivers/Virtual-Audio-Driver` (GitHub, MIT-licensed, free to
    bundle) was tested as an embeddable alternative — **installed but failed
    with Code 52** ("Windows cannot verify the digital signature"), despite
    the release being labeled "Signed." Fix would be enabling Windows Test
    Signing Mode, which is disqualifying for a shipped product (desktop
    watermark, breaks other signed-driver/DRM/anti-cheat software
    system-wide) — not something we can ask customers to do. Driver was
    uninstalled; not currently viable.
  - **Current plan: use VB-Cable manually for our own dev/testing now.
    Revisit the paid VB-Audio distribution license (or re-test the MIT
    driver if it matures out of beta) once actually close to shipping** —
    this is a "before selling" decision, not a "Phase 9" one.
- OBS: `obsws-python` (obs-websocket v5, native since OBS 28) — direct scene
  command, not via OBS hotkeys.
- Simulating keyboard shortcuts: **`pyautogui`** (decided — no admin-rights
  requirement for a packaged `.exe`, unlike `keyboard`; confirmed working via
  config-driven test).
- Final packaging: PyInstaller → `.exe`.
- Mapping config saved locally (format likely JSON, not finalized), reloaded
  when the deck connects.

## Config file format (decided)
JSON, see `config.json` for a live sample. Shape: `settings.2fx_timeout_seconds`,
`buttons.<id>.layer1/layer2` (each `{type, value}`, types: `keyboard`,
`obs_scene`, `sound`, `empty`), `encoders.<id>.target` (`"system"` or
`"app:<processname>"`). Button 15 (2FX key) never appears in `buttons` — it's
the layer toggle, not a mappable action. Only configured buttons/encoders
need entries; missing = unmapped. Written/read by the GUI once it exists
(Phase 13) — hand-edited for now to test the loader.

## Hardware status (2026-07-19)
**Resolved — same Pro Micro recovered, no replacement needed.** Board
briefly failed USB enumeration ("Unknown USB Device (Device Descriptor
Request Failed)", `butterfly_recv` upload errors) after a wrong-processor-
setting upload attempt (3.3V/8MHz selected instead of the correct 5V/16MHz —
confirmed this couldn't have caused it, see below). Cable, port, and driver
reinstall were all ruled out as the cause. **Fix: the double-tap RST/GND
jumper reset has to happen *while the IDE is actively uploading* (right
after "Uploading..." appears), not before/while just plugging in** — timing
it that way is what finally got the bootloader to respond; earlier attempts
tapped reset at the wrong moment and looked identical to a dead board. If
this happens again, that's the fix to reach for first, before assuming
hardware failure.

Confirmed NOT caused by the wrong-processor-setting mix-up: normal sketch
uploads via the avr109 bootloader protocol cannot write fuse bits (the only
thing that could actually brick an AVR chip), and every upload attempt with
the wrong setting failed partway through anyway, so nothing was ever written
to the board from that.

Debounce fix for the button matrix (mirrors the encoder's debounce) is now
**verified on hardware** — re-uploaded and confirmed no more duplicate
`BTN:n:DOWN` events per press. Matrix, encoder, and LEDs all reconfirmed
working after the reconnection.

## Open decision — hardware-standalone operation (raised 2026-07-20, undecided)
User asked whether config could live on the hardware itself, app being "just
the door" to edit it, so the deck works without the PC app running. Honest
answer given: **partially possible, not fully — inherent limitation, not a
gap to fix.**
- **Can never run standalone** (need real OS/network access the Arduino
  doesn't have): sound playback/VB-Cable routing, OBS scene control,
  system/per-app volume+mute (`pycaw` needs Windows' own Core Audio API).
  Same reason Elgato Stream Deck/Loupedeck also require their own PC
  software running — not unique to this project.
- **Could move to hardware**: plain keyboard shortcuts only. Pro Micro's
  ATmega32U4 has native USB and can act as a real USB HID keyboard directly;
  mappings could be stored in its onboard EEPROM (written via the app over
  serial), letting those specific actions keep working even with the app
  fully closed/crashed (not just backgrounded).
- This is a real architecture change (rewrite firmware as native HID device
  + design EEPROM storage format) — not something to bolt on casually.
  **Undecided whether worth it, given the tray-icon fix (2026-07-20) already
  lets the app run invisibly in the background** — the EEPROM/HID approach
  only additionally helps if the app process isn't running at all. Revisit
  and decide in a future session; don't forget this was raised.

## Physical case — moved out of this repository (2026-09-01)

The 3D enclosure is no longer part of this project's source tree: it is
published and sold separately on 3D model marketplaces. **Its STL/SCAD
files were purged from the entire git history**, not just deleted going
forward, because leaving them recoverable from old commits would defeat
selling them.

- Files and the full design notes (parameters, tilt/shear math, fit
  clearances, iteration history) live outside the repo, alongside the
  product: `D:\Projetos
eocraftstudiod-craft\case-3d-comercial\`.
- **Do not re-add any case file, render, STL or SCAD to this repository**,
  and do not paste the design parameters back into this file — that is the
  know-how being sold.
- README and ROADMAP point buyers to the marketplaces instead; add the real
  URL there once the listing is live.

## Open items
- ~~**v3.4.0 was lost — the "start with Windows" feature must be rewritten.**~~
  **RESOLVED 2026-10-03: rebuilt as v4.0.0** (see the v4.0.0 section above).
  The history is kept below because the *lesson* still applies to every future
  destructive git operation.
  The autostart opt-in checkbox for the Settings tab was
  implemented, built and ran: `app.log` records `=== NeoCraft Macro Desk
  v3.4.0 iniciado ===` at 2026-09-01 17:45. At **18:09** the working tree was
  overwritten during the `git filter-repo` surgery that purged the case from
  history, and `app.py` went back to 3.3.0 with no autostart. **It was never
  committed** — `git log -S "autostart" --all` returns nothing, so it is not
  recoverable from any commit or from the `.bundle` backup.
  What survives is the built binary in `dist/` (byte-identical to the one
  installed under `%LOCALAPPDATA%\Programs`, same MD5), which *does* have the
  feature — so the installed app can switch autostart on today even though the
  source cannot rebuild it. Implementation notes, for the rewrite: per-user
  `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` via `winreg` (no admin
  needed), value = the quoted `sys.executable`, gated on `sys.frozen` so it is
  inert when running from source.
  **Lesson, and the reason this is written down: before any destructive git
  operation (`filter-repo`, reset, rebase, force), check the working tree for
  uncommitted work and preserve it first.**
- Physical case — no longer tracked here (sold separately; see the section
  above). Components already purchased (see "Purchases / BOM").
- Whether the gray + white DSA keycap sets (50 each) are intentional (e.g.
  2FX layer color-coding) or a duplicate order — unresolved, ask before
  designing keycap layout around it.
- ~~Two-way serial protocol (PC → firmware LED commands) deferred.~~ **DONE
  long ago; this entry was stale and was corrected 2026-10-03.** The firmware
  parses `LED:MODE:SOLID/BREATHE/RAINBOWWAVE/COLORCYCLE`, `LED:BRIGHTNESS:`
  and `LED:SPEED:` (`stream_deck_macro.ino`, the `Serial.readStringUntil`
  block), and the app drives all of them from `send_led_command()` — including
  the 2FX indicator, which sets brightness before switching to breathe.
- **Discord audio routing driver decision (bundle vs. paid license vs. manual install) deferred to pre-launch** — see the "Routing sound into Discord" note above.

## Do NOT
- Assume automatic progression to the next step.
- Suggest SD card / on-device audio storage (explicitly decided against).
- Simplify the 2FX logic or the serial protocol without flagging it first.
