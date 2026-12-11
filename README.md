# MuseScore Bridge for Claude

*English · [Français](README.fr.md)*

Work on your scores with Claude, right inside MuseScore Studio.

MuseScore Bridge connects Claude (in Claude Code or Claude Desktop) to the score
you have open in MuseScore Studio 4.6 or 4.7. Claude can read what is written,
write notes, chord symbols and texts, check your parts, and lay out parts and
the conductor's score for printing. It was built for **big band charts**
(arranging, copying parts, getting a chart ready for rehearsal), and much of
it works for any ensemble.

Every change Claude makes is a single step you can undo in MuseScore. Nothing
is saved, exported or printed unless you do it yourself.

> Not affiliated with MuseScore or Anthropic. Everything runs on your
> computer: MuseScore and the bridge talk over localhost only.

## What you can ask

**Arrange**
- *"Harmonize the lead trumpet in bars 17–24 for the four trumpets, four-way close,
  drop 2 on the long notes."* Claude proposes voicings, checks them against each
  instrument's range, low-interval limits, voice crossings and line writing, then
  writes them all in one go.
- *"Copy the alto line to the tenor an octave lower, from bar 33 to 40."*
- *"Lay out the form: intro 8, AABA 32, solos, out chorus, coda."* Letters, double
  bars, repeats and endings.

**Write and fix**
- Notes with articulations, slurs and tuplets; chord symbols, dynamics and hairpins;
  texts such as "Solo", "Cup mute", "Swing", on one or many staves.
- *"Proofread the saxes."* Likely mistakes (a wrong note against the chord, marks
  that differ inside a section, a missing mute change, notes out of range) show
  up as red comments under the notes, ready to check.

**Get the parts ready to print**
- *"Prepare for individual export."* One request runs a whole checklist: chord
  symbols only where they are read, rests regrouped by the beat, section letters
  and titles, mutes announced on the rests before them ("To cup"), readable keys
  for transposing instruments, measure numbers, texts kept off the staff lines,
  line and page breaks with sensible page turns, and a landscape conductor's score
  with every bar numbered. At the end it tells you whether the parts are ready
  and lists what is left to fix by hand.

**Look things up**
- *"Who plays where in the second chorus?"* or *"Read me the bass line in bars
  49–56."* All pitches are given in concert pitch, spelled (Bb4, F#3).

More examples, with what to say exactly (how to describe a form with repeats,
endings and a D.S. al Coda, for instance): **[Sample prompts](docs/sample-prompts.md)**.

## How it works

```
Claude ──MCP──▶ MuseScore Bridge server (Python) ──localhost──▶ plugin inside MuseScore
```

A small plugin runs inside MuseScore and receives the requests. The server is an
[MCP](https://modelcontextprotocol.io) server that gives Claude about forty tools
(listed in the [reference](docs/reference.md)). A secret token on your computer
makes sure only your server can talk to the plugin.

## Requirements

- MuseScore Studio **4.6** or **4.7**
- Python **3.13** or newer
- Claude Code (recommended: it runs the guided workflows) or Claude Desktop
- Windows 11 or Linux (macOS is untested)

## Install

### 1. Get the code and install the server

```bash
git clone https://github.com/YMALOT/musescore-claude-bridge.git
cd musescore-claude-bridge
python3 -m venv server/.venv
server/.venv/bin/python -m pip install -e "server[dev]"
```

On Windows (PowerShell), use `python` and `server\.venv\Scripts\python` instead.
This installs the `musescore-bridge` command in `server/.venv/bin/` (Windows:
`server\.venv\Scripts\musescore-bridge.exe`).

### 2. Install the MuseScore plugin

1. Copy `plugin/musescore-bridge.qml` into a new folder `musescore-bridge` inside
   MuseScore's plugins folder: `Documents/MuseScore4/Plugins/` (see
   **Edit → Preferences → Folders** if you changed it).
2. Restart MuseScore, open **Plugins → Manage plugins** and enable **MuseScore Bridge**.

### 3. Windows only: keep MuseScore off the network

The first time the plugin runs, Windows asks whether MuseScore may use the
network. **Untick both boxes and click Cancel.** The bridge keeps working on your
own computer, and nobody else can reach it. (Details in the
[reference](docs/reference.md#3-windows-firewall-important).)

### 4. Tell Claude about the server

In Claude Code, with the full path to the command from step 1:

```bash
claude mcp add --scope user musescore-bridge -- /path/to/musescore-claude-bridge/server/.venv/bin/musescore-bridge
```

In Claude Desktop: **Settings → Developer → Edit Config**, add the same command
under `mcpServers` (example in the [reference](docs/reference.md#4-register-the-mcp-server)),
and restart Claude Desktop.

## First use

1. Open a score in MuseScore, **then** start the bridge: **Plugins → MuseScore
   Bridge**. A small window shows a green light. Keep it open while you work.
2. In Claude Code, start a session in the folder where you cloned the bridge
   and type **`/setup`**. Claude checks the connection and asks for your
   preferences:
   - **fonts**: handwritten jazz (Petaluma or MuseJazz) or engraved (Leland);
   - **chord symbols**: jazz (C-7, C^, C07) or standard (Cm7, Cmaj7, Cm7(b5));
   - **measure numbers** in the parts: every 2, 4 or 8 bars;
   - **steps to skip** when preparing parts (fills, mutes announced on rests...);
   - **the conductor's score**: A3 or A4, bars per page, and which staves show
     chord symbols;
   - **your style** ("big band swing", "latin jazz"...), used when Claude voices
     a passage.

   They are stored in `~/.musescore-bridge/preferences.yaml`, outside the code, so
   updates keep them. Run `/setup` again at any time to change them. If you
   skip `/setup`, the first "prepare for individual export" shows the style it
   will apply to the parts and the conductor's score, and asks whether to
   change it; your answer is saved the same way.
3. Ask Claude to "ping MuseScore": it answers with the MuseScore version and your
   score's title. You're ready.

## Day-to-day tips

- **Open the score before starting the bridge.** Started with no score open, the
  plugin makes MuseScore refuse some commands until you restart it.
- **Click the score before using keyboard shortcuts**: the bridge window takes the
  keyboard focus.
- **Changed your mind?** Press Ctrl+Z (Cmd+Z) in MuseScore, or ask Claude to undo.
  Each request is one undo step (laying out the parts takes one step per part).
- **Before preparing parts**, create them in MuseScore (**Parts → Open all**) and
  click the main score's tab.
- The two guided workflows, `/setup` and "prepare for individual export", are
  Claude Code skills. They are found when Claude Code runs in this folder. To use
  them from anywhere, copy the folders in `.claude/skills/` to `~/.claude/skills/`.
  In Claude Desktop, ask for the tools directly.

## Fonts

With the Petaluma choice (the default), install two free fonts on each computer
where you open the score. Exported PDFs include them, so players don't need them.

- **Petaluma Script**, from Steinberg: `PetalumaScript.otf` in
  <https://github.com/steinbergmedia/petaluma> (folder `redist/otf`).
- **Bandstand Text**, in this repository: [fonts/BandstandText.otf](fonts/BandstandText.otf).
  It is Steinberg's Petaluma Text with bigger flats, sharps and circles for chord
  symbols, under the same SIL Open Font License.

Windows: right-click each file, **Install**. Linux: copy them to
`~/.local/share/fonts` and run `fc-cache`. Then restart MuseScore. MuseJazz and
Leland come with MuseScore and need nothing.

## Good to know

- Claude's voicings are **suggestions to judge by ear**, not a reconstruction of
  any published arrangement. Every choice is reported so you can check it.
- Instrument ranges, low-interval limits and layout rules live in [`config/`](config/)
  and are yours to adjust; they are read at every request.
- Transposing instruments are handled for you: you and Claude always talk in
  concert pitch.
- Only MuseScore Studio 4.6 and 4.7 are supported: the plugin system changed
  between versions.

## Learn more

- [Reference](docs/reference.md): every tool, full installation, configuration, debugging.
- [SPECS.md](SPECS.md): what each tool does and every rule it follows.
- [TESTING.md](TESTING.md): hand tests in MuseScore.
- [Sample prompts](docs/sample-prompts.md): what to ask, and how.
- [Arranging rules](docs/arranging-rules.md): the voicing workflow Claude follows
  ([in French](docs/arranging-rules.fr.md)).

## Credits

The plugin's WebSocket bootstrap is adapted from
[tskovlund/mcp-score](https://github.com/tskovlund/mcp-score),
MIT License, Copyright (c) 2026 Thomas Skovlund Hansen. The unattended test
harness (`tests/live/harness.py`) follows the approach of its
`scripts/musescore_harness.py`, same license.

Adding voltas, markers and jumps from the plugin follows
[ghchen99/mcp-musescore](https://github.com/ghchen99/mcp-musescore),
MIT License, Copyright (c) 2025 George Chen.

The voicing techniques in the [arranging rules](docs/arranging-rules.md) (close, drop 2, drop 3, drop 2 & 4,
five-part with doubled lead, spreads, clusters, quartal and "So What" voicings),
the chromatic, diatonic, dominant and parallel approaches, chord-tone
substitution and avoid notes are based on Evan Rogers' big band arranging
series: ["Voicings (Part 1)"](https://www.evanrogersmusic.com/blog-contents/big-band-arranging/voicings-part1), ["Voicings (Part 2)"](https://www.evanrogersmusic.com/blog-contents/big-band-arranging/voicings-part2), ["Open Voicings"](https://www.evanrogersmusic.com/blog-contents/big-band-arranging/open-voicings) and ["Jazz Harmony"](https://www.evanrogersmusic.com/blog-contents/big-band-arranging/jazz-harmony). The instrument ranges and tone
registers (`config/ranges.yaml`) come from its ["Instrumentation"](https://www.evanrogersmusic.com/blog-contents/big-band-arranging/instrumentation) post.
Planing, constant structures, the Ravel-like colour and the workflow with the
bridge's tools were added here; the rest summarizes common big band arranging
practice.

## License

MIT: see [LICENSE](LICENSE).
