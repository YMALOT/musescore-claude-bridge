# Manual tests

The plugin can't be tested headless. Each block below is meant to take a
few minutes. Note the result (✅ / ❌ + what you saw) next to each check and
report back.

Setup used for every block: MuseScore 4.6.5 portable, plugin installed as in
README.md, Python server installed.

Shortcut used below. Paste it into PowerShell; it works from any folder:

```powershell
function msping { & "C:\path\to\claude-score\server\.venv\Scripts\python.exe" -c "import asyncio; from musescore_bridge.client import BridgeClient; print(asyncio.run(BridgeClient().request('ping')))" }
```

## M0 — Connection spike

**Plugin loads**
1. [ ] **Plugins → Manage plugins** lists **MuseScore Bridge**; enabling it works.
2. [ ] With a score open, **Plugins → MuseScore Bridge** opens a window with a
   green status: `Listening on port 8765 (MuseScore 4.6.5)`.
3. [ ] Windows Firewall prompt appeared on first run (yes / no). If yes, you
   unticked both boxes and cancelled.

**Ping**
4. [ ] `netstat -ano | findstr :8765` shows a `LISTENING` line. Note the
   address: `0.0.0.0:8765` is the all-interfaces bind expected per D3.
5. [ ] `msping` prints `pong: True`, `musescore_version: '4.6.5'` and the
   score's title/name.
6. [ ] The plugin window shows the `<-` request and `->` reply lines.
7. [ ] Close all scores, `msping` again: `score_open: False`, title/name `None`.
   (Plugin window still open.)

**Lifecycle**
8. [x] Close the plugin window, `msping`: **still works** (2026-10-29). The
   server lives as long as MuseScore, not the window (D5).
9. [x] Reopen **Plugins → MuseScore Bridge**, `msping`: works, and the
   request/reply lines appear in the **new** window, as D5 predicts
   (2026-10-29).
9b. [x] Quit MuseScore entirely, `msping`: fails within a few seconds with
   `[not_connected] Cannot reach the MuseScore bridge…` (2026-10-29).
10. [x] Open the plugin a second time while the first window is still open:
    a second window opens, no error (2026-10-29). Per D5 the newest window
    handles new requests.

**Through Claude**
11. [x] The repo's `.mcp.json` registers the server for Claude Code in this
    project. Reload the VS Code window (*Developer: Reload Window*), then ask
    "ping MuseScore". Claude calls `ping` and reports version + title.
    (2026-10-29: passed. No approval prompt appeared on reload; the server
    was enabled directly.)
12. [x] Same with MuseScore closed: Claude gets the `not_connected` message
    (2026-10-29).

**Logging**
13. [x] Quit MuseScore, start it with `MuseScorePortable.exe -d`, run the
    plugin and `msping`. In the newest
    `Apps\MuseScorePortable\Data\settings\logs\MuseScore_*.log`, are there
    lines containing `[musescore-bridge]`? (2026-10-29: **yes** with `-d`,
    at DEBUG level, next to MuseScore's own `WebSocketServerApi` lines;
    **none** without `-d`.)

## M1 — Reading

Setup: copy `plugin\musescore-bridge.qml` to the plugins folder (Claude does
it), **quit and restart MuseScore** so the new plugin code loads (the old
server keeps running until MuseScore quits, D5), then
**Plugins → MuseScore Bridge**. `ping` should report `plugin_version: 0.2.0`.

1. [ ] Open `tests\fixtures\m1_read.musicxml` (File → Open). It has a trumpet
   in Bb, an alto sax, a piano (2 staves). Concert Pitch **off** (default).
2. [ ] In MuseScore, check the import itself: the first measure is a 1-beat
   pickup with no number; measures are numbered 1–6; trumpet m.1 shows a
   written G5 (concert F5); chord symbols above trumpet and piano.
3. [x] Run the automatic comparison (or ask Claude to run it):
   ```powershell
   server\.venv\Scripts\python tests\live\check_m1.py
   ```
   It reads every staff through the bridge and compares with
   `tests\fixtures\m1_read_expected.json`. Expected: `All M1 checks passed.`
   (2026-10-29: passed, after fixing the fixture pickup; chord symbols
   imported from MusicXML are unreadable, see #3b.)
   Note: while the plugin window has keyboard focus, MuseScore shortcuts
   (Ctrl+K, Delete, typing notes) go to it, not to the score: click the score
   first. Start the bridge only after opening the score (D10).
3b. [x] Chord symbols imported from MusicXML have no readable text for
   plugins in 4.6.5 (found 2026-10-29; reported as `unreadable`). Typed ones
   should work: with Concert Pitch **off**, select the first trumpet note of
   m.1, Ctrl+K, type `Am7` (written; = concert Gm7), Esc. Same on the piano
   m.1: `Gm7`. Ask Claude to `read_passage` staff 0, m.1: one chord symbol
   **Gm7** on staves [0, 2], with `shown_as: Am7`.
   (2026-10-29: passed. Typed symbols are readable and brought back to
   concert pitch, D8 confirmed; imported ones are flagged `unreadable`.)
4. [x] Toggle **Concert Pitch on** (toolbar button), run it again.
   (2026-10-29: the button did nothing while the bridge had been started
   before opening the score, see D10. Works when started after. Toggling
   also gives text to imported chord symbols on transposing staves only.
   With Concert Pitch on: trumpet chords read directly as Gm7, C7, Fmaj7, no
   `shown_as`; notes unchanged; check_m1 passes.) The
   chord symbols must still come out in concert pitch (Gm7 on the trumpet
   staff, not Am7). Toggle it back off.
5. [x] Ask Claude for `get_score_info`: 4 staves, trumpet −2 and alto −9
   semitones, concert keys F major then Bb major at m.5, 4/4 then 3/4 at m.6,
   tempo 160 "Medium Swing" at m.1. (2026-10-29: covered by check_m1;
   the tempo text reads "♩ = 160", the words aren't kept by the import.)
6. [x] Select trumpet + alto, measures 2–4 (click m.2 on the trumpet,
   Shift+click m.4 on the alto). Ask Claude for `get_selection`: range,
   staves 0–1, measures 2–4. Then select a part of m.2 starting on beat 2 and
   check `start_offset: 1/4`. (2026-10-29: passed, staves 0-1, m.2-4;
   partial: m.2, `start_offset: 1/4`.)
7. [x] Click one note only, `get_selection`: kind `list`, 1 element, with its
   staff and measure. (2026-10-29: passed. Note: measures are MuseScore's
   numbers, pickup = 0; counting bars by eye from the pickup gives +1.)
8. [x] Close the score, `get_score_info`: clear `[no_score]` error.
   (2026-10-29: passed; `ping` still answers with `score_open: False`.)

## M2 — Writing

Setup: plugin **0.3.0** (Claude copies it; restart MuseScore, run
**Plugins → MuseScore Bridge**), M1 fixture open, VS Code window reloaded.
Save nothing: the checks undo their own changes. If anything goes wrong,
close the fixture without saving.

**Token (D3)**
1. [x] `ping` works through Claude (the token file
   `%USERPROFILE%\.musescore-bridge\token` exists).
2. [x] Rename the token file, ask for `ping`: it still works (the MCP server
   re-creates the file, the plugin re-reads it). Then send a request without
   a token: `server\.venv\Scripts\python tests\live\no_token.py`.
   Expected: `unauthorized`, and a "rejected request" line in the plugin window.
   (2026-10-29: passed, run by Claude: normal ping OK; no token and wrong
   token -> `unauthorized`; token file moved aside -> new token created,
   plugin re-read it, ping OK.)

**Write, verify, undo**
3. [x] Run (or ask Claude to run):
   ```powershell
   server\.venv\Scripts\python tests\live\check_m2.py
   ```
   It writes into the alto staff m.1–2 (spelling Gb4/F#4/Cb5, a chord, a
   filled rest, a tie), checks the read-back, undoes, and checks the original
   is back. Expected: `All M2 checks passed.` (2026-10-29: passed first
   time: refusal in default mode, verified write, spelling, tie, single
   undo restores the original, barline-crossing refused.)
4. [x] While it runs, watch the alto: m.1–2 change, then return. In
   **Edit → Undo history** (or by pressing Ctrl+Z once after a manual write),
   one write = **one** undo step named "Claude: write passage".
5. [x] Ask Claude to write something in an **empty** staff/voice (e.g. voice 2
   of the trumpet, m.3–4): written in voice 2, voice 1 untouched.
6. [x] With Concert Pitch **off**, check the alto shows written pitch (concert
   Gb4 appears as Eb5) and the trumpet a whole step above concert.

   (2026-10-29, #4-6: Claude wrote trumpet voice 2 m.3-4 (rest, Eb4 tied,
   rest) through the MCP tool: verified; voice 1 untouched; shown at
   written pitch (F4). One Ctrl+Z by hand removed the whole write; read-back
   confirmed voice 2 empty. Voice 2 isn't colored here: MuseScore display
   setting, not the bridge.)

**Safety (D5, D10)**
7. [ ] (Open question from D10.) With the score open and the bridge running,
   close the plugin window, then click Concert Pitch twice and ask Claude
   for a small write + undo. Does MuseScore still respond? Does it crash?

## M3 — Validator

Pure Python: `server\.venv\Scripts\python -m pytest tests\test_validator.py`
(textbook voicings must give no errors and no warnings; each check has a test).
Manual checks:

1. [x] (confirmed 2026-12-10) Review `config/ranges.yaml` (ranges and tone-colour zones, written
   pitch in comments) and `config/low_interval_limits.yaml` against your
   textbook and your players; correct and remove `verify`.
2. [ ] Reload VS Code, give Claude a few bars of a voicing you know (good and
   bad) and ask it to run `validate_voicings`. Do the warnings match your ear?
   Too many / too few? Adjust `config/validator.yaml` (severities, leap size,
   short-note threshold) or tell Claude what to change.

## M4 — Arranging rules

1. [ ] Read `docs/arranging-rules.md` and correct what doesn't match your
   practice or textbook (it's yours to edit; no restart needed).
2. [ ] Reload VS Code, ask Claude "what are the arranging rules?" or run the
   `harmonize` prompt: Claude reads the resource and follows its workflow
   (read, plan, validate, write, report).

## M5 — End-to-end

Fixture: `tests/fixtures/m5_e2e.musicxml` (generator `make_m5_e2e.py`):
4 trumpets in Bb, lead on trumpet 1 over Cm7 | F7 | Bbmaj7 | G7b9 (concert
Bb major), trumpets 2-4 empty. The C#5 at the end of m.3 is a non-chord
tone (chromatic approach to m.4).

1. [x] Open the fixture (bridge already running is fine; click its tab, D10).
   Toggle **Concert Pitch** once: the imported chord symbols are on a
   transposing staff, so this makes them readable (M1 #3b).
2. [x] Ask Claude to harmonize trumpet 1, m.1-4, into trumpets 2-4 in drop 2
   (or use the `harmonize` prompt). Claude reads, validates, writes three
   staves (one undo step each) and reports one line per slice.
   (2026-10-29: passed. Read: lead and 4 chords as planned (chords readable
   after the Concert Pitch toggle). validate_voicings: 0 errors, 0 warnings,
   5 info (tpt3 in its lowest octave), all slices drop 2. Three writes,
   all `verified`.)
3. [x] Listen. Judge the voicings by ear, check the report against the score,
   and note what you'd change (that's the point: hypotheses, your call).
4. [x] Undo: three Ctrl+Z (one per staff) remove the harmonization.
   (2026-10-29, #3-4: "the voicings are good", including the
   chromatic approach and the G7b9 tension (VI leading back to Cm7). Three
   Ctrl+Z removed everything. The approved voicing is kept as a regression
   fixture: tests/fixtures/m5_plan.py, checked by test_validator.py.)
5. [x] Replay the whole pipeline automatically (writes, verifies, undoes):
   `server\.venv\Scripts\python tests\live\check_m5.py` (`--keep` to leave
   the harmonization). 2026-10-29: all checks passed.

## M6 — Chord symbols and dynamics

Reinstall the plugin first (version **0.4.1**: copy
`plugin\musescore-bridge.qml` to the plugin folder, restart MuseScore, open
the score, then start the bridge, D10). Restart the MCP client so it sees
the new tools. Fixture: `tests/fixtures/m5_e2e.musicxml`.

1. [x] Automatic pass, **Concert Pitch ON**:
   `server\.venv\Scripts\python tests\live\check_m6.py`. Writes chord
   symbols (one between notes), refuses an unreadable one, writes dynamics +
   hairpins on trumpets 2-4, replaces m.2 only, then **undoes everything**,
   so the score looks unchanged at the end; the output lines (ok / FAIL)
   are the result. Add `--keep` to leave the dynamics and hairpins in the
   score and look at them (then Ctrl+Z twice). The selection flashes
   during the run (hairpin lookup) and comes back.
   (2026-10-30, plugin 0.4.0, Concert Pitch ON: all ok except hairpins
   on trumpets 3-4, not read back: no time-tick anchor on their staff at
   a mid-bar start. Fixed in 0.4.1, `ensureAnchor`; to rerun.)
2. [x] Same with **Concert Pitch OFF**.
3. [x] Chord symbol on a Bb trumpet (by hand, in Claude): "write Bbmaj7 on
   trumpet 2, m.1". With Concert Pitch ON it shows **Bbmaj7**; toggle OFF,
   it shows **Cmaj7**; toggle back. Then the reverse (write with Concert
   Pitch OFF: shows Cmaj7, ON: Bbmaj7). **If the score has parts** (Parts
   button), open the trumpet 2 part: does it show Cmaj7? (It didn't before
   plugin 0.22.0: the concert root was copied to the part.)
4. [x] "Trumpets 2-4 *p*, crescendo to *mf* in m.2": one Ctrl+Z removes all
   of it, on all three staves.
5. [x] Playback: with trumpets 2-4 at *p* and the lead at *f*, the lead is
   clearly louder; a hairpin is audible. (Checks dynamicType is set, not
   just the text.)
6. [x] `play: false`: a chord symbol written with it doesn't sound when
   chord symbol playback is on (Properties panel shows "Play" unticked).
7. [x] Follow the lead (D15): put *mf* and a hairpin on trumpet 1, ask to
   harmonize m.1-4 into trumpets 2-4; the report says the marks were
   copied, and they are on all three staves.
   (2026-10-30: #1-#7 confirmed with plugin 0.4.1. #7: lead
   *mf* + crescendo m.1 beat 3 to end of m.4 copied to trumpets 2-4 in one
   step. Known limitation: a hairpin ending exactly at the end of the
   score is written and shown, but not read back (verify reports it
   missing; replace mode can't remove it). Hairpins ending anywhere else
   are read back.)

## M7 — Articulations and fermatas

Reinstall the plugin (version **0.5.0**), restart MuseScore, open the
score, then start the bridge (D10). Fixture: `tests/fixtures/m5_e2e.musicxml`.

1. [x] Automatic pass: `server\.venv\Scripts\python tests\live\check_m7.py`
   (`--keep` to leave the result). Writes trumpet 2 m.1-2 with an accent,
   staccatos, a tenuto and a fermata, reads them back, rewrites m.2 without
   them (the fermata must go), undoes everything.
2. [x] Run it again with `--keep` and look at trumpet 2: accent, staccato
   dots, tenuto line, marcato, staccatissimo wedge, fermata over the last
   note of m.2, placed above or below as MuseScore chooses. One Ctrl+Z
   removes notes and marks together.
3. [x] Playback: staccato notes are short, the fermata holds.
4. [x] Put a few articulations on the lead by hand (accent, staccato,
   tenuto, a soft accent), ask to harmonize: the harmony voices get the
   ones that apply on the same attacks; the soft accent is listed in the
   report to add by hand.
   (2026-10-30: #1-#4 confirmed with plugin 0.5.0.)

## M8 — Falls, doits, plops, scoops

Reinstall the plugin (version **0.6.0**), restart MuseScore, open the
score, then start the bridge (D10). Fixture: `tests/fixtures/m5_e2e.musicxml`.

1. [x] Automatic pass: `server\.venv\Scripts\python tests\live\check_m8.py`
   (`--keep` to leave the result). Writes trumpet 2 m.1-2 with a scoop, a
   fall + accent, a doit, a plop, a straight slide and a rough slide,
   reads them back, undoes (trumpet 2 comes back as it was).
2. [x] With `--keep`, look at trumpet 2: each line on the right side of its
   note (scoop/plop before, fall/doit after), the straight and rough ones
   as in the palette's last two rows. One Ctrl+Z removes notes and lines.
3. [x] Draw a fall on the lead by hand on a note the section shares, ask
   to harmonize: the other voices get the fall on the same note.
   (2026-12-04: #1-#3 confirmed with plugin 0.6.0.)
   **D27 (2026-12-08):** falls etc. crash MuseScore 4.7.7, so they are now
   written only on 4.6 in a score without parts; elsewhere `check_m8.py`
   expects them in `add_by_hand` (passed on 4.7.7, plugin 0.10.1, run by
   Claude). On 4.6.5 (Windows), re-run `check_m8.py` with plugin 0.10.1 on
   a score **without** parts: the lines must still be written.

## M9 — Add measures

Reinstall the plugin (version **0.7.0**), restart MuseScore, open the
score, then start the bridge (D10). Fixture: `tests/fixtures/m5_e2e.musicxml`.

1. [x] Automatic pass: `server\.venv\Scripts\python tests\live\check_m9.py`
   (`--keep` to leave the result). Appends 4 measures, checks they hold
   only rests in every staff, undoes (the score is back to its length).
   (2026-12-06: passed on MuseScore 4.7.7, plugin 0.7.1, one-staff test
   score; run by Claude.)
2. [x] With `--keep`, look at the end of the score: 4 new 4/4 measures
   with whole-measure rests in every staff, also in a part (if the score
   has parts). One Ctrl+Z removes all 4.
   (2026-12-06: confirmed on MuseScore 4.7.7, plugin 0.7.1.)
3. [x] Ask Claude to "add 8 bars": the reply gives the new measure
   numbers, and the bars are added at the end.
   (2026-12-06: add_measures called as a tool: bars 45-52 added, 4/4, verified.)

## M10 — Apply a tune structure

Reinstall the plugin (version **0.8.1**), restart MuseScore, open the
score, then start the bridge (D10). Fixture: `tests/fixtures/m5_e2e.musicxml`
(music in the first 4 bars only).

1. [x] Automatic pass: `server/.venv/bin/python tests/live/check_m10.py`
   (`--keep` to leave the result). Grows the score to Intro 4 / Verse 1 9 /
   (unnamed) 8, then shrinks it to A 4 / B 4, checks the barlines and
   rehearsal marks read back, checks that removing bars with music is
   refused, then undoes both.
   (2026-12-06: passed on MuseScore 4.7.7, plugin 0.8.1, run by hand.
   First run on 0.8.0 failed: the tool's own rehearsal mark blocked the shrink.)
2. [x] Ask Claude to apply a structure to a score with generated parts, e.g.
   "Intro 8, Verse 1 9, Chorus 1 16": in MuseScore, double barlines after
   bars 8 and 17, a final barline after bar 33, rehearsal marks
   "Intro", "Verse 1", "Chorus 1" at bars 1, 9, 18, shown on every
   system-object staff.
3. [x] Open a part: same bar count, same barlines, same rehearsal marks.
4. [x] Apply a shorter structure: the extra empty bars go, in the score
   **and** the parts; the old double barlines and marks are gone.
5. [x] One Ctrl+Z after step 2 removes everything (bars, barlines, marks).
   (2026-12-06, steps 2–5: confirmed on MuseScore 4.7.7, plugin 0.8.1,
   parts included; growing 4→35, shrinking 8→4 and single undo seen through Claude.)

## Unattended live checks (Linux, D24)

`server/.venv/bin/python tests/live/harness.py run tests/live/check_mNN.py`
starts a separate MuseScore on a virtual display (Xvfb :87, throwaway home
in `~/.cache/claude-score-live`, bridge on port 8775), runs the check and
stops it. Your own MuseScore and its bridge (8765) are not touched.
`harness.py start` / `stop` keep it running between checks
(`MUSESCORE_BRIDGE_PORT=8775` for scripts); screenshots:
`DISPLAY=:87 import -window root shot.png`.

## M11 — Write a section at once

Reinstall the plugin (version **0.9.0**), restart MuseScore, open the
score, then start the bridge (D10). Fixture: a fresh
`tests/fixtures/m5_e2e.musicxml` (staves 1–3 empty).

1. [ ] Automatic pass: `server/.venv/bin/python tests/live/check_m11.py`
   (`--keep` to leave the result). Writes trumpets 2–4 in bars 1–2 in
   one call (a tie in each), checks the read-back, checks that a second
   write is refused (not empty) and that the same staff twice is refused,
   then undoes once and checks the three staves are empty.
   (2026-12-06: passed on MuseScore 4.7.7, plugin 0.9.0, run by Claude.)
2. [ ] With `--keep`: bars 1–2 of trumpets 2–4 hold the notes (written
   D5/B4/F#4 tied in bar 1 with Concert Pitch off), staccato quarters in bar 2. **One** Ctrl+Z
   removes all three staves; Ctrl+Shift+Z brings them all back.
   (2026-12-06: checked by Claude on the Xvfb test instance, 4.7.7, plugin
   0.9.0: screenshot shows the tied D5/B4/F#4 and the staccato quarters;
   one real Ctrl+Z, sent with xdotool, removed all three staves. Redo not tried.)
3. [ ] Ask Claude to harmonize the lead in drop 2 into trumpets 2–4: the
   reply says one `write_section` call was made, and one Ctrl+Z removes the
   whole harmonization.

## M12 — Tuplets

Reinstall the plugin (version **0.10.0**), restart MuseScore, open the
score, then start the bridge (D10). Fixture: a fresh
`tests/fixtures/m5_e2e.musicxml` (staves 1–3 empty).

1. [ ] Automatic pass: `server/.venv/bin/python tests/live/check_m12.py`
   (`--keep` to leave the last write). Writes on trumpet 2, bars 1–2: an
   eighth triplet with an accent, a quarter triplet with a rest and a tie
   over the barline, a 16th quintuplet; checks the read-back; replaces
   them with plain notes; undoes twice (tuplets back, then empty); then
   writes triplets into trumpets 2–4 with one `write_section` and undoes
   once.
   (2026-12-06: passed on MuseScore 4.7.7, plugin 0.10.0, run by Claude on
   the Xvfb instance; screenshot showed the "3", bracketed "3" and "5".)
2. [ ] On 4.6.5 (Windows): same command. Then with `--keep`: trumpets 2–4
   start bar 1 with an eighth triplet (number "3"), Concert Pitch on and
   off; **one** Ctrl+Z removes all three.
3. [ ] Playback: ask Claude to write the trumpet 2 passage of
   `check_m12.py` (`PASSAGE`) into an empty trumpet staff and play it:
   triplets and the quintuplet sound even, the tied A holds over the
   barline.
4. [ ] Ask Claude to rewrite bar 4 of the lead as quarter D5 + eighth
   triplet E5 F5 G5 + half A5 (replace mode), then harmonize bar 4 into
   trumpets 2–4: the harmony voices get the same triplet, in one
   `write_section`.

## M13 — Copy and double

Reinstall the plugin (version **0.10.1**), restart MuseScore, open the
score, then start the bridge (D10). Restart the MCP server too (new
tool). Fixture: a fresh `tests/fixtures/m5_e2e.musicxml`.

1. [ ] Automatic pass: `server/.venv/bin/python tests/live/check_m13.py`
   (`--keep` to leave the copies). Writes a line on trumpet 2, copies it a
   major 3rd down to trumpets 3–4 (read back equal, transposed), checks an
   octave-up copy is refused and changes nothing, undoes once (both
   copies gone), then copies the lead an octave down to trumpet 4.
   (2026-12-08: passed on MuseScore 4.7.7, plugin 0.10.1, run by Claude
   on the Xvfb instance; screenshot showed identical copies, triplet,
   tie, accent and fermata.)
2. [ ] On 4.6.5 (Windows): same command; then with `--keep`, **one**
   Ctrl+Z removes the copies on both staves.
3. [ ] On a real chart: ask Claude to double alto 1 with the bari an
   octave down for a few bars. The reply says `copy_passage` with
   `"-P8"`, names the instrument it checked (`baritone_sax`), and lists
   any warnings; dynamics are added separately.
4. [ ] Check `config/instruments.yaml`: the id → instrument map and the
   staff-name rules (trumpet 1 = lead, trombone 4 = bass trombone) match
   how your scores are set up.


## M14 — Slurs

Reinstall the plugin (version **0.11.0**), restart MuseScore, open the
score, then start the bridge (D10). Restart the MCP server too (new
parameter). Fixture: a fresh `tests/fixtures/m5_e2e.musicxml`.

1. [ ] Automatic pass: `server/.venv/bin/python tests/live/check_m14.py`
   (`--keep` to leave the copies). Writes a line with five slurs on
   trumpet 2 (over barlines, over a triplet, from a tied note), rewrites
   bar 2 and undoes it, checks a slur to a rest is refused, copies the line
   to trumpets 3–4 with its slurs, writes different slurs per part with
   `write_section`, and undoes everything.
   (2026-12-10: passed on MuseScore 4.7.7, plugin 0.11.0, run by Claude on
   the Xvfb instance, without parts and with four linked parts;
   screenshots of the score and of a part checked; slurs still there
   after saving and reopening.)
2. [ ] On 4.6.5 (Windows): same command; then with `--keep`, each slur
   starts and ends on its own staff, and **one** Ctrl+Z removes the copies
   on both staves, slurs included.
3. [ ] On a real chart with parts: slur a few notes of the lead by hand,
   ask Claude to harmonize those bars. The harmony voices get the same
   slurs, in the score and in the parts; one Ctrl+Z removes notes and
   slurs together.
4. [ ] Ask Claude to rewrite one bar in the middle of a slurred phrase:
   the reply says which slurs crossing the bar's edges were removed.


## M15 — Staff and technique text

Reinstall the plugin (version **0.12.0**), restart MuseScore, open the
score, then start the bridge (D10). Restart the MCP server too (new
tool). Fixture: a fresh `tests/fixtures/m5_e2e.musicxml`.

1. [ ] Automatic pass: `server/.venv/bin/python tests/live/check_m15.py`
   (`--keep` to leave the texts). Writes "Soli", "Cup", "Open"... on trumpets
   2–4, writes them again (no duplicates), replaces "Cup" by "Harmon",
   writes "Swing" as system text, clears one bar, and undoes everything.
   (2026-12-10: passed on MuseScore 4.7.7, plugin 0.12.0, run by Claude on
   the Xvfb instance, without parts and with four linked parts;
   screenshots checked.)
2. [ ] On 4.6.5 (Windows): same command.
3. [ ] By ear, on a real chart: ask for "trumpets in cup mutes from bar X,
   open at bar Y". The sound changes at X and comes back at Y, with the
   sounds you use.
   (2026-12-10: checked by measurement only, not by ear, in an audio export on 4.7.7 with
   the default sounds.)
4. [ ] On a chart with parts: ask for "Swing" at the top for the whole band.
   It shows once above the score and in every part; the reply says
   playback doesn't change. One Ctrl+Z removes it everywhere.


## M16 — Repeats, endings and jumps

Reinstall the plugin (version **0.13.0**), restart MuseScore, open the
score, then start the bridge (D10). Restart the MCP server too (new
section fields). Fixture: a fresh `tests/fixtures/m5_e2e.musicxml`.

1. [ ] Automatic pass: `server/.venv/bin/python tests/live/check_m16.py`
   (`--keep` to leave the D.S. al Coda form). Applies six forms, compares
   the playing time with the bars that should be heard, checks that a
   structure without repeats leaves them alone and that `"repeat": false`
   clears them, and undoes everything.
   (2026-12-10: passed on MuseScore 4.7.7, plugin 0.13.0, run by Claude on
   the Xvfb instance, without parts and with four linked parts;
   screenshots checked; repeats still there after saving and reopening.)
2. [ ] By ear, after `--keep`: press play from the start. Intro, A twice
   (1st then 2nd ending), B, C, back to the segno, A once with the 2nd
   ending, B up to To Coda, Coda.
3. [ ] On a copy of a chart with parts: ask for a form with a repeat and
   two endings, then a D.S. al Coda. The signs are in the score and in
   every part; one Ctrl+Z removes everything.
4. [ ] On 4.6.5 (Windows): `check_m16.py` (shorter there). Asking for
   other repeats when the score already has some is refused, with the
   reason.

## M17 — Insert bars

Reinstall the plugin (version **0.15.0**), restart MuseScore, open the
score, then start the bridge and **click the score** (D10). Restart the MCP
server too (new tool). Fixture: a fresh `tests/fixtures/m5_e2e.musicxml`.

1. [ ] Automatic pass: `server/.venv/bin/python tests/live/check_m17.py`
   (`--keep` to leave the first insertion). Inserts two bars in the middle
   of a tied and slurred line, one at the start, two at the start of a
   repeated section, and undoes everything.
   (2026-12-10: passed on MuseScore 4.7.7, plugin 0.15.0, run by Claude on
   the Xvfb instance, without parts and with four linked parts; a part
   checked on a screenshot.)
2. [ ] On a copy of a real chart with parts: ask for 4 bars before a
   section in the middle. The music after them is unchanged, in the score
   and in two or three parts; one Ctrl+Z removes the bars.
3. [ ] Same place: the reply says where the rehearsal mark and the double
   barline are. Ask for the new bars to belong to the previous section:
   the double barline moves after them.
4. [ ] On 4.6.5 (Windows): `check_m17.py`.

## M18 — Part layout check, chord symbols over rests, rests

Reinstall the plugin (version **0.34.0**, M19 included), restart MuseScore, open the score, then start the
bridge (D10). Restart the MCP server too (new tools).

1. [x] Automatic pass, on the Xvfb instance:
   `server/.venv/bin/python tests/live/harness.py run tests/live/check_m18.py
   --score tests/fixtures/m18_parts.mscz --parts`
   (2026-12-10: passed on MuseScore 4.7.7, run by Claude.)
2. [ ] On a **copy** of a real chart: Parts > Open all, back to the main
   score's tab, then "prepare for individual export". Chord symbols over
   rests are gone in the score and the parts, rests regroup, and the notes
   are unchanged. (Since M19 the skill also numbers bars and writes breaks;
   its report says how many Ctrl+Z bring everything back.)
3. [ ] The findings match what you see in two or three parts (one wind with
   a chorus, one rhythm section part), and the proposed breaks make sense.
4. [ ] With a part's tab in front, "prepare for individual export" asks you to
   click the main score; asking only for new breaks in one part works.
5. [ ] Check `config/layout.yaml`: sheet changes after even pages, instruments
   counted as winds and rhythm section, the words that mark a chorus.


## M19 — Section bar numbers, line and page breaks in the parts

Same setup as M18 (plugin **0.34.0**, MCP server restarted), on a **copy** of
a real chart, parts opened, main score's tab in front.

1. [x] Automatic pass, on the Xvfb instance:
   `server/.venv/bin/python tests/live/harness.py run tests/live/check_m19.py
   --score tests/fixtures/m19_parts.mscz --parts`
   (2026-12-10: passed on MuseScore 4.7.7, run by Claude.)
2. [ ] "Prepare for individual export". In the drum, bass, guitar and piano
   parts, repeated bars are numbered from the section start, above the staff,
   centered on the sign or the slashes, readable next to chord symbols, hits and text.
   The main score shows no numbers.
   In every part, measure numbers show at section starts, every 4 bars and at
   entries after a rest, and nowhere else.
   In every part, style and mute texts are below the staff and section titles
   above (in the drum kit, "cowbell" and the like stay above); the main score's texts have not moved.
   Each section starts with a boxed letter on the barline and its title to
   the right, both readable next to tempo marks, chord symbols and endings.
   Letters on the same line are at the same height in every part, also after
   saving and reopening.
   No staff text repeats the style or the title.
   Everything is in Petaluma, in the score and the parts: title, instrument
   names, texts, letters, numbers, notes, chord symbols (alterations stacked,
   the bass of C7/G lower and to the right).
   Texts and mute names are written alike in all sections. Half-diminished
   chords have a barred circle, major sevenths a triangle and minor chords a minus, readable from the stand, with the right root in transposing parts.
   Claude proposes C for 4/4 and changes it only if you say yes. A tempo
   in quarter notes in 2/2, a wrong sign or a bar of the wrong length is
   reported.
   Where a wind part says "fill" or "fills", it has slashes on the empty beats and the
   right chord symbols, for the length you meant. "Saxophone" is "Sax." at the
   top of the parts, unchanged in the main score.
   "+/o" and "o/+" replace the stacked signs and stay clear of other marks.
   System texts over rests are gone except at section starts, the rests
   around them regroup, and players who play there still see them.
   Saxes, trumpets and trombones: the parts of a section have about the same
   pages and lines, except where a solo or another rule prevents it.
3. [ ] In every part: choruses on one page, sections and lines as you want
   them, no nearly empty page, 8 slash or repeat bars to a line, the second
   ending on its own line, sheet changes (after page 2) on rests where there
   are some. Note what you would have
   done differently: thresholds are in `config/layout.yaml`.
4. [ ] A part where you had made breaks by hand: they are still there. Then
   ask to replace them in that part.
5. [ ] From the main score's tab, the number of Ctrl+Z given in the report
   brings everything back.
6. [ ] Export two or three parts to PDF: they look like the screen.

## M20 — Validator across sections

No plugin change. Restart the MCP server. The automatic tests
(`tests/test_validator_sections.py`) need no MuseScore.

1. [ ] On a copy of a chart with a lead trumpet line and chord symbols: ask
   for a harmonization for trumpets, saxes and trombones together. The
   report mentions unisons between sections, voices above the lead and low
   doubled tensions, if any were kept, and why.
2. [ ] On a tutti you know sounds right (yours, or one already written): ask
   Claude to read it and validate it, without writing. Are the warnings
   worth reading? Too many or too few: the thresholds are in
   `config/validator.yaml` (`doubled_section_share`, `doubled_line_slices`,
   `low_tension_below`).
3. [ ] With only an alto line written, ask to harmonize it for the saxes with
   soft brass behind: the alto is treated as the lead.

## M32 — Falls, doits, plops, scoops on MuseScore 4.7

Install plugin **0.26.0** or later, restart MuseScore and the MCP server. Open
the score, then start the bridge (D10) and click the score.

1. [x] Automatic pass (run by Claude, 4.7.7, with and without parts):
   `server/.venv/bin/python tests/live/harness.py run tests/live/check_m32.py --parts`.
2. [ ] On a **copy** of a real chart with parts: put a fall on a lead note the
   section shares, ask to harmonize those bars. The other voices have the
   fall, in the score and in their parts; the reply lists nothing to add by
   hand. **One** Ctrl+Z removes the harmonization.
3. [ ] By ear: play it. The falls written by Claude sound like the one you
   put on the lead.

## M23 — Score overview

No plugin change (0.24.0 or later). Restart the MCP server.

1. [x] Automatic pass (run by Claude, 4.7.7), on any score, reads only:
   `server/.venv/bin/python tests/live/harness.py run tests/live/check_m23.py --score tests/fixtures/m19_parts.mscz`.
2. [ ] On a real chart, main score in front: ask "who is free in the second
   chorus?" or "where could I add backgrounds?". Claude answers without reading
   every staff, and the bars are right.
3. [ ] Same question with a part's tab in front: same answer, and Claude says it
   was read from the parts.

## M22 — Instrument mapping

No plugin change. Restart the MCP server.

1. [x] Automatic pass (run by Claude, 4.7.7), reads only, with the overview from
   the parts' tabs (M23):
   `server/.venv/bin/python tests/live/harness.py run tests/live/check_m22.py --score tests/fixtures/m19_parts.mscz --parts`.
2. [ ] On a real chart, main score in front: ask "which range do you use for each
   staff?". Trumpet 1 is the lead trumpet, trombone 4 the bass trombone.
3. [ ] Ask Claude to read a few bars of a section and validate them: the
   warnings name your staves ("Alto Sax 2"), not made-up voice names.

## M30 — Proofreading

Install plugin **0.28.0** or later, restart MuseScore and the MCP server. Open
the score, then start the bridge (D10). Main score in front.

1. [x] Automatic pass (run by Claude, 4.7.7, with parts):
   `server/.venv/bin/python tests/live/harness.py run tests/live/check_m30.py --score tests/fixtures/m19_parts.mscz --parts`.
2. [ ] On a **copy** of a real chart, ask "proofread the score". Red comments
   are under the notes named in the reply, and none are in the parts. Are the
   warnings worth reading? Which kinds are noise (`config/proofread.yaml`)?
3. [ ] Move one long note of an inner voice by a semitone, ask again: it is
   reported, and the comments aren't doubled.
4. [ ] **One** Ctrl+Z takes back the last pass. "Remove the comments" removes
   all of them and no text of yours.

## M33 — Conductor's score

Plugin **0.34.0**, MCP server restarted, on a **copy** of a real chart, parts opened, main
score's tab in front.

1. [x] Automatic pass, on the Xvfb instance:
   `server/.venv/bin/python tests/live/harness.py run tests/live/check_m33.py
   --score tests/fixtures/m19_parts.mscz --parts`
   (2026-12-10: passed on MuseScore 4.7.7, run by Claude.)
2. [ ] "Prepare for individual export". The main score is in landscape, the title
   and authors are alone on page 1, the music starts on page 2, and every bar is numbered above the top
   staff and the piano. The style is that of the parts.
3. [ ] The page turns (after 3, 5, 7...) are where you want them.
4. [ ] Print a few pages two-sided, flipped on the short edge: pages 2-3 face each other and the staves
   are readable from the stand. It is in A3; ask for A4 when you need it.
5. [ ] One Ctrl+Z restores the old pages; the parts have not changed.
6. [ ] Above the piano, no bar number is on or above a chord symbol, and each is at the start of
   its bar, in page view and in continuous view. The size suits you (`number_size`).

## M34 — Piano on one staff

Same setup as M33 (plugin **0.34.0**, MCP server restarted), on a **copy** of a real chart.

1. [x] Automatic pass, on the Xvfb instance:
   `server/.venv/bin/python tests/live/harness.py run tests/live/check_m34.py
   --score tests/fixtures/m34_piano.mscz --parts`
   (2026-12-10: passed on MuseScore 4.7.7, run by Claude.)
2. [ ] "Prepare for individual export". The piano part shows the treble staff alone, and both
   staves on the lines where the left hand is written.
3. [ ] In the main score, the piano still has both staves; slashes that were the same in both are
   now in the treble staff only. No written note has changed.
4. [ ] One Ctrl+Z takes back the `piano_staves` step.

## M35 — Written keys of transposing parts

Same setup as M33 (plugin **0.34.0**, MCP server restarted), on a **copy** of a real chart with
a passage in 5 or 6 sharps or flats (concert).

1. [x] Automatic pass, on the Xvfb instance:
   `server/.venv/bin/python tests/live/harness.py run tests/live/check_m35.py
   --score tests/fixtures/m35_keys.mscx --parts`
   (2026-12-10: passed on MuseScore 4.7.7, run by Claude.)
2. [ ] "Prepare for individual export". In the trumpet and sax parts, no double sharps or flats, and
   the notes and chord symbols named in the report are easier to read than before.
3. [ ] The main score, in concert pitch, has the same keys, notes and chord symbols as before.
4. [ ] In the main score, right-click a trumpet staff > Staff/Part properties, set "Prefer sharps or
   flats for transposed key signatures" to None. Where its part now has 7 sharps or flats (concert B
   for a trumpet), "can I export the parts?" says so. Set it back to Auto.
5. [ ] One Ctrl+Z takes back the `simplify_keys` step, chord symbols of the parts included.

## M36 — Mutes announced

Same setup as M33 (plugin **0.34.0**, MCP server restarted), on a **copy** of a real chart with mutes.

1. [x] Automatic pass, on the Xvfb instance:
   `server/.venv/bin/python tests/live/harness.py run tests/live/check_m36.py
   --score tests/fixtures/m19_parts.mscz --parts`
   (2026-12-10: passed on MuseScore 4.7.7, run by Claude.)
2. [ ] "Prepare for individual export". In the brass parts, each mute has its "To ..." on the first rest
   after the last notes without it, and your own "to plunger" are not doubled.
3. [ ] The multi-measure rests are not split, and playback is muted only from the mute itself.
4. [ ] The mutes reported without a rest before them really have none.
5. [ ] One Ctrl+Z takes back the `announce_mutes` step.

## M37 — Where chord symbols are shown

Plugin **0.34.0**, MCP server restarted, on a **copy** of a real chart with its parts opened, main score in front.

1. Ask Claude to run `place_chord_symbols`. Main score: chord symbols on the piano and the first sax only.
2. Lead sax part: chord symbols over its solos and fills, none over written notes.
3. Guitar, bass and drum parts: their chord symbols as before.
4. One undo brings everything back.

## M38 — Setup and personal preferences

MCP server restarted (new tools). No plugin change. Keep a copy of
`~/.musescore-bridge/preferences.yaml` if you have one.

1. Run `/setup`. It checks MuseScore, then asks for fonts, chord symbols, the
   conductor's chord staves and paper, and a target style, each with the current
   value first.
2. Choose "standard" chord symbols and A4. The file
   `~/.musescore-bridge/preferences.yaml` now holds them; the score is unchanged.
3. On a **copy** of a chart, run `unify_notation`: C-7 becomes Cm7, C^ becomes Cmaj7,
   C07 becomes Cm7(b5). `prepare_conductor` lays out on A4. Undo both.
4. Run `/setup` again and go back to jazz and A3 (or restore your copy of the file).
5. Ask for a harmonization: Claude names the target style you gave.

## M39 — Confirm the export style on first use

MCP server restarted. No plugin change. Keep a copy of
`~/.musescore-bridge/preferences.yaml` if you have one, then delete it.

1. On a **copy** of a chart with its parts open, say "prepare for individual export".
   Before any change, Claude lists the style under "Individual parts" and
   "Conductor's score" and asks whether to keep it.
2. Choose to change: measure numbers every 8 bars, skip "announce mutes", 6 bars per
   page in the conductor's score. The file now holds them with
   `export_style_confirmed: true`.
3. The run goes on: no "To cup" is written, the parts show measure numbers every 8
   bars from each section start, the conductor's score has about 6 bars per page, and
   the final check doesn't ask for the mutes.
4. Undo everything, then run the skill again: one line names the saved style, no
   question.
5. Restore your copy of the file (or run `/setup` and choose again).
