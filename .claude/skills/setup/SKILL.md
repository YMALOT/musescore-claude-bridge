---
name: setup
description: First-time setup of the MuseScore bridge, or a change of personal preferences. Checks the connection to MuseScore, then asks for the fonts (handwritten Petaluma or MuseJazz, engraved Leland), the chord-symbol style (jazz C-7 C^, standard Cm7 Cmaj7, or as typed), how often measure numbers appear, the export steps to skip, the conductor's paper, bars per page and which staves show chord symbols there, and the target music style, and stores them outside the repository for every score. Use when the user says "setup", "set up the bridge", "first use", "change my preferences", "use standard chord symbols", "change the fonts" or "I play latin jazz".
---

# Setup

Uses the musescore-bridge tools `get_preferences`, `set_preferences` and `ping`.
Nothing in the open score changes here: the preferences apply from the next
`use_fonts`, `unify_notation`, `place_chord_symbols` and `prepare_conductor`
(the export skill runs them all).

## Steps

1. `get_preferences()`. If `problems` is not empty, say what is wrong in the
   file (`file`), then go on: the answers below replace those values.
2. `ping()`. If it fails, the bridge isn't running: point to README.md
   ("Install", steps 2 and 4), and go on: preferences need no MuseScore.
3. Ask, in one round of questions, each with the current value (`in_effect`)
   first and marked "(current)", the descriptions from `choices`:
   - **Fonts** (`fonts`): petaluma, musejazz, leland.
   - **Chord symbols** (`chord_style`): jazz, standard, as_typed. Show an
     example of each: C-7, C^, C07, Co7 / Cm7, Cmaj7, Cm7(b5), Cdim7.
   - **Chord symbols in the conductor's score** (`conductor_chords`):
     piano_and_lead_sax, piano, piano_and_guitar.
   - **Paper of the conductor's score** (`conductor_paper`): A3, A4.
   - **Bars per page in the conductor's score** (`conductor_bars_per_page`):
     4 to 12.
   - **Measure numbers in the parts** (`measure_numbers_every`): 2, 4, 8.
   - **Export steps to skip** (`steps_off`, several or none): from `choices`.
   Then ask for the **target music style** in a few words ("big band swing",
   "latin jazz", "funk horn section"), with the current one if set, and an
   option to leave it unset.
   Only ask about what the user wants to change when they named it ("use
   standard chord symbols": just that one).
4. `set_preferences(...)` with the answers that differ from what is stored,
   and `export_style_confirmed=true` (the export skill then stops asking
   about the style on its first run).
   A refused value (`bad_preference`): say why and ask again.
5. Fonts: with petaluma, the user installs Petaluma Script and Bandstand Text
   on each computer where scores are opened (README.md, "Fonts"), then restarts
   MuseScore. musejazz and leland come with MuseScore.
6. Report: what is stored and where (`file`), what changed, and when it takes
   effect: in the open score only after the export skill runs again (or
   `use_fonts`, `unify_notation`, `place_chord_symbols`, `prepare_conductor`
   on their own; measure numbers through `number_measures`); the target style at the next harmonization. Undo: run setup
   again, or edit the file.

Never change the score, export, save or print anything here.
