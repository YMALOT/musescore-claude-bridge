# MuseScore Bridge for Claude

*English · [Français](README.fr.md)*

### Make professional-grade charts faster.

**Build** the form, **arrange** the lines, **voice** the sections, **deliver** the parts.

Ask Claude, in plain words, to lay out a form, voice a section, proofread the
parts or get them ready to print, and watch it happen in the score you have
open in MuseScore Studio. You keep the musical decisions; Claude does the
clicking.

<!-- Demo: an animated GIF of a request and the score updating goes here
     (docs/media/demo.gif). -->

**[Get started](docs/getting-started.md)** · [Sample prompts](docs/sample-prompts.md) · [Reference](docs/reference.md)

Built for **big band charts**: arranging, copying parts, getting a chart ready
for rehearsal. Much of it works for any ensemble. Free and open source, runs on
your own computer, for MuseScore Studio 4.6 and 4.7.

## What it takes off your plate

**"Setting up the form is a hundred clicks."**
*"Intro 8, AABA 32, solos, out chorus, coda"* gives you the bars, double bars,
rehearsal letters, repeats, endings and D.S. al Coda in one step.

**"Voicing four trumpets over sixteen bars takes me an evening."**
Give Claude the lead line and the technique (four-way close, drop 2, spreads...).
It proposes voicings, checks each note against the instrument's range, the
low-interval limits, voice crossings and line writing, explains its choices,
and writes every part at once.

**"I find the wrong notes at rehearsal."**
*"Proofread the saxes"* marks likely mistakes as red comments under the notes:
a note that clashes with the chord, marks that differ inside a section, a
forgotten mute change, a note out of range.

**"Copying parts is hours of cleanup after the music is done."**
One request, *"prepare for individual export"*, runs the whole copyist's
checklist: chord symbols only where they are read, rests regrouped by the beat,
mutes announced on the rests before them ("To cup"), readable keys for
transposing instruments, measure numbers, line and page breaks with sensible
page turns, and a landscape conductor's score. It ends with what is left to fix
by hand.

**"I keep transposing in my head."**
You and Claude always talk in concert pitch. The bridge handles the transposing
instruments.

## Use cases

- **Arranging a shout chorus.** Write the lead line, ask for the brass voicings
  under it, listen, ask for drop 2 on the long notes instead, keep what works.
- **Rehearsal tomorrow.** The score is finished at 11 pm. Ask for the parts to
  be prepared, read the short list of what is left, export.
- **Transcribing a recording.** Lay out the form first, enter the lines, then
  ask *"who plays where in the second chorus?"* or *"read me the bass line in
  bars 49–56"* to check your work.
- **Checking a copyist's or a student's parts.** Proofread the whole score and
  go through the red comments one by one.
- **Making a band's library consistent.** Same fonts, chord-symbol style and
  measure numbering in every chart, set once in your preferences.

More, with the exact wording that works: **[Sample prompts](docs/sample-prompts.md)**.

## You stay in control

- **Every change is one undo step.** Ctrl+Z in MuseScore, or ask Claude to undo.
- **Nothing is saved, exported or printed** unless you do it.
- **Voicings are suggestions to judge by ear**, not a copy of any published
  arrangement. Every choice is reported so you can check it.
- **Your rules, not ours.** Instrument ranges, low-interval limits and layout
  rules live in [`config/`](config/) and are yours to adjust.
- **Everything runs on your computer.** MuseScore and the bridge talk over
  localhost only, protected by a secret token.

## How it works

```
Claude ──MCP──▶ MuseScore Bridge server (Python) ──localhost──▶ plugin inside MuseScore
```

A small plugin inside MuseScore receives the requests. The server is an
[MCP](https://modelcontextprotocol.io) server that gives Claude about forty
tools. Use it from Claude Code (recommended: it runs the guided workflows) or
Claude Desktop, on Windows 11 or Linux.

## Documentation

- **[Getting started](docs/getting-started.md)**: requirements, install, first
  use, fonts, day-to-day tips.
- **[Sample prompts](docs/sample-prompts.md)**: what to ask, and how.
- **[Arranging rules](docs/arranging-rules.md)**: the voicing workflow Claude
  follows.
- **[Reference](docs/reference.md)**: every tool, configuration, debugging.
- [SPECS.md](SPECS.md): what each tool does and every rule it follows.
- [TESTING.md](TESTING.md): hand tests in MuseScore.

> Not affiliated with MuseScore or Anthropic.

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
