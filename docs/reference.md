# MuseScore Bridge: reference

Every tool, the full install, configuration and debugging. For a first look, see the
[overview](../README.md); to install, see [Getting started](getting-started.md).

Lets Claude (Claude Code or Claude Desktop) read and write passages in the
score open in MuseScore Studio, through an MCP server and a MuseScore plugin.
Built for arranging and copying big band charts: harmonizing a lead line into
section voicings, checking the written parts, and preparing the parts and the
conductor's score for printing. See [SPECS.md](../SPECS.md) for every tool and rule.

Not affiliated with MuseScore or Anthropic. Everything runs on your computer:
the server talks to MuseScore over localhost only and makes no calls to the
Claude API (your Claude client does).

```
Claude ──MCP (stdio)──▶ server/ (Python) ──WebSocket :8765──▶ plugin/ (inside MuseScore 4.6 / 4.7)
```

Status (2026-12-11, plugin 0.35.1): used on real charts with MuseScore 4.7.7 on
Linux; 4.6.5 on Windows is tested less. Milestones: [SPECS.md](../SPECS.md); hand
tests: [TESTING.md](../TESTING.md).

| Tool | What it does |
|---|---|
| `ping` | MuseScore version, plugin version, open score |
| `get_score_info` | staves (index, instrument, transposition), measure numbering, concert keys, time signatures, tempo marks |
| `get_score_overview(start_measure=None, end_measure=None)` | who plays where, in one compact reply: empty staves per section, bars with notes / slashes / repeat signs per staff, chord symbols per bar (concert pitch), time, key and tempo changes; from a part's tab, put together from the parts |
| `proofread_score(start_measure=None, end_measure=None, staves=None, comments="warnings")` | likely mistakes in the wind parts (notes against the chord or a doubling, marks that differ in a section, mute changes, breath, range), reported and written as red comments under the notes, main score only; `comments="none"` only reports |
| `write_comments(comments, clear=False)` | red comments at given notes, or remove them all (before printing the score) |
| `get_selection` | current range (staves + measures) or selected elements |
| `read_passage(staff, start_measure, end_measure, voice=None)` | notes in concert pitch (`"Bb4"`), positions and durations as fractions of a whole note, ties, tuplets, articulations, fermatas and slurs, the chord symbols of the range (concert pitch, parsed), and the staff's dynamics, hairpins and texts |
| `write_passage(staff, start_measure, end_measure, events, voice=1, mode, slurs=None)` | writes one staff/voice over whole measures (gaps become rests), with articulations (accent, marcato, tenuto, staccato, staccatissimo; falls, doits, plops, scoops on MuseScore 4.7, or on 4.6 in a score without parts, else returned in `add_by_hand`), fermatas, tuplets (`"tuplet": "3:2"`, written values as `read_passage` gives them) and slurs (`slurs`, first note to start of the last note), as **one undo step**; refuses anything it can't write exactly; returns the read-back and whether it matches |
| `write_chord_symbols(staff, start_measure, end_measure, symbols, mode="merge", play=None)` | chord symbols given in concert pitch, parsed first (unreadable ones refused), entered at written pitch when Concert Pitch is off; one undo step; read back |
| `write_dynamics(staves, start_measure, end_measure, marks, mode="merge")` | dynamics (`pppp`…`ffff`, `fp`, `sf`, `sfz`, `sffz`, `rfz`, `fz`) and cresc/dim hairpins on several staves at once, one undo step; read back |
| `write_text(staves, start_measure, end_measure, marks, mode="merge", system=False)` | staff text ("Solo", "Soli", "To Flgn."...) on several staves, one undo step; mutes and "Open" on brass also change playback; `system=True` for the whole band ("Swing"): once above the score and in every part; read back |
| `write_section(start_measure, end_measure, parts, mode)` | writes several staves (or voices) over the same bars, same event format as `write_passage`, all checked first and written as **one undo step** (e.g. a whole voiced section); returns the read-back per part |
| `copy_passage(src_staff, dst_staves, start_measure, end_measure, interval="P1", mode, voice=1, range_check="refuse")` | copies a staff's notes (spelling, ties, tuplets, articulations, fermatas, slurs) to other staves, transposed by a spelled interval (`"-P8"`, `"+M3"`), as **one undo step**; refuses notes outside a destination instrument's range (`config/instruments.yaml` → `config/ranges.yaml`) unless `range_check="warn"`; dynamics and chord symbols are not copied |
| `add_measures(count)` | appends 1–200 empty measures at the end of the score (time signature in effect there), one undo step; reports the new measure numbers |
| `insert_measures(before_measure, count)` | inserts 1–200 empty measures before a measure, score and parts, one undo step; removes ties over the insertion point, and reports the new numbers and what happened to the signs, slurs and hairpins found there |
| `apply_structure(sections, labels)` | lays out a tune's form before writing: fits the bar count (appends, or removes empty bars at the end), double barline after each section, final barline at the end, rehearsal marks (given names or A, B, C...), repeats with or without endings, segno / coda / fine and D.C. / D.S. jumps, one undo step; reports each section's measures |
| `get_part_layout(parts=None)` | checks the parts before export, read only: line and page breaks, page turns, choruses, rests, time signatures that don't match the tempo or the bars, section bar numbers, chord symbols that differ, texts drawn across the staff lines (parts and conductor's score); proposes breaks and says whether the parts are ready (`config/layout.yaml`) |
| `hide_chords_on_rests(staves=None, start_measure=None, end_measure=None)` | makes chord symbols over rests invisible (winds: always; rhythm section: more than 4 bars), one undo step |
| `place_chord_symbols()` | shows chord symbols only where they are read: conductor's score on the piano and the lead sax, wind parts over slashes (solos, fills); one undo step |
| `regroup_rests(staves=None, start_measure=None, end_measure=None)` | regroups rests by beat and gives silent bars one full-measure rest, one undo step; notes are never touched |
| `title_sections(titles=None)` | a boxed letter on the first barline of each section and its title beside it, in the score and the parts; names found in the boxes become titles; one undo step |
| `remove_repeated_texts()` | takes out of the staff texts what the system text or the title at the same place already says ("Swing, congas" beside "Swing, laid back" becomes "congas"); one undo step |
| `unify_notation()` | writes the same thing the same way in the score and the parts: capitals and mute names in texts, `C-7`, `C07`, `Co7` and `C^` for minor, half-diminished, diminished and major seventh chords, alterations in parentheses (`G7sus4(b9)`, a sus chord with them not stacked), stacked "+" and "o" as "+/o" or "o/+" (`texts` and `chords` in `config/layout.yaml`); one undo step |
| `simplify_keys()` | in the parts of transposing instruments, removes double sharps and flats, and where MuseScore replaced the written key by its enharmonic, spells notes and chord symbols to match (E7, not Fb7); reports keys of 7 sharps or flats, to change by hand; concert pitch never changes; one undo step |
| `announce_mutes()` | brass: "To cup", "To Harmon"... on the first rest after the last notes without that mute, in the score and the parts; reports mutes with no rest to put them in; one undo step |
| `write_fills(lengths?)` | "fill" in a wind part: shows its chord symbols and puts slashes on its empty beats, in the score and the part; one undo step |
| `match_section_pages()` | gives the parts of a section (saxes, trumpets, trombones) the same pages and lines where it works; one undo step per part |
| `align_sections()` | puts the section letters of a line at the same height, widening rests under long titles, and tells which titles to shorten; one undo step |
| `prepare_conductor(paper=None)` | lays out the main score for the conductor: A3 landscape (or `"A4"`), two-sided with the title on page 1, one system per page, page turns at section ends, every bar numbered above the top staff and the piano; texts dragged onto the staff get their normal distance; one undo step |
| `piano_staves()` | puts piano parts on one treble staff, with the bass staff only on lines where the left hand is written; slashes doubled in both staves become rests in the bass staff; one undo step |
| `use_common_time()` | draws 4/4 as C and 2/2 as a barred C in the score and the parts, once you agree; one undo step |
| `use_fonts()` | puts the score and all its parts in the fonts of `config/layout.yaml` (Petaluma by default, chord symbols included) stacks chord alterations and lowers the bass of slash chords; one undo step, 15 to 20 s on a big band chart |
| `hide_texts_on_rests(parts=None)` | in the parts, hides system texts ("to Latin") over rests, except at section starts, so that the rests regroup; one undo step |
| `texts_below_staff(parts=None)` | in the parts, moves style, mute and technique texts below the staff (in the drum kit, system texts only); section titles stay above; one undo step |
| `number_measures(parts=None)` | in every part, shows measure numbers at section starts, every 4 bars from there (or as set in your preferences) and at entries after a rest, and hides the others; one undo step |
| `number_section_bars(parts=None, start_measure=None, end_measure=None)` | in the rhythm section parts, numbers repeated bars (repeat signs, slashes) within their section, above the staff and centered on the bar; one undo step |
| `apply_part_layout(part, breaks="auto", mode="keep")` | writes line and page breaks in one part, one undo step; `"auto"` tries layouts in MuseScore and keeps the best by the rules in SPECS.md |
| `undo` | one step back in MuseScore (removes a whole `write_passage` or `write_section`) |
| `get_preferences()` / `set_preferences(...)` | your fonts, chord-symbol style, measure-number interval, export steps to skip, conductor's paper, bars per page and chord staves, and target style, stored outside the repo (see "First use"); `get_preferences` also describes the style in effect, which the export skill shows on its first run |
| `validate_voicings(proposal)` | checks a voicing sequence without touching the score, voices given by staff index or by instrument: ranges, low-interval limits, crossings, spacing, avoid/foreign notes, minor 9ths, doublings, and each voice as a line (leaps, spelling, contour); with several sections, also isolated unisons between them, voices above the lead and low doubled tensions; reports the technique and degrees per slice |

Also exposed: the resource `musescore-bridge://arranging-rules`
([docs/arranging-rules.md](arranging-rules.md): workflow, techniques,
approach tones, tension substitution, registers, line writing, report
format; re-read at every request, edit it freely) and the prompt `harmonize`
(lead staff, measures, target staves, wishes).

## First use: your preferences

In Claude Code, run `/setup` (the [setup](../.claude/skills/setup/SKILL.md) skill). It checks
the connection to MuseScore, then asks for:

- the fonts: Petaluma (handwritten, two fonts to install, see "Fonts" below),
  MuseJazz (handwritten, comes with MuseScore) or Leland and Edwin (engraved,
  MuseScore's default);
- the chord symbols: jazz (C-7, C^, C07, Co7), standard (Cm7, Cmaj7, Cm7(b5),
  Cdim7) or as you type them;
- measure numbers in the parts: every 2, 4 or 8 bars;
- export steps to skip (fills, chord-symbol placement, mutes announced on rests,
  texts below the staff, section bar numbers, piano on one staff);
- the conductor's score: its paper (A3 or A4), bars per page (4 to 12) and which
  staves show chord symbols;
- your target music style ("big band swing", "latin jazz"...), given to Claude
  with the arranging rules.

They are stored in `~/.musescore-bridge/preferences.yaml` (Windows:
`%USERPROFILE%\.musescore-bridge\preferences.yaml`), outside the repository, so
updating the tool keeps them. Everything else comes from `config/`. Run `/setup`
again to change them, or edit the file. The open score only changes when the
export skill (or `use_fonts`, `unify_notation`...) runs.

Without `/setup`, the first "prepare for individual export" lists the style it
will apply, for the parts and for the conductor's score, and asks whether to
keep it or change some settings. The answer is saved in the same file
(`export_style_confirmed: true`), and later runs only say which file they use.

## Preparing the parts for export

In Claude Code, "prepare for individual export" runs the skill
[prepare-for-individual-export](../.claude/skills/prepare-for-individual-export/SKILL.md):

1. in the main score and the parts, hides chord symbols over rests, regroups
   rests, puts a letter and a title on each section, removes repeated texts,
   writes texts, chord symbols and +/o signs the same way everywhere, announces mutes on the rests before them, makes the
   written keys and enharmonics of transposing instruments easy to read, and sets
   the fonts;
2. puts texts (style, mutes...) below the staff in every part, shows measure numbers in every part (section starts, every 4 bars,
   entries after a rest), and numbers the repeated bars of the rhythm section
   parts within each section, above the staff;
3. writes line and page breaks in the parts that need them, keeping yours:
   single-sided, two pages on the stand, 8 slash or repeat bars to a line;
4. checks everything again and says whether the parts can be exported, what is
   left to fix by hand (chord symbols that differ, for example), and how many
   undos take it all back. It never exports, saves or prints.

Before: create the parts (**Parts → Open all**), then click the main score's
tab: the first step changes the main score, which a
plugin can't reach from a part's tab. The tools that only change parts work
from any tab. The rules are in SPECS.md ("Part layout checker"), the thresholds in
`config/layout.yaml`. Claude Code finds the skill when it runs in this repo;
to use it from another folder, copy the skill's folder to `~/.claude/skills/`.

### Fonts

The default is Petaluma. MuseScore comes with its music symbols only. Install
two more fonts on each computer where the score is opened; exported PDFs
contain them, so the players don't need them:

- **Petaluma Script** (free, from Steinberg): the letters.
- **Bandstand Text**, in this repo ([fonts/](../fonts/)): the signs inside texts
  and chord symbols. It is Petaluma Text by Steinberg with bigger circles,
  flats and sharps and a higher minus sign, under the same SIL Open Font
  License.

1. Download `PetalumaScript.otf` from
   <https://github.com/steinbergmedia/petaluma> (folder `redist/otf`), and take
   [BandstandText.otf](../fonts/BandstandText.otf) here.
2. Windows: right-click each file, **Install**. Linux: copy them to
   `~/.local/share/fonts` and run `fc-cache`.
3. Restart MuseScore.

For other fonts, change `fonts` in `config/layout.yaml`.

## Conventions

Measure numbers as shown in MuseScore (a leading pickup is 0),
staves 0-based as listed by `get_score_info`, voices 1–4.

## Requirements

- Windows 11 or Linux (paths below are for Windows; Linux equivalents are given where they differ)
- MuseScore Studio **4.6.x or 4.7.x** (tested: 4.6.5 portable on Windows, 4.7.7 AppImage on Linux)
- Python 3.13+

## Install

### 1. Python server

From the repo root, in PowerShell:

```powershell
python -m venv server\.venv
server\.venv\Scripts\python -m pip install -e "server[dev]"
server\.venv\Scripts\python -m pytest        # protocol tests, no MuseScore needed
```

This installs the `musescore-bridge` command at
`server\.venv\Scripts\musescore-bridge.exe`.

On Linux:

```bash
python3 -m venv server/.venv
server/.venv/bin/python -m pip install -e "server[dev]"
server/.venv/bin/python -m pytest
```

The command is then `server/.venv/bin/musescore-bridge`: use its full path in
step 4.

### 2. MuseScore plugin

1. Create the folder `%USERPROFILE%\Documents\MuseScore4\Plugins\musescore-bridge\`
   (Linux: `~/Documents/MuseScore4/Plugins/musescore-bridge/`)
   and copy `plugin\musescore-bridge.qml` into it. (If you changed the plugins
   folder in MuseScore, use **Edit → Preferences → Folders → Plugins** instead.)
2. Restart MuseScore, then **Plugins → Manage plugins** → enable **MuseScore Bridge**.
3. Run it: **Plugins → MuseScore Bridge**. A small window opens and the status
   line turns green: `Listening on port 8765 (MuseScore 4.6.5)`.
   **Open your score first, then start the bridge**: started with no score
   open, it makes MuseScore refuse commands such as Concert Pitch or note
   input for the rest of the session. The window is a
   small status strip (dot, state, request count); enlarge it to see the
   message log. Keep it open, and click the score before using shortcuts
   (the window takes keyboard focus). Scores opened while the bridge runs
   don't get their tab selected automatically: click the tab.

After editing the `.qml`, copy it again and restart MuseScore (or disable and
re-enable the plugin).

### 3. Windows firewall (important)

MuseScore's WebSocket API listens on **all network interfaces**, not only on
localhost, and a plugin cannot change that. The first time
the plugin runs, Windows Defender Firewall asks whether to allow MuseScore on
the network: **untick both boxes and click Cancel**. The bridge keeps working,
because the firewall does not filter localhost traffic. Other machines can no
longer reach the port.

If you allowed it by mistake, add a block rule (PowerShell as administrator):

```powershell
New-NetFirewallRule -DisplayName "MuseScore 4.6.5 portable - block inbound" `
  -Direction Inbound -Action Block `
  -Program "C:\path\to\MuseScore\bin\MuseScore4.exe"
```

and remove the "allow" rules for MuseScore in *Windows Defender Firewall with
Advanced Security → Inbound Rules*.

### 4. Register the MCP server

**Claude Code** (from any terminal, available in all projects):

```powershell
claude mcp add --scope user musescore-bridge -- C:\path\to\claude-score\server\.venv\Scripts\musescore-bridge.exe
```

Or add it per project in a `.mcp.json` at the project root:

```json
{
  "mcpServers": {
    "musescore-bridge": {
      "command": "C:\\path\\to\\claude-score\\server\\.venv\\Scripts\\musescore-bridge.exe"
    }
  }
}
```

**Claude Desktop**: *Settings → Developer → Edit Config* opens
`claude_desktop_config.json`. Add the same `mcpServers` entry, then restart
Claude Desktop.

Check: ask Claude to "ping MuseScore". It should report the MuseScore version
and the open score's title.

## Musical configuration (yours to edit)

| File | Content |
|---|---|
| `config/ranges.yaml` | practical and extreme ranges per instrument, **concert pitch**, plus tone-colour zones (weak, thin, hard to play soft...) with severities by context: soft dynamic, lead voice, bottom voice. Source: [Evan Rogers, big band instrumentation](https://www.evanrogersmusic.com/blog-contents/big-band-arranging/instrumentation) |
| `config/low_interval_limits.yaml` | lowest acceptable lower note per interval |
| `config/instruments.yaml` | which `ranges.yaml` instrument a staff is: MuseScore instrument id, then staff-name rules (trumpet 1 / "Lead" = lead trumpet, trombone 4 = bass trombone) |
| `config/validator.yaml` | leap sizes, short-note threshold, unisons and doublings between sections, severity of each check |
| `config/layout.yaml` | parts: page turns, bars per line, lines per page, words that mark a chorus, instruments counted as winds or rhythm section |

Ranges, low-interval limits and the low doubled tension limit (E3) were confirmed on 2026-12-10.
They are read at each call: no restart needed.

## Security

Every request carries a shared secret from `%USERPROFILE%\.musescore-bridge\token`,
created by the MCP server; the plugin rejects requests without it. Delete
the file to rotate the secret.

## Configuration

| Setting | Where | Default |
|---|---|---|
| Port | `serverPort` at the top of `musescore-bridge.qml`, and `MUSESCORE_BRIDGE_PORT` env var for the server | 8765 |
| Debug log (server) | `MUSESCORE_BRIDGE_DEBUG=1` env var: every WebSocket message goes to stderr | off |
| Debug log (plugin) | `debug` property in the `.qml`: every message shows in the plugin window | on |

To set env vars for Claude Code: `claude mcp add ... -e MUSESCORE_BRIDGE_DEBUG=1 -- ...`,
or an `"env": {...}` object next to `"command"` in the JSON configs.

## Debugging

- **Plugin window**: shows status and, in debug mode, every request (`<-`) and
  reply (`->`). It's the most reliable view of what the plugin receives.
- **MuseScore log files**: `%LOCALAPPDATA%\MuseScore\MuseScore4\logs\` (portable install: `Data\settings\logs\` in its folder).
  Plugin messages are logged at debug level, which release builds don't write by
  default. Start MuseScore with debug logging from a terminal:
  ```powershell
  & "C:\Program Files\MuseScore 4\bin\MuseScore4.exe" -d
  ```
  then search the newest `MuseScore_*.log` for `musescore-bridge`. With `-d`,
  every plugin log line is there, along with MuseScore's own
  `WebSocketServerApi` lines (connections, messages sent). Without `-d`,
  none of them are.
- **Server side without Claude**:
  ```powershell
  & "C:\path\to\claude-score\server\.venv\Scripts\python.exe" -c "import asyncio; from musescore_bridge.client import BridgeClient; print(asyncio.run(BridgeClient().request('ping')))"
  ```
- **Port check**: `netstat -ano | findstr :8765` (should be `LISTENING` while
  the plugin window is open).

## Development notes

- The server is installed in editable mode: Python changes need **no
  reinstall**, only a restart of the MCP server (in VS Code: *Developer:
  Reload Window*). Reinstalling (`pip install -e`) while Claude Code is
  running fails on Windows because `musescore-bridge.exe` is locked; it's
  only needed after changing dependencies or entry points in `pyproject.toml`.
- Plugin changes: copy the `.qml` to the plugins folder and **restart
  MuseScore**. The running server keeps the old code until then.
- Live checks on Linux, in a separate MuseScore on a virtual display (your own
  session is not touched; needs `xvfb` and `xdotool`):
  `server/.venv/bin/python tests/live/harness.py run tests/live/check_m19.py --score tests/fixtures/m19_parts.mscz --parts`.
- Regenerate the M1 fixture: `server\.venv\Scripts\python tests\fixtures\make_m1_read.py`.

## About the design notes

Comments in the code and in SPECS.md refer to design decisions by number
(D1, D2...). The design log they point to is not published; the comments
around each reference say what was decided and why.

## Credits

The unattended test harness (`tests/live/harness.py`: throwaway home,
first-launch preferences, Xvfb + xdotool) follows the approach of
tskovlund/mcp-score's `scripts/musescore_harness.py`, same license.

The plugin's WebSocket bootstrap is adapted from
[tskovlund/mcp-score](https://github.com/tskovlund/mcp-score),
MIT License, Copyright (c) 2026 Thomas Skovlund Hansen.

Adding voltas, markers and jumps from the plugin follows
[ghchen99/mcp-musescore](https://github.com/ghchen99/mcp-musescore),
MIT License, Copyright (c) 2025 George Chen.

The voicing techniques in the [arranging rules](arranging-rules.md) (close, drop 2, drop 3, drop 2 & 4,
five-part with doubled lead, spreads, clusters, quartal and "So What" voicings),
the chromatic, diatonic, dominant and parallel approaches, chord-tone
substitution and avoid notes are based on Evan Rogers' big band arranging
series: ["Voicings (Part 1)"](https://www.evanrogersmusic.com/blog-contents/big-band-arranging/voicings-part1), ["Voicings (Part 2)"](https://www.evanrogersmusic.com/blog-contents/big-band-arranging/voicings-part2), ["Open Voicings"](https://www.evanrogersmusic.com/blog-contents/big-band-arranging/open-voicings) and ["Jazz Harmony"](https://www.evanrogersmusic.com/blog-contents/big-band-arranging/jazz-harmony). The instrument ranges and tone
registers (`config/ranges.yaml`) come from its ["Instrumentation"](https://www.evanrogersmusic.com/blog-contents/big-band-arranging/instrumentation) post.
Planing, constant structures, the Ravel-like colour and the workflow with the
bridge's tools were added here; the rest summarizes common big band arranging
practice.
