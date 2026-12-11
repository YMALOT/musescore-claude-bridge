# Getting started

*English · [Français](getting-started.fr.md)*

Install MuseScore Bridge, connect it to Claude and set your preferences.

Back to the [overview](../README.md).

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
[reference](reference.md#3-windows-firewall-important).)

### 4. Tell Claude about the server

In Claude Code, with the full path to the command from step 1:

```bash
claude mcp add --scope user musescore-bridge -- /path/to/musescore-claude-bridge/server/.venv/bin/musescore-bridge
```

In Claude Desktop: **Settings → Developer → Edit Config**, add the same command
under `mcpServers` (example in the [reference](reference.md#4-register-the-mcp-server)),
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
- **Bandstand Text**, in this repository: [fonts/BandstandText.otf](../fonts/BandstandText.otf).
  It is Steinberg's Petaluma Text with bigger flats, sharps and circles for chord
  symbols, under the same SIL Open Font License.

Windows: right-click each file, **Install**. Linux: copy them to
`~/.local/share/fonts` and run `fc-cache`. Then restart MuseScore. MuseJazz and
Leland come with MuseScore and need nothing.

## Next

- [Sample prompts](sample-prompts.md): what to ask, and how.
- [Reference](reference.md): every tool, configuration and debugging.
