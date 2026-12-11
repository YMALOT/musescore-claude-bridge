"""MCP server (stdio) exposing the MuseScore Bridge tools.

Environment:
  MUSESCORE_BRIDGE_PORT   plugin port (default 8765)
  MUSESCORE_BRIDGE_DEBUG  set to 1 to log every WebSocket message to stderr
  MUSESCORE_BRIDGE_TOKEN_FILE  shared-secret file (default ~/.musescore-bridge/token)
"""

import html
import logging
import os
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from musescore_bridge import (
    __version__, annotations, conductor, copying, fills, fonts, keys, layout, measures, meter, mutes, notation, overview,
    piano, preferences, proofread, reading, structure, symbols, texts, validator, writing)
from musescore_bridge.client import DEFAULT_PORT, BridgeClient, BridgeError
from musescore_bridge.token import ensure_token, token_path

mcp = MCPServer(
    name="musescore-bridge",
    version=__version__,
    instructions=(
        "Reads and writes passages in the score open in MuseScore Studio 4.6 or 4.7. "
        "All pitches are concert pitch. Call ping first to check the connection. "
        "Before harmonizing or voicing anything, read the resource "
        "musescore-bridge://arranging-rules (workflow, techniques, approach tones, "
        "report format) and follow it; validate with validate_voicings before writing."
    ),
)

# server/src/musescore_bridge/server.py -> repo root
RULES_FILE = Path(os.environ.get("MUSESCORE_BRIDGE_RULES_FILE")
                  or Path(__file__).resolve().parents[3] / "docs" / "arranging-rules.md")


def arranging_rules_text() -> str:
    # Read on every request: the user edits the file, no restart needed.
    text = RULES_FILE.read_text(encoding="utf-8")
    style = preferences.load().get("style")
    if isinstance(style, str) and style.strip():
        text += (f"\n\n## Target style (the user's preferences)\n\n{style.strip()}. Choose voicings, "
                 "articulations and idioms for this style; the rules above still apply.\n")
    return text


@mcp.resource(
    "musescore-bridge://arranging-rules",
    name="arranging-rules",
    title="Big band arranging rules",
    description="Workflow, voicing techniques, approach tones, tension substitution, "
                "registers, line writing and report format. Read before harmonizing.",
    mime_type="text/markdown",
)
def arranging_rules() -> str:
    return arranging_rules_text()


@mcp.prompt(
    name="harmonize",
    title="Harmonize a lead line",
    description="Voice a lead line into other staves following the arranging rules.",
)
def harmonize(lead_staff: str, start_measure: str, end_measure: str, target_staves: str, wishes: str = "") -> str:
    lines = [
        f"Harmonize the lead on staff {lead_staff}, measures {start_measure}-{end_measure}, "
        f"into staves {target_staves} of the score open in MuseScore.",
    ]
    if wishes:
        lines.append(f"Wishes: {wishes}")
    lines += [
        "Follow the arranging rules below exactly (workflow, validation, report). "
        "Voicings are hypotheses for the arranger to judge by ear; never reconstruct an "
        "existing arrangement from memory.",
        "",
        arranging_rules_text(),
    ]
    return "\n".join(lines)

# Every style of every part is written: far slower than the other commands.
SLOW_TIMEOUT = 300.0

client = BridgeClient(port=int(os.environ.get("MUSESCORE_BRIDGE_PORT", DEFAULT_PORT)))


async def _call(command: str, params: dict[str, Any] | None = None, timeout: float | None = None) -> Any:
    try:
        # Passed only when asked for: the tests' fake clients take two arguments.
        return await client.request(command, params, **({"timeout": timeout} if timeout else {}))
    except BridgeError as e:
        raise ToolError(f"[{e.code}] {e}") from e


@mcp.tool()
async def get_preferences() -> dict[str, Any]:
    """The user's preferences (fonts, chord-symbol style, conductor's score,
    target music style), where they are stored, and every choice with its
    description. Reads only; no MuseScore needed.

    `set` is false when the setup skill was never run: the defaults of
    config/layout.yaml apply. Run the setup skill (/setup) to choose.
    `export_style_confirmed` is false until the user has seen `guidelines`
    (the style of the parts and of the conductor's score, in words) and kept
    or changed it: the export skill shows them on its first run. `steps_off`:
    export steps the user switched off: the skill skips them and
    get_part_layout no longer asks for them.
    """
    prefs = preferences.load()
    cfg = layout.load_config()
    return {"set": bool(prefs), "file": str(preferences.path()), "preferences": prefs,
            "problems": preferences.check(prefs),
            "export_style_confirmed": prefs.get("export_style_confirmed") is True,
            "steps_off": list(prefs.get("steps_off") or []),
            "guidelines": preferences.guidelines(cfg, prefs),
            "in_effect": {"fonts": {k: cfg["fonts"].get(k) for k in ("music", "music_text", "text", "chords")},
                          "chords": {k: cfg["chords"].get(k) for k in ("minor", "major", "half_diminished", "diminished")},
                          "conductor": {"paper": cfg["conductor"]["paper"], "chords_on": cfg["conductor"]["chords_on"],
                                        "bars_per_page": cfg["conductor"]["bars_per_page"]},
                          "measure_numbers_every": cfg["measure_numbers_every"]},
            "choices": preferences.choices()}


@mcp.tool()
async def set_preferences(fonts: str | None = None, chord_style: str | None = None,
                          conductor_paper: str | None = None, conductor_chords: str | None = None,
                          conductor_bars_per_page: int | None = None, measure_numbers_every: int | None = None,
                          steps_off: list[str] | None = None, export_style_confirmed: bool | None = None,
                          style: str | None = None, clear: list[str] | None = None) -> dict[str, Any]:
    """Store the user's preferences, outside the repository, for every score
    from now on. Only the arguments given change. No MuseScore needed, and the
    open score doesn't change: use_fonts and unify_notation apply them to it.

    Args:
        fonts: "petaluma", "musejazz" or "leland" (get_preferences: choices).
        chord_style: "jazz" (C-7, C^), "standard" (Cm7, Cmaj7) or "as_typed".
        conductor_paper: "A3" or "A4", the usual paper of the conductor's score.
        conductor_chords: which staves show chord symbols in the conductor's
            score: "piano_and_lead_sax", "piano" or "piano_and_guitar".
        conductor_bars_per_page: about how many bars on each page of the
            conductor's score, 4 to 12 (default 8).
        measure_numbers_every: measure numbers in the parts every 2, 4 or 8
            bars (and at section starts and entries).
        steps_off: export steps to skip, the whole list (get_preferences:
            choices.steps_off); [] runs them all.
        export_style_confirmed: true once the user has seen the export style
            (get_preferences: guidelines) and kept or changed it.
        style: the target music style in a few words ("big band swing",
            "latin jazz"), given to Claude with the arranging rules.
        clear: names of settings to remove (back to the defaults).
    """
    changes = {k: v for k, v in (("fonts", fonts), ("chord_style", chord_style), ("conductor_paper", conductor_paper),
                                 ("conductor_chords", conductor_chords), ("style", style),
                                 ("conductor_bars_per_page", conductor_bars_per_page),
                                 ("measure_numbers_every", measure_numbers_every), ("steps_off", steps_off),
                                 ("export_style_confirmed", export_style_confirmed)) if v is not None}
    changes.update({k: None for k in clear or []})
    if not changes:
        raise ToolError("[nothing_to_set] give at least one setting, or `clear`")
    try:
        saved = preferences.save(changes)
    except ValueError as e:
        raise ToolError(f"[bad_preference] {e}") from e
    return {"saved": saved, "file": str(preferences.path())}


@mcp.tool()
async def ping() -> dict[str, Any]:
    """Check the connection to MuseScore.

    Returns the MuseScore version, the plugin version, and the open score's
    title (score property) and name (file/tab name), or nulls if no score is open.
    """
    return await _call("ping")


@mcp.tool()
async def get_score_info() -> dict[str, Any]:
    """Describe the open score: staves (index, name, instrument, transposition),
    measure numbering, concert key signatures, time signatures and tempo marks,
    the number of linked parts, and `falls_writable` (whether falls, doits,
    plops and scoops can be written here; see write_passage).

    Staff indexes (0-based) are what read_passage expects. Measure numbers are
    as shown in MuseScore; a leading pickup is measure 0. `range_instrument`
    is the config/ranges.yaml instrument used for a staff's range checks
    (config/instruments.yaml); a staff without it is not range-checked.
    """
    raw = await _call("getScoreInfo")
    out = reading.format_score_info(raw)
    imap = copying.load_instrument_map()
    for staff, info in zip(out["staves"], raw["staves"]):
        instrument = copying.staff_instrument(info, imap)
        if instrument:
            staff["range_instrument"] = instrument
    return out


@mcp.tool()
async def get_score_overview(start_measure: int | None = None, end_measure: int | None = None) -> dict[str, Any]:
    """Who plays where, in one compact reply. Reads only. Use it to find the
    empty staves of a section, the chords or the form before reading any
    staff with read_passage.

    From a part's tab the main score can't be read: the overview is then put
    together from the parts, with staff names instead of indexes, and `note`
    says so. Instruments without a part are missing: tell the user.

    Args:
        start_measure, end_measure: measure numbers as shown, inclusive; omit
            for the whole score.

    Returns, for the bars asked:
    - `sections` (from rehearsal marks and double barlines), each with
      `empty_staves`: staff indexes with nothing to play in those bars;
    - `staves`: per staff, the bars with `notes`, `slashes` (slash noteheads)
      or `repeat_signs`, and the `empty` ones. A bar may be in several lists;
      a bar with a single note counts as having notes;
    - `chord_symbols`: per bar, in concert pitch, "Dm7, G7@1/2" (@ = offset in
      whole notes; none = start of the bar), hidden ones included. "?" = can't
      be read. A bar not listed keeps the previous chord.
      `chord_symbols_differ_in`: bars where staves show different symbols;
    - `time_signatures`, `key_signatures` (concert), `tempo_marks`: what is in
      effect at the start, then the changes.
    """
    info = await _call("getScoreInfo")
    raw = await _call("getPartLayout", {"parts": [], "main_required": False})
    if raw["main"] is None:
        raw = await _call("getPartLayout", {"parts": None, "main_required": False})
    try:
        return overview.build(info, raw, start_measure, end_measure)
    except overview.OverviewError as e:
        raise ToolError(str(e)) from e


@mcp.tool()
async def proofread_score(start_measure: int | None = None, end_measure: int | None = None,
                          staves: list[int] | None = None, comments: str = "warnings") -> dict[str, Any]:
    """List likely mistakes in the written wind parts, for the user to check,
    and write them as short red comments under the notes concerned. Never
    fixes: in a transcription an odd note may be what was
    played. The main score's tab must be in front.

    Args:
        start_measure, end_measure: measure numbers as shown, inclusive; omit
            for the whole score. The whole score is read anyway (dynamics and
            mutes in effect).
        staves: report only what concerns these staves; they are still
            compared with their whole section.
        comments: "warnings" (default), "all" (infos too) or "none" (report
            only, the score is not touched). They replace the comments already
            in these measures and staves, as ONE undo step, and are in the
            main score only, never in the parts. write_comments adds your own
            or removes them all.

    Checks (severities and thresholds in config/proofread.yaml):
    `unison_break` (one player on another note in a unison line),
    `doubling_break` (two players in octaves but for one note; either may be wrong),
    `suspect_note` (foreign to the chord symbol and not a passing, approach or
    anticipated note), `band_vs_chord` (many winds don't fit the symbol), `articulation` / `dynamic` / `hairpin` / `slur` (players of a
    section with the same rhythm and different marks), `mute_not_opened`,
    `change_time` (too little rest for a mute or another instrument),
    `breath` (long phrases without a rest), `range_extreme` / `range_practical`.

    Each finding: `where` (first place), `staves`, `message` (concert pitch),
    and `times` / `measures` when the same remark comes back. `notes` says what
    could not be checked. Trumpets, saxes and trombones only; breath marks,
    grace notes and repeats are not taken into account.

    Report the warnings bar by bar as questions, not as errors, grouped when
    they have one cause; summarize the infos. Don't correct anything unless
    asked.
    """
    if comments not in ("warnings", "all", "none"):
        raise ToolError(f"comments must be 'warnings', 'all' or 'none', got {comments!r}")
    info = await _call("getScoreInfo")
    raw = await _call("getPartLayout", {"parts": [], "main_required": False})
    main = raw["main"]
    if main is None:
        raise ToolError(f"the part {raw['part_in_front']!r} is in front in MuseScore: click the main score's tab")
    winds = [s["index"] for s in proofread.wind_staves(main, layout.load_config())]
    wrong = [k for k in staves or [] if k not in winds]
    if wrong or not winds:
        raise ToolError(f"staves {wrong} are not wind staves; wind staves: {winds}" if winds else "no wind staves in this score")
    first, last = main["bars"][0]["number"], main["bars"][-1]["number"]
    passages = {k: await _call("readPassage", {"staff": k, "start_measure": first, "end_measure": last,
                                               "hairpins": True, "slurs": True}) for k in winds}
    try:
        out, found = proofread.run(info, main, passages, proofread.load_config(), validator.load_config(),
                                   copying.load_instrument_map(), start_measure, end_measure, staves)
    except proofread.ProofreadError as e:
        raise ToolError(str(e)) from e
    if comments != "none":
        bars = [b for b in main["bars"] if (start_measure is None or b["number"] >= start_measure)
                and (end_measure is None or b["number"] <= end_measure)]
        out["comments"] = await _write_comments(
            [c for c in found if comments == "all" or c["severity"] == "warning"],
            {"staves": staves or winds, "start_tick": bars[0]["tick"], "end_tick": bars[-1]["tick"] + bars[-1]["len"]})
    return out


async def _write_comments(items: list[dict], remove: dict | None) -> dict[str, Any]:
    items = [{"staff": c["staff"], "tick": c["tick"], "text": html.escape(c["text"], quote=False)} for c in items]
    result = await _call("writeComments", {"items": items, "remove": remove})
    there = Counter((c["staff"], c["tick"], reading.plain_text(c["text"])) for c in result["comments"])
    want = Counter((c["staff"], c["tick"], reading.plain_text(c["text"])) for c in items)
    out = {"verified": not want - there, "written": len(items), "removed": result["removed"],
           "in_score": len(result["comments"])}
    if items or result["removed"]:
        out["undo"] = "call undo once to take this back"
    return out


@mcp.tool()
async def write_comments(comments: list[dict[str, Any]], clear: bool = False) -> dict[str, Any]:
    """Write red comments under notes of the main score, for the user to read
    (not for the players: never in the parts), or remove them. ONE undo step.

    Args:
        comments: [{"staff", "measure", "offset", "text"}], the place of the
            note the comment is about; a few words ("Clash with G, Trumpet 2?").
        clear: remove every comment in the score first. [] with clear=true
            only removes them: do it when the remarks have been dealt with,
            and before the score itself is exported or printed.

    Only comments written by this tool or proofread_score are ever removed.
    The main score's tab must be in front. Other tools don't see them.
    """
    if not comments and not clear:
        raise ToolError("no comments to write (an empty list only makes sense with clear=true)")
    score = await _call("getScoreInfo")
    try:
        items = texts.plan_comments(score, comments)
    except writing.WriteError as e:
        raise ToolError(f"[{e.code}] {e} (nothing was written)") from e
    last = score["measures"][-1]
    everything = {"staves": [s["index"] for s in score["staves"]], "start_tick": 0, "end_tick": last["tick"] + last["len"]}
    return await _write_comments(items, everything if clear else None)


@mcp.tool()
async def get_selection() -> dict[str, Any]:
    """What is currently selected in MuseScore.

    A range selection gives the staves and the first/last measure (plus offsets
    if it doesn't start/end on a barline), so "harmonize the selection" can be
    turned into read_passage calls. A list selection gives the selected elements.
    """
    return reading.format_selection(await _call("getSelection"))


@mcp.tool()
async def read_passage(staff: int, start_measure: int, end_measure: int, voice: int | None = None) -> dict[str, Any]:
    """Read the notes of one staff over a measure range (inclusive), in concert pitch.

    Args:
        staff: staff index from get_score_info (0-based).
        start_measure, end_measure: measure numbers as shown in MuseScore
            (a leading pickup is 0).
        voice: 1-4, or omit for all voices.

    Each event: measure, offset and duration as fractions of a whole note
    ("3/8" = dotted quarter, with `dots`), `pitches` top to bottom (empty = rest),
    `tied_from_previous` / `tied_to_next`, `voice`, `tuplet` ("3:2") when
    inside a tuplet (duration = written value: a triplet eighth is "1/8"
    with offsets 1/12 apart), `articulations` (["accent", "staccato"], when any) and
    `fermata` (true, or its kind if not a normal one). Chord symbols in the range come from every staff, in
    concert pitch, with the raw text and a parsed form. `dynamics`
    ({"measure", "offset", "dynamic": "mf"}) and `hairpins` ({"measure",
    "offset", "hairpin": "cresc"|"dim", "end_measure", "end_offset"}, the end
    given in the measure it closes) are those of this staff; use them as the
    `dynamic` of validator slices, and to give harmony voices the lead's marks.
    `slurs` ({"measure", "offset", "end_measure", "end_offset", "voice"}) are
    those touching the range; the end is the START of the last slurred note
    (not its release), and may lie outside the range, as may the start.
    `texts` ({"measure", "offset", "text", "kind"}): kind "staff" (plain),
    "technique" (with `technique`: "mute", "open"..., followed by playback
    until the next one), "expression", or "system" (applies to all staves).
    """
    if end_measure < start_measure:
        raise ToolError("[bad_measures] end_measure must be >= start_measure")
    params: dict[str, Any] = {"staff": staff, "start_measure": start_measure, "end_measure": end_measure}
    if voice is not None:
        params["voice"] = voice
    return reading.format_passage(await _call("readPassage", params))


@mcp.tool()
async def write_passage(
    staff: int,
    start_measure: int,
    end_measure: int,
    events: list[dict[str, Any]],
    voice: int = 1,
    mode: str = "fail_if_not_empty",
    slurs: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Write notes into one staff/voice over a measure range, as ONE undo step.

    Args:
        staff: staff index from get_score_info (0-based).
        start_measure, end_measure: measure numbers as shown (pickup = 0), inclusive.
        events: same format as read_passage: {"measure", "offset", "duration",
            "pitches": ["Bb4", "F4"] (concert pitch, [] = rest),
            optional "dots", "tied_to_next" / "tied_from_previous" (true or a
            list of pitches), "articulations" (any of accent, marcato,
            tenuto, staccato, staccatissimo; not accent+marcato nor
            staccato+staccatissimo; plus at most one of plop, scoop,
            slide in above, slide in below and one of fall, doit, slide out
            down, slide out up, the slides also "... (rough)"; these lines are
            written on MuseScore 4.7, and on 4.6 in a score without parts;
            when they can't be, they are returned in `add_by_hand`), "fermata": true}. Notes, articulations
            and fermatas are one undo step. Gaps are filled with rests: the whole range in
            that voice is rewritten. Events may not cross a barline (split and
            tie instead). Tuplets: "tuplet": "3:2" (also "5:4", "6:4", "2:3"...)
            with the WRITTEN value as duration, as read_passage reports it
            (eighth triplet = three {"duration": "1/8", "tuplet": "3:2"} at
            offsets 1/4, 1/3, 5/12). Back-to-back events with the same ratio
            in one bar are cut into whole tuplets (six triplet eighths = two
            triplets; three triplet quarters = one); rests and ties are
            allowed inside. Old tuplets in the range are replaced.
        voice: 1-4.
        mode: "fail_if_not_empty" (default: refuse if the voice already has
            notes in the range) or "replace".
        slurs: [{"measure", "offset", "end_measure", "end_offset"}], as
            read_passage gives them: from the start of the first slurred note
            to the START of the last one. Both must be notes written by this
            call. Same undo step. The voice's old slurs in the range are
            replaced by these (none if omitted); one that crossed the edge of
            the range is removed too, with a warning.

    Returns what was actually written, read back from the score, and whether
    it matches the request. One call to `undo` removes the whole write.
    """
    try:
        score = await _call("getScoreInfo")
        existing = reading.format_passage(
            await _call("readPassage", _section_passage(staff, voice, start_measure, end_measure)))
        params, expected = writing.plan_write(score, staff, start_measure, end_measure, voice, events, existing, mode,
                                              slurs)
    except writing.WriteError as e:
        raise ToolError(f"[{e.code}] {e} (nothing was written)") from e

    by_hand = params.pop("skipped_lines", [])
    result = await _call("writePassage", params)
    if result.get("lines_failed"):  # the plugin wrote everything else (D36)
        params, expected = writing.plan_write(writing.without_lines(score), staff, start_measure, end_measure, voice,
                                              events, existing, mode, slurs)
        by_hand = params.pop("skipped_lines", [])
    readback = reading.format_passage(
        await _call("readPassage", _section_passage(staff, voice, start_measure, end_measure)))
    problems = writing.verify(expected, readback, voice) + writing.verify_slurs(params["slurs"], readback, voice)
    out: dict[str, Any] = {
        "verified": not problems,
        "written": readback["events"],
        "slurs": readback["slurs"],
        "ties": result.get("ties", 0),
        "undo": "call undo once to remove this whole write",
    }
    if by_hand:
        out["add_by_hand"] = by_hand
        out["add_by_hand_reason"] = _by_hand_reason(result.get("lines_failed"))
    if problems:
        out["mismatches"] = problems
    warnings = writing.cut_slur_warnings(existing, start_measure, end_measure) + readback.get("warnings", [])
    if warnings:
        out["warnings"] = warnings
    return out


@mcp.tool()
async def write_section(
    start_measure: int,
    end_measure: int,
    parts: list[dict[str, Any]],
    mode: str = "fail_if_not_empty",
) -> dict[str, Any]:
    """Write several staves (or voices) over the same measure range, as ONE undo step.

    Use it to write a whole voiced section (e.g. trumpets 2-4, or 5 saxes)
    so a single `undo` removes it.

    Args:
        start_measure, end_measure: measure numbers as shown (pickup = 0), inclusive.
        parts: [{"staff": 1, "voice": 1, "events": [...]}, ...]; voice defaults
            to 1; events exactly as in write_passage (each part's range is
            entirely rewritten in that voice, gaps become rests); optional
            "slurs" per part, also as in write_passage. The same staff/voice
            may appear only once.
        mode: "fail_if_not_empty" (default: refuse if any part's voice already
            has notes in the range) or "replace".

    Every part is checked before MuseScore is touched; one bad part refuses
    the whole call. Returns, per part, what was read back and whether it
    matches. One call to `undo` removes everything written.
    """
    return await _write_parts(start_measure, end_measure, parts, mode)


def _by_hand_reason(failed: str | None) -> str:
    why = (f"MuseScore did not accept the falls, doits, plops or scoops ({failed}; D36)" if failed else
           "falls, doits, plops and scoops can only be written on MuseScore 4.7, or on 4.6 in a score without "
           "parts; elsewhere MuseScore crashes (D27)")
    return why + ". The notes were written without them: add these from the palette"


def _section_passage(staff: int, voice: int, start_measure: int, end_measure: int) -> dict[str, Any]:
    return {"staff": staff, "start_measure": start_measure, "end_measure": end_measure,
            "voice": voice, "hairpins": False, "slurs": True}


async def _write_parts(start_measure: int, end_measure: int, parts: list[dict[str, Any]], mode: str,
                       score: dict[str, Any] | None = None) -> dict[str, Any]:
    """Plan, write (one undo step) and verify several parts: write_section's body."""
    try:
        keys = writing.check_section_parts(parts)
        score = score or await _call("getScoreInfo")
        existing = {}
        for staff, voice in keys:
            if 0 <= staff < len(score["staves"]):
                existing[(staff, voice)] = reading.format_passage(
                    await _call("readPassage", _section_passage(staff, voice, start_measure, end_measure)))
        params, expected = writing.plan_section(score, start_measure, end_measure, parts, existing, mode)
    except writing.WriteError as e:
        raise ToolError(f"[{e.code}] {e} (nothing was written)") from e

    by_hand = [{"staff": key[0], **x} for key, pp in zip(keys, params) for x in pp.pop("skipped_lines", [])]
    result = await _call("writeSection", {"parts": params})
    if result.get("lines_failed"):  # the plugin wrote everything else (D36)
        params, expected = writing.plan_section(writing.without_lines(score), start_measure, end_measure, parts,
                                                existing, mode)
        by_hand = [{"staff": key[0], **x} for key, pp in zip(keys, params) for x in pp.pop("skipped_lines", [])]
    results = result.get("parts", [])
    out_parts = []
    all_ok = True
    warnings = []
    for i, ((staff, voice), want) in enumerate(zip(keys, expected)):
        readback = reading.format_passage(
            await _call("readPassage", _section_passage(staff, voice, start_measure, end_measure)))
        problems = (writing.verify(want, readback, voice)
                    + writing.verify_slurs(params[i]["slurs"], readback, voice))
        all_ok = all_ok and not problems
        entry: dict[str, Any] = {
            "staff": staff, "voice": voice, "verified": not problems,
            "written": readback["events"],
            "slurs": readback["slurs"],
            "ties": results[i].get("ties", 0) if i < len(results) else 0,
        }
        if problems:
            entry["mismatches"] = problems
        out_parts.append(entry)
        warnings += [f"staff {staff}: {w}" for w in
                     writing.cut_slur_warnings(existing[(staff, voice)], start_measure, end_measure)
                     + readback.get("warnings", [])]
    out: dict[str, Any] = {
        "verified": all_ok,
        "parts": out_parts,
        "undo": "call undo once to remove this whole write (all parts)",
    }
    if by_hand:
        out["add_by_hand"] = by_hand
        out["add_by_hand_reason"] = _by_hand_reason(result.get("lines_failed"))
    if warnings:
        out["warnings"] = warnings
    return out


@mcp.tool()
async def copy_passage(
    src_staff: int,
    dst_staves: list[int],
    start_measure: int,
    end_measure: int,
    interval: str = "P1",
    mode: str = "fail_if_not_empty",
    voice: int = 1,
    range_check: str = "refuse",
) -> dict[str, Any]:
    """Copy one staff's passage to other staves, transposed, as ONE undo step.

    For doublings and unisons: bari doubles alto 1 an octave down
    (interval "-P8"), tenors double the trumpets' line, a soli in unison...
    Notes are copied with their spelling, ties, tuplets, articulations
    (incl. falls, doits...), fermatas and slurs. Dynamics, hairpins and chord
    symbols are not copied (use write_dynamics); marks the bridge can't
    write are listed in `warnings`.

    Args:
        src_staff: staff to copy from (get_score_info index).
        dst_staves: staves to write to, e.g. [5] or [1, 2, 3]; not src_staff.
        start_measure, end_measure: measure numbers as shown (pickup = 0),
            inclusive; the same bars in every staff.
        interval: spelled, concert pitch, up unless signed "-": "P1"
            (unison, default), "-P8", "+P8", "-M6", "m3", "-P15"...
        mode: "fail_if_not_empty" (default) or "replace" (destinations'
            range rewritten).
        voice: the source voice copied, into the same voice (1-4).
        range_check: "refuse" (default: nothing is written if a note falls
            outside a destination instrument's range, config/ranges.yaml
            via config/instruments.yaml) or "warn" (write, list them).

    A tie or slur into the first bar or out of the last one is dropped (warning).
    Returns the read-back per destination, the instrument each was checked
    against, and warnings. One call to `undo` removes the whole copy.
    """
    try:
        score = await _call("getScoreInfo")
        if not 0 <= src_staff < len(score["staves"]):
            raise writing.WriteError("bad_staff", f"source staff {src_staff} out of range 0..{len(score['staves']) - 1}")
        if not 1 <= voice <= 4:
            raise writing.WriteError("bad_voice", f"voice must be 1-4, got {voice}")
        src = reading.format_passage(
            await _call("readPassage", _section_passage(src_staff, voice, start_measure, end_measure)))
        parts, report = copying.plan_copy(score, src_staff, dst_staves, src, voice, interval,
                                          validator.load_config(), copying.load_instrument_map(), range_check)
    except writing.WriteError as e:
        raise ToolError(f"[{e.code}] {e} (nothing was written)") from e
    out = await _write_parts(start_measure, end_measure, parts, mode, score)
    out["interval"] = report["interval"]
    out["checked_against"] = {str(s): (inst or "not range-checked") for s, inst in report["instruments"].items()}
    warnings = report["warnings"] + out.pop("warnings", [])
    if src.get("warnings"):
        warnings = [f"source: {w}" for w in src["warnings"]] + warnings
    if warnings:
        out["warnings"] = warnings
    out["undo"] = "call undo once to remove the whole copy (all destinations)"
    return out


def _passage_params(staff: int, start_measure: int, end_measure: int) -> dict[str, Any]:
    return {"staff": staff, "start_measure": start_measure, "end_measure": end_measure}


@mcp.tool()
async def write_chord_symbols(
    staff: int,
    start_measure: int,
    end_measure: int,
    symbols: list[dict[str, Any]],
    mode: str = "merge",
    play: bool | None = None,
) -> dict[str, Any]:
    """Write chord symbols on one staff, as ONE undo step.

    Args:
        staff: staff index from get_score_info (0-based).
        start_measure, end_measure: measure numbers as shown (pickup = 0), inclusive.
        symbols: [{"measure", "offset", "text", optional "play"}], text in
            CONCERT pitch ("Bbmaj9(#11)", "Gm11", "Bbmaj7/D", "N.C.").
            Every text is parsed first; one unreadable text refuses the call.
            Offsets need not fall on a note.
        mode: "merge" (default: add, replacing only a symbol at the same
            position on this staff) or "replace" (remove this staff's chord
            symbols in the range first; an empty list just clears them).
        play: false to keep the symbols from sounding (per symbol: "play").

    On a transposing staff with Concert Pitch off, the symbols are entered
    at written pitch, as MuseScore expects. Minor, half-diminished,
    diminished and major seventh chords are written as set in
    config/layout.yaml ("C-7", "C07", "Co7", "C^"). Returns
    the symbols read back.
    """
    try:
        score = await _call("getScoreInfo")
        style = layout.load_config()["chords"]
        symbols = [{**s, "text": notation.respell_chord(str(s["text"]), style)} if "text" in s else s for s in symbols]
        params, expected, warnings = annotations.plan_chord_symbols(
            score, staff, start_measure, end_measure, symbols, mode, play)
    except writing.WriteError as e:
        raise ToolError(f"[{e.code}] {e} (nothing was written)") from e

    result = await _call("writeChordSymbols", params)
    readback = reading.format_passage(
        await _call("readPassage", {**_passage_params(staff, start_measure, end_measure), "hairpins": False}))
    written, problems = annotations.verify_chord_symbols(expected, readback, staff, mode)
    out: dict[str, Any] = {
        "verified": not problems,
        "chord_symbols": written,
        "removed": result.get("removed", 0),
        "undo": "call undo once to remove this whole write",
    }
    if problems:
        out["mismatches"] = problems
    if warnings:
        out["warnings"] = warnings
    return out


@mcp.tool()
async def write_dynamics(
    staves: list[int],
    start_measure: int,
    end_measure: int,
    marks: list[dict[str, Any]],
    mode: str = "merge",
) -> dict[str, Any]:
    """Write dynamics and hairpins on one or more staves, as ONE undo step.

    Args:
        staves: staff indexes (0-based); the same marks go on each.
        start_measure, end_measure: measure numbers as shown (pickup = 0), inclusive.
        marks: dynamics {"measure", "offset", "dynamic"} with dynamic one of
            pppp ppp pp p mp mf f ff fff ffff fp sf sfz sffz rfz fz; hairpins
            {"measure", "offset", "hairpin": "cresc"|"dim", "end_measure",
            "end_offset"} (to the end of m.4 in 4/4: end_measure 4,
            end_offset "1"). Hairpins must end inside the range.
        mode: "merge" (default: add, replacing only a mark of the same kind at
            the same position) or "replace" (remove these staves' dynamics
            and hairpins starting in the range first).

    Different marks per staff ("lead mf, others p") = one call per group, or
    the lead's marks first, then the others. Returns the marks read back per staff.
    """
    try:
        score = await _call("getScoreInfo")
        params, expected = annotations.plan_dynamics(score, staves, start_measure, end_measure, marks, mode)
    except writing.WriteError as e:
        raise ToolError(f"[{e.code}] {e} (nothing was written)") from e

    result = await _call("writeDynamics", params)
    per_staff = {}
    problems = []
    warnings = []
    for s in staves:
        readback = reading.format_passage(await _call("readPassage", _passage_params(s, start_measure, end_measure)))
        have, probs = annotations.verify_dynamics(expected, readback, mode)
        per_staff[str(s)] = have
        problems += [f"staff {s}: {p}" for p in probs]
        warnings += [f"staff {s}: {w}" for w in readback.get("warnings", []) if w.startswith("hairpins")]
    if result.get("hairpins_unread"):
        warnings.append(f"existing hairpins could not be listed ({result['hairpins_unread']}); none were replaced")
    out: dict[str, Any] = {
        "verified": not problems,
        "marks": per_staff,
        "removed": {"dynamics": result.get("dynamics_removed", 0), "hairpins": result.get("hairpins_removed", 0)},
        "undo": "call undo once to remove this whole write",
    }
    if problems:
        out["mismatches"] = problems
    if warnings:
        out["warnings"] = warnings
    return out


@mcp.tool()
async def write_text(
    staves: list[int],
    start_measure: int,
    end_measure: int,
    marks: list[dict[str, Any]],
    mode: str = "merge",
    system: bool = False,
) -> dict[str, Any]:
    """Write staff text (mutes, "Solo", "Soli", "To Flgn."...) as ONE undo step.

    Args:
        staves: staff indexes (0-based); the same texts go on each. [] with
            system=true.
        start_measure, end_measure: measure numbers as shown (pickup = 0), inclusive.
        marks: [{"measure", "offset", "text", optional "technique"}]. On
            trumpets, flugelhorns and trombones, a mute ("Cup", "Harmon",
            "Straight", "Bucket mute", "Plunger"...) or "Open" is written as
            MuseScore's technique text: playback is muted from there until the
            next "Open", so always write the "Open" where the mute comes off.
            (One generic muted sound, whatever the mute.) "technique":
            "mute" or "open" forces it for another wording or instrument,
            null forces plain text.
        mode: "merge" (default: add; at the same position it replaces the same
            text, and a mute/open replaces a mute/open) or "replace" (remove
            these staves' staff and technique texts in the range first; an
            empty list just clears them). Expression text is never touched.
        system: true for what concerns the whole band ("Swing", "Straight
            8ths", "Backgrounds 2nd x only"): shown once above the score and
            in every part. "replace" then removes system texts only.

    Swing texts don't change playback (a warning says so). Write notes
    first, texts after. Returns the texts read back per staff ("system" for
    system text).
    """
    try:
        score = await _call("getScoreInfo")
        params, expected, warnings = texts.plan_text(score, staves, start_measure, end_measure, marks, mode, system,
                                                     copying.load_instrument_map())
    except writing.WriteError as e:
        raise ToolError(f"[{e.code}] {e} (nothing was written)") from e

    result = await _call("writeText", params)
    per_staff = {}
    problems = []
    for s, want in expected.items():
        name = "system" if system else str(s)
        readback = reading.format_passage(
            await _call("readPassage", {**_passage_params(s, start_measure, end_measure), "hairpins": False}))
        per_staff[name], probs = texts.verify_text(want, readback, mode, system)
        problems += [f"{'system' if system else f'staff {s}'}: {p}" for p in probs]
    out: dict[str, Any] = {
        "verified": not problems,
        "texts": per_staff,
        "removed": result.get("removed", 0),
        "undo": "call undo once to remove this whole write",
    }
    if problems:
        out["mismatches"] = problems
    if warnings:
        out["warnings"] = warnings
    return out


@mcp.tool()
async def validate_voicings(proposal: dict[str, Any]) -> dict[str, Any]:
    """Check a proposed voicing sequence without touching the score.

    proposal = {
      "voices": [{"staff": 5}, {"staff": 6}, ...],   # top to bottom, section by section;
                            # staff indexes from get_score_info: name and instrument come
                            # from the open score. Without a score (or to check another
                            # instrument): {"name": "tpt1", "instrument": "lead_trumpet"}
      "lead": 5,            # who has the melody, staff index or voice name; default: the lead
                            # trumpet, else the top trumpet (several sections) or the first voice
      "slices": [{"measure": 1, "offset": "0", "duration": "1/4",
                  "chord": "Dm7",                       # in effect; omit to keep the previous
                  "pitches": ["F5", "C5", "A4", "E4"],  # concert pitch, null = rest
                  "role": null,       # "chromatic approach", "diatonic approach", "dominant
                                      # approach", "parallel approach", "passing", "neighbor",
                                      # "appoggiatura", "unison"
                  "technique": null,  # optional: "spread" disables the spacing check;
                                      # "quartal", "so what", "planing", "diatonic planing",
                                      # "chromatic planing", "constant structure": harmonic
                                      # findings become info, planed slices must keep their structure
                  "dynamic": null},   # optional: "p"/"pp" makes soft-sensitive registers stricter
                 ...]}
    Instruments: trumpet, lead_trumpet, flugelhorn, alto_sax, tenor_sax,
    baritone_sax, trombone, bass_trombone (config/ranges.yaml).

    Several sections at once (tutti, backgrounds under a lead): give all the
    voices in one proposal, so the sections are also checked against each
    other. Trumpets, saxes and trombones of 3+ voices are told apart by
    instrument; otherwise add "section": "name" to the voices. "technique" and
    "dynamic" may then be given per section: {"trombones": "spread"}. Between
    sections: isolated unisons (not a doubled line or section, nor two bass
    voices), voices above the lead (info if marked softer), tensions doubled
    in octaves in the low register, low-interval limits. The other checks and
    the detected technique are per section.

    Returns issues (severity error/warning/info, check, where, voices,
    message) and, per slice, the detected technique and the degree of each
    note. Tone registers per instrument (config/ranges.yaml zones) flag notes
    that are in range but weak for the context (e.g. sax bottom notes when
    soft, trombone below bass-staff C except for the bottom voice). Physical problems (range, low-interval limits) can be errors;
    harmonic findings are warnings at most and relaxed for declared
    approaches, short notes and step-wise approach tones. Each voice is also
    read as a line (leaps, awkward spellings, contour, overlaps). With staff
    indexes, `voices` says which instrument each one was checked as.
    """
    voices = proposal.get("voices") or []
    if not any(isinstance(v, dict) and v.get("staff") is not None for v in voices):
        return validator.validate(proposal)
    score = await _call("getScoreInfo")
    try:
        proposal = copying.voices_from_staves(proposal, score["staves"], copying.load_instrument_map())
    except writing.WriteError as e:
        raise ToolError(f"[{e.code}] {e}") from e
    return {**validator.validate(proposal),
            "voices": [{k: v.get(k) for k in ("staff", "name", "instrument") if v.get(k) is not None}
                       for v in proposal["voices"]]}


@mcp.tool()
async def add_measures(count: int) -> dict[str, Any]:
    """Append `count` empty measures (1-200) at the end of the score, as ONE undo step.

    They take the time signature in effect at the end of the score and are
    filled with rests in every staff. To insert in the middle of the score
    use insert_measures. Returns the new measure numbers (as shown in
    MuseScore), their time signature and the new measure count.
    """
    try:
        measures.check_count(count)
    except writing.WriteError as e:
        raise ToolError(f"[{e.code}] {e} (nothing was added)") from e
    before = (await _call("getScoreInfo"))["measures"]
    await _call("addMeasures", {"count": count})
    after = (await _call("getScoreInfo"))["measures"]
    return measures.report(before, after, count)


@mcp.tool()
async def insert_measures(before_measure: int, count: int) -> dict[str, Any]:
    """Insert `count` empty measures (1-200) before measure `before_measure`, as ONE undo step.

    Goes in the score and its parts; the music from `before_measure` on moves
    later, so every later measure number grows by `count`: use the returned
    numbers. At a section boundary, rehearsal marks, segno/coda and tempo
    marks stay with the old measure and a double barline stays before the new
    bars, while a start repeat or a key/time change moves to the first new
    bar. Ties over the insertion point are removed, slurs and hairpins are
    stretched. `notes` lists what applied: tell the user. To make the new
    bars part of a section (barlines, labels), call apply_structure with the
    new lengths. At the end of the score use add_measures.
    """
    try:
        measures.check_count(count)
        before = await _call("getScoreInfo")
        index = measures.find_index(before["measures"], before_measure)
    except writing.WriteError as e:
        raise ToolError(f"[{e.code}] {e} (nothing was inserted)") from e
    done = await _call("insertMeasures", {"index": index, "count": count})
    after = await _call("getScoreInfo")
    return measures.insert_report(before, after, index, count, done)


@mcp.tool()
async def apply_structure(sections: list[dict[str, Any]], labels: bool = True) -> dict[str, Any]:
    """Lay out the form of a tune in the score, as ONE undo step. Use before writing music.

    `sections`: in order, e.g. [{"name": "Intro", "bars": 8}, {"name": "Verse 1",
    "bars": 9}, {"name": "Chorus 1", "bars": 16}]; `name` is optional.
    Sections start at measure 1 (a pickup measure 0 is left alone). The score
    is given exactly that many bars: empty ones are appended at the end, or
    bars are removed from the end (refused, nothing changed, if any of them
    holds notes or text). Each section ends with a double barline, the last
    with a final barline; other double/final barlines are reset to normal. With `labels` (default), every
    rehearsal mark in the score is replaced by one per section: its name, or
    A, B, C... for a section without one.

    Repeats: a section may carry `repeat`, {"times": 2} (the whole section),
    or with endings {"endings": [[1], [2]], "ending_bars": 1}: the passes
    each ending is played on, and its length in bars (one number, or one per
    ending; default 1). `bars` counts every WRITTEN bar, endings included:
    an 8-bar A with one-bar 1st and 2nd endings is "bars": 9.
    Signs: a section may carry `marks`, a list of "segno", "coda" (placed on
    its first bar), "to_coda", "fine", and one jump for the whole tune: "dc",
    "dc_al_fine", "dc_al_coda", "ds", "ds_al_fine", "ds_al_coda" (placed on
    its last bar); for another bar of the section {"type": "to_coda",
    "bar": 6}. The markers a jump needs are required. After a jump, repeats
    are played once, with the last ending.
    As soon as one section has `repeat` or `marks`, ALL the score's repeat
    barlines, endings, markers and jumps are replaced by those given
    ("repeat": false on any section just clears them). Otherwise they are
    left alone. On MuseScore 4.6, replacing existing repeats is refused.
    Returns each section's measure range and the repeats, read back.
    """
    try:
        secs = structure.check_sections(sections)
    except writing.WriteError as e:
        raise ToolError(f"[{e.code}] {e} (nothing was changed)") from e
    before = (await _call("getScoreInfo"))["measures"]
    p = structure.plan(before, secs, labels)
    done = await _call("applyStructure", {"target_count": p["target_count"], "ends": p["ends"], "labels": p["labels"],
                                          "repeats": p["repeats"]})
    info = await _call("getScoreInfo")
    return structure.report(before, info, secs, p, labels, done.get("voltas"))


async def _part_layout(parts: list[str] | None, main_required: bool = False) -> dict[str, Any]:
    raw = await _call("getPartLayout", {"parts": parts, "main_required": main_required})
    unknown = [p for p in parts or [] if p not in raw["part_titles"]]
    if unknown:
        raise ToolError(f"[bad_part] no part named {unknown}; parts: {raw['part_titles']}")
    return raw


@mcp.tool()
async def get_part_layout(parts: list[str] | None = None) -> dict[str, Any]:
    """Check the parts before export: page and line breaks, rests, bar numbers,
    chord symbols. Reads only; nothing in the score changes.

    Args:
        parts: part titles as in MuseScore's Parts dialog; omit for all.

    Works from any tab. From a part's tab the main score can't be read: chord
    symbols and rests are then compared in the parts only (`note`). Returns:
    - `export`: `ready` (true when no warning is left in the parts checked)
      and `blocking`, what stands in the way; `info` findings don't block;
    - `sections` (from rehearsal marks and double barlines);
    - `chord_symbols`: places where the chord symbols shown differ between
      staves or parts, in concert pitch. Report them; the user corrects them;
    - `rests_in_bars`: bars where the rests ignore the beat (an eighth note
      followed by a half rest); regroup_rests fixes them;
    - per part: `pages` (each a list of lines as measure ranges),
      `multi_measure_rests`, `breaks` already there, `choruses`, `findings`
      (severity, rule, measures, message; rules and their order in SPECS.md,
      "Part layout checker") and, when the breaks can be better, `proposed`
      line and page breaks. How much really fits on a line or a page is only
      known once MuseScore lays it out, so proposals are estimates;
      apply_part_layout tries them for real.
    Written keys and enharmonics of transposing parts are only checked from the
    main score's tab (simplify_keys).
    Chord symbols over rests come first: hide_chords_on_rests changes how
    rests group, so run it, then read the layout again.
    """
    raw = await _part_layout(parts)
    out = layout.check(raw, layout.load_config())
    if raw["main"] and raw["parts"]:
        out["export"]["blocking"] += keys.blocking(await _call("getSpelling", timeout=SLOW_TIMEOUT))
        out["export"]["ready"] = not out["export"]["blocking"]
    return out


@mcp.tool()
async def hide_chords_on_rests(staves: list[int] | None = None, start_measure: int | None = None,
                               end_measure: int | None = None) -> dict[str, Any]:
    """Make chord symbols over rests invisible in the main score (and so in
    the parts), as ONE undo step. Symbols are hidden, never deleted. The main
    score's tab must be in front.

    Winds: over every silent bar. Rhythm section: over rests of more than 4
    bars (config/layout.yaml). Slash bars are not rests.

    Args:
        staves: staff indexes from get_score_info; omit for all.
        start_measure, end_measure: limit the range (inclusive); omit for the
            whole score.

    Returns what was hidden per instrument; `hidden_over_music`: symbols
    already hidden where the player has notes or slashes (report them, they
    are not shown again); `still_visible_in_parts`: symbols someone changed
    in a part, which no longer follow the main score.
    """
    cfg = layout.load_config()
    before = await _call("getPartLayout", {"main_required": True})
    plan = layout.plan_hidden_chords(before, cfg, staves, start_measure, end_measure)
    out: dict[str, Any] = {"verified": True, "hidden": plan["to_hide"]}
    if plan["items"]:
        result = await _call("setChordVisibility", {"items": plan["items"], "visible": False})
        after = await _call("getPartLayout", {"main_required": True})
        left = layout.plan_hidden_chords(after, cfg, staves, start_measure, end_measure)
        out["verified"] = not left["items"] and result["changed"] == len(plan["items"])
        out["undo"] = "call undo once to show them all again"
        if left["items"]:
            out["not_hidden"] = left["to_hide"]
        if staves is None and start_measure is None and end_measure is None:
            stuck = [{"part": p["part"], "measures": f["measures"]} for p in layout.check(after, cfg)["parts"]
                     for f in p["findings"] if f["rule"] == "chords_on_rests"]
            if stuck:
                out["still_visible_in_parts"] = stuck
    for key in ("hidden_over_music", "left_alone"):
        if plan[key]:
            out[key] = plan[key]
    return out


@mcp.tool()
async def place_chord_symbols() -> dict[str, Any]:
    """Show chord symbols only where they are read, as ONE undo step. The main
    score's tab must be in front. Symbols are hidden, never deleted.

    - main score: on the piano and the lead sax (the first sax), no other
      staff (config/layout.yaml, conductor, chords_on);
    - wind parts: only over slashes (solos, fills), not over written notes;
    - rhythm section parts: as they were, hidden over long rests.

    Run it after everything that writes or rewrites chord symbols, before the
    breaks. Returns `conductor`: instruments whose symbols were hidden in the
    main score; `parts`: bars where they were hidden or shown; `no_chord_at_start`:
    solos without a symbol on their first slash (report them).
    """
    cfg = layout.load_config()
    before = await _part_layout(None, main_required=True)
    plan = symbols.plan(before, cfg)
    out: dict[str, Any] = {"verified": True, "conductor": plan["conductor"], "parts": plan["report"]}
    if plan["changes"]:
        await _call("placeChordSymbols", {"main": plan["main"], "parts": plan["parts"]}, timeout=SLOW_TIMEOUT)
        after = await _part_layout(None, main_required=True)
        left = symbols.plan(after, cfg)
        problems = ["some symbols are still shown or hidden the wrong way"] if left["changes"] else []
        if left["parts"] != plan["parts"]:
            problems.append("a part doesn't show the symbols it should")
        pairs = [(before["main"], after["main"])] + [(a["content"], b["content"])
                                                     for a, b in zip(before["parts"], after["parts"])]
        if any(symbols.without_visibility(a) != symbols.without_visibility(b) for a, b in pairs):
            problems.append("something else changed in the score: undo this and report it")
        out["verified"] = not problems
        out["undo"] = "call undo once to show them as before"
        if problems:
            out["mismatches"] = problems
    if plan["no_chord_at_start"]:
        out["no_chord_at_start"] = plan["no_chord_at_start"]
    return out


@mcp.tool()
async def regroup_rests(staves: list[int] | None = None, start_measure: int | None = None,
                        end_measure: int | None = None) -> dict[str, Any]:
    """Rewrite badly grouped rests inside bars, in the main score (and so in
    the parts), as ONE undo step. Notes are never touched. The main score's tab
    must be in front.

    Rests are grouped by beat or several beats; one that starts off the beat
    stops at the next beat. An eighth note on beat 1 alone in a 4/4 bar is
    followed by eighth, quarter and half rests (a dotted half already there
    is accepted). Two quarter rests on the first or last two beats become a
    half rest; a half rest on beats 2-3 of a 4-beat bar becomes two quarters.
    A silent bar gets one full-measure rest, so multi-measure rests regroup
    in the parts. Tuplets and hidden rests are left alone.

    Args:
        staves: staff indexes from get_score_info; omit for all.
        start_measure, end_measure: limit the range (inclusive).

    Returns each change: where, the rests before (`now`) and after (`better`).
    """
    before = await _call("getPartLayout", {"parts": [], "main_required": True})
    plan = layout.plan_rests(before, staves, start_measure, end_measure)
    if not plan["report"]:
        return {"verified": True, "changed": []}
    await _call("rewriteRests", {"runs": plan["runs"], "full": plan["full"]})
    after = await _call("getPartLayout", {"parts": [], "main_required": True})
    left = layout.plan_rests(after, staves, start_measure, end_measure)["report"]
    same = layout.music_signature(before) == layout.music_signature(after)
    out: dict[str, Any] = {"verified": not left and same, "changed": plan["report"],
                           "undo": "call undo once to restore the old rests"}
    if left:
        out["still_wrong"] = left
    if not same:
        out["mismatches"] = ["notes, chord symbols or texts changed: undo this and report it"]
    return out


@mcp.tool()
async def write_fills(lengths: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Make the fills of the wind parts playable, in the main score and the
    parts, as ONE undo step. The main score's tab must be in front.

    "fill" or "fills" in a wind part is a short improvisation: the chord
    symbols are shown (added from the rhythm section's when the staff has
    none) and the empty beats get slashes. Written notes are never touched.
    "fill" goes to the end of its bar; "fills" to the player's next note or
    the end of the section. A fill that already has slashes keeps its length.
    Run it before hide_chords_on_rests.

    Args:
        lengths: [{"staff", "measure", "bars"}], only for fills whose length
            is not the one above; measure is where the text is.

    Returns each fill with its bars; `left_alone`: fills without an empty beat
    or without a chord symbol to show.
    """
    cfg = layout.load_config()
    before = await _part_layout(None, main_required=True)
    try:
        plan = fills.plan(before, cfg, lengths)
    except (ValueError, KeyError, TypeError) as e:
        raise ToolError(f"[bad_lengths] {e} (nothing was written)") from e
    out: dict[str, Any] = {"verified": True, "fills": plan["report"]}
    if plan["left_alone"]:
        out["left_alone"] = plan["left_alone"]
    if not plan["report"]:
        return out
    await _call("writeFills", {k: plan[k] for k in ("slashes", "lead", "show", "chords")}, timeout=SLOW_TIMEOUT)
    after = await _part_layout(None, main_required=True)
    problems = [f"{f['name']}, bars {f['measures']}: not complete" for f in fills.plan(after, cfg)["report"]]
    if fills.unchanged(before["main"], plan) != fills.unchanged(after["main"], plan):
        problems.append("something outside the fills changed")
    count = lambda c: sum(s["slashes"] for b in c["bars"] for s in b["staves"])
    if count(after["main"]) != count(before["main"]) + len(plan["slashes"]):
        problems.append("the number of slashes is wrong")
    if before["parts"] and sum(count(p["content"]) for p in after["parts"]) < sum(
            count(p["content"]) for p in before["parts"]):
        problems.append("slashes missing in the parts")
    out["verified"] = not problems
    out["undo"] = "call undo once to remove the slashes and symbols"
    if problems:
        out["mismatches"] = problems
    return out


@mcp.tool()
async def number_section_bars(parts: list[str] | None = None, start_measure: int | None = None,
                              end_measure: int | None = None) -> dict[str, Any]:
    """Number the repeated bars (repeat signs, slashes) of the rhythm section
    parts within their section, as ONE undo step.

    The number is just above the staff, under the chord symbols, centered on
    the repeat sign or the slashes, and restarts at 1 at each section. Bars with markings are numbered too; written-out
    bars are counted, not numbered. The numbers exist only in the parts, not
    in the main score. Running it again replaces its own numbers and puts
    them back in place; numbers typed by hand are never touched.

    Args:
        parts: part titles as in MuseScore's Parts dialog; omit for every
            rhythm section part. Winds are skipped (`not_rhythm`).
        start_measure, end_measure: limit the range (inclusive).
    """
    cfg = layout.load_config()
    before = await _part_layout(parts)
    plan = layout.plan_numbers(before, cfg, start_measure, end_measure)
    out: dict[str, Any] = {"verified": True, "changed": plan["report"]}
    if plan["jobs"]:
        await _call("writeBarNumbers", {"parts": plan["jobs"]})
        after = await _part_layout(parts)
        left = layout.plan_numbers(after, cfg, start_measure, end_measure)["jobs"]
        same = layout.same_main(before, after)
        out["verified"] = not left and same
        out["undo"] = "call undo once to take all these numbers back"
        if left:
            out["still_wrong"] = [j["title"] for j in left]
        if not same:
            out["mismatches"] = ["the main score changed: undo this and report it"]
    if plan["typed_by_hand_and_wrong"]:
        out["typed_by_hand_and_wrong"] = plan["typed_by_hand_and_wrong"]
    if parts and plan["not_rhythm"]:
        out["not_rhythm"] = plan["not_rhythm"]
    return out


@mcp.tool()
async def use_fonts() -> dict[str, Any]:
    """Put the main score and all its parts in the fonts of config/layout.yaml
    (`fonts`; Petaluma by default): music, titles, instrument names, texts,
    section letters, numbers and chord symbols, as ONE undo step. The main
    score's tab must be in front.

    Also stacks the alterations of chord symbols and sets the bass of slash
    chords lower. Refused when a font is not installed on this computer: MuseScore would
    silently use another. Widths change, so run it before the breaks. Returns
    the fonts and, per score, how many styles and texts changed.
    """
    cfg = layout.load_config()["fonts"]
    want = fonts.wanted(cfg)
    ask = {"keys": [k for k, _ in want], "text": cfg["text"]}
    before = await _call("getFonts", ask)
    absent = fonts.missing(before, cfg)
    if absent:
        raise ToolError(f"[font_missing] not installed on this computer: {', '.join(absent)}. Install it (README.md, "
                        "Fonts), restart MuseScore, or choose others in config/layout.yaml (nothing was changed)")
    todo = fonts.differences(before, cfg)
    out: dict[str, Any] = {"verified": True, "fonts": cfg, "changed": [
        {"score": d["score"], "styles": len(d["styles"]), "texts": d["texts_with_their_own_font"]} for d in todo]}
    if todo:
        content = await _part_layout(None, main_required=True)
        await _call("setFonts", {"values": want, "text": cfg["text"]}, timeout=SLOW_TIMEOUT)
        left = fonts.differences(await _call("getFonts", ask), cfg)
        after = await _part_layout(None, main_required=True)
        same = layout.without_fonts(content["main"]) == layout.without_fonts(after["main"]) and all(
            layout.without_fonts(a["content"]) == layout.without_fonts(b["content"])
            for a, b in zip(content["parts"], after["parts"]))
        out["verified"] = not left and same
        out["undo"] = "call undo once to restore the old fonts"
        if left:
            out["still_wrong"] = left
        if not same:
            out["mismatches"] = ["something else changed in the score: undo this and report it"]
    return out


@mcp.tool()
async def use_common_time() -> dict[str, Any]:
    """Draw 4/4 as C and 2/2 as a barred C, in the main score and the parts, as
    ONE undo step. Only the sign changes. The main score's tab must be in front.

    Only when the user said yes: get_part_layout lists where under
    `suggestions`; ask first.
    """
    before = await _part_layout(None, main_required=True)
    todo = meter.suggestions(before["main"])
    out: dict[str, Any] = {"verified": True, "changed": todo}
    if todo:
        await _call("commonTime", {}, timeout=SLOW_TIMEOUT)
        after = await _part_layout(None, main_required=True)
        pairs = [(before["main"], after["main"])] + [(a["content"], b["content"])
                                                     for a, b in zip(before["parts"], after["parts"])]
        problems = []
        if any(meter.suggestions(b) for _, b in pairs):
            problems.append("some time signatures did not change")
        if any(meter.without_signs(a) != meter.without_signs(b) for a, b in pairs):
            problems.append("something else changed in the score: undo this and report it")
        out["verified"] = not problems
        out["undo"] = "call undo once to restore the numbers"
        if problems:
            out["mismatches"] = problems
    return out


@mcp.tool()
async def unify_notation(mute_signs: str | None = None) -> dict[str, Any]:
    """Write the same thing the same way everywhere, in the main score and the
    parts, as ONE undo step. The main score's tab must be in front. Rules in
    config/layout.yaml (`texts`, `chords`):

    - texts: a capital at the start, mutes by their name ("harmon.", "Harmon
      mute" -> "Harmon"), and texts that differ only by case, spaces or
      punctuation take the most frequent form;
    - chord symbols: Cm7 -> C-7, Cm7(b5) -> C07 (barred circle), Cdim7 -> Co7 (circle),
      Cmaj7 -> C^ (triangle), Cmaj9 -> C^9; alterations from the highest to
      the lowest, 7(b9,b13) -> 7(b13b9), so that the highest is on top;
      b9, #9, #11, b13 always in parentheses, G7b9sus4 -> G7sus4(b9), and a
      sus chord with alterations is not stacked (its 4 stays full size);
    - "o" stacked over "+" on a note -> "+/o", "+" over "o" -> "o/+";
    - the instrument name at the top of each part: Saxophone -> Sax.
      (`part_names`); the main score keeps its names.

    Args:
        mute_signs: "+/o" or "o/+", only when the user says that all the pairs
            of this score are meant that way: those in the other order are
            turned around, also the ones joined earlier.

    Returns each change with its staves and measures.
    """
    if mute_signs not in (None, "+/o", "o/+"):
        raise ToolError('[bad_request] mute_signs must be "+/o" or "o/+" (nothing was changed)')
    cfg = layout.load_config()
    before = await _part_layout(None, main_required=True)
    plan = notation.plan(before["main"], cfg, mute_signs)
    names = notation.name_changes(before["parts"], cfg)
    out: dict[str, Any] = {"verified": True, "changed": layout.notation_changes(before["main"], plan)}
    if names:
        out["part_names"] = [{k: n[k] for k in ("part", "was", "now")} for n in names]
    if not out["changed"] and not names:
        return out
    await _call("unifyNotation", {**plan, "names": names}, timeout=SLOW_TIMEOUT)
    after = await _part_layout(None, main_required=True)
    pairs = [("main score", before["main"], after["main"])] + [
        (a["title"], a["content"], b["content"]) for a, b in zip(before["parts"], after["parts"])]
    problems = [f"{title}: still written the old way" for title, _, b in pairs if any(notation.plan(b, cfg, mute_signs).values())]
    problems += [f"{title}: something else changed" for title, a, b in pairs
                 if notation.unchanged(a) != notation.unchanged(b)]
    problems += [f"{title}: +/o signs lost or different" for title, a, b in pairs
                 if notation.signs(a, mute_signs) != notation.signs(b)]
    problems += [f"{n['part']}: still named {n['was']}" for n in notation.name_changes(after["parts"], cfg)]
    # Transposing parts: each chord symbol still has the root of the main score's.
    sections = layout.score_sections(after)
    if len(layout.check_chords_agree(after, sections, cfg)) > len(layout.check_chords_agree(before, sections, cfg)):
        problems.append("chord symbols differ between the score and the parts")
    out["verified"] = not problems
    out["undo"] = "call undo once to restore the old notation"
    if problems:
        out["mismatches"] = problems
    return out


@mcp.tool()
async def announce_mutes() -> dict[str, Any]:
    """Tell brass players to change mutes ahead of time: "To cup" ("To Harmon",
    "To plunger"...) on the first rest after the last notes played without that
    mute, in the main score and the parts, as ONE undo step. The main score's
    tab must be in front.

    From one mute to another too. Nothing is written where the change is already
    announced on those rests, where the mute itself is written over the rests in
    an earlier bar than the entry, or where the same mute is only repeated.
    Existing texts are never moved or removed. Repeats and jumps are not
    followed: bars are taken in written order.

    Returns `written` (measure = the muted entry, written_in = the bar of the
    new text); `no_rest`: mutes with no rest, or too short a one, to put them
    in; `to_check`: a "To ..." that names another mute, or comes before the
    last notes without it. Report the last two, the user corrects them.
    """
    cfg = layout.load_config()
    before = await _part_layout(None, main_required=True)
    plan = mutes.plan(before, cfg)
    out: dict[str, Any] = {"verified": True, "written": plan["report"]}
    out.update({k: plan[k] for k in ("no_rest", "to_check") if plan[k]})
    if not plan["items"]:
        return out
    await _call("writeText", mutes.request(before["main"], plan["items"]))
    after = await _part_layout(None, main_required=True)
    problems = [f"{r['name']}, bar {r['measure']}: not announced" for r in mutes.plan(after, cfg)["report"]]
    if mutes.without(before["main"], []) != mutes.without(after["main"], plan["items"]):
        problems.append("something else changed in the score: undo this and report it")
    count = lambda raw: sum(len(p["content"]["wording"]) for p in raw["parts"])
    if before["parts"] and count(after) < count(before) + len(plan["items"]):
        problems.append("texts missing in the parts (an instrument without a part?)")
    out["verified"] = not problems
    out["undo"] = "call undo once to remove these texts"
    if problems:
        out["mismatches"] = problems
    return out


@mcp.tool()
async def simplify_keys() -> dict[str, Any]:
    """Make the parts of transposing instruments easy to read in their written
    key, as ONE undo step. The main score's tab must be in front. Concert pitch
    (notes, keys, chord symbols) never changes.

    MuseScore already writes the key with fewer accidentals (concert F# is Ab
    for a trumpet, not G#), but then spells foreign notes badly. This corrects:
    - notes: no double sharps or flats; in a key replaced by its enharmonic, the
      notes follow the chord symbol (over E7: A B C, not Bbb Cb Dbb);
    - chord symbols in the parts: E7, not Fb7. Those no longer follow a text
      typed later in the main score: run this again after changing one.

    Returns `notes` and `chords`, before and after in written pitch, and `keys`:
    parts still written with 7 sharps or flats because of a setting only the
    user can change (`keys_fix`); run this again after that.
    """
    before = await _call("getSpelling", timeout=SLOW_TIMEOUT)
    todo = keys.plan(before)
    out: dict[str, Any] = {"verified": True, **{k: v for k, v in keys.report(before, todo).items() if v or k != "keys"}}
    if "keys" in out:
        out["keys_fix"] = keys.SETTING
    if not before["parts"]:
        out["note"] = "no parts of transposing instruments yet: only the notes were checked, not the chord symbols"
    if not todo["notes"] and not todo["chords"]:
        return out
    await _call("setSpelling", todo, timeout=SLOW_TIMEOUT)
    after = await _call("getSpelling", timeout=SLOW_TIMEOUT)
    problems = []
    if any(keys.plan(after).values()):
        problems.append("some spellings are still the old ones")
    if keys.unchanged(before) != keys.unchanged(after):
        problems.append("something else changed")
    out["verified"] = not problems
    out["undo"] = "call undo once to restore the old spellings"
    if problems:
        out["mismatches"] = problems
    return out


@mcp.tool()
async def title_sections(titles: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Give each section a boxed rehearsal letter on its first barline and its
    title beside it, in the main score and the parts, as ONE undo step. The main
    score's tab must be in front.

    Without arguments, rehearsal marks that hold a name ("Chorus 2") become
    letters A, B, C... in order, and the names become the titles. Letters
    already there are kept when no mark holds a name.

    Args:
        titles: [{"measure": 81, "title": "Congas chorus"}] to set or change
            titles, at measures that have a rehearsal mark; "" removes one.
            The others keep theirs.

    Titles say who or what (Intro, Congas chorus); the style (Latin, Swing)
    goes in a system text (write_text). Returns all the sections.
    """
    before = await _part_layout(None, main_required=True)
    try:
        plan = layout.plan_titles(before["main"], titles)
    except layout.LayoutError as e:
        raise ToolError(f"[bad_request] {e} (nothing was changed)") from e
    out: dict[str, Any] = {"verified": True, "changed": len(plan["items"]), "sections": plan["sections"]}
    if plan["items"]:
        await _call("setSectionTitles", {"items": plan["items"]})
        after = await _part_layout(None, main_required=True)
        want = [(s["letter"], s["title"] or None) for s in plan["sections"]]
        pairs = [(before["main"], after["main"])] + [(a["content"], b["content"])
                                                     for a, b in zip(before["parts"], after["parts"])]
        wrong = [i for i, (_, b) in enumerate(pairs) if list(layout.section_marks(b).values()) != want]
        same = all(layout.without_rehearsal_marks(a) == layout.without_rehearsal_marks(b) for a, b in pairs)
        out["verified"] = not wrong and same
        out["undo"] = "call undo once to restore the old rehearsal marks"
        if wrong:
            out["still_wrong"] = [(["main score"] + [p["title"] for p in after["parts"]])[i] for i in wrong]
        if not same:
            out["mismatches"] = ["something else changed in the score: undo this and report it"]
    return out


@mcp.tool()
async def match_section_pages() -> dict[str, Any]:
    """Give the parts of a section (saxes, trumpets, trombones:
    `sections_alike` in config/layout.yaml) the same pages and lines where it
    works: ONE undo step per part changed. Run it after apply_part_layout,
    before align_sections. Takes a minute or two.

    In each section, every part's layout is tried on the others in MuseScore.
    A part keeps its own when the other would add a page, split a chorus, spoil a
    page turn or make lines clearly worse; it may also take only the first
    pages (a soloist). Breaks in the parts changed are replaced, also those
    made by hand.

    Returns the parts changed, the number of undos, and per section where
    the pages start in each part when they still differ (`different`):
    that is not a fault.
    """
    cfg = layout.load_config()
    before = await _part_layout(None)
    sections = layout.score_sections(before)
    parts = [layout.make_part(p, sections, cfg) for p in before["parts"]]
    out: dict[str, Any] = {"verified": True, "changed": [], "undos": 0}

    async def attempt(now: layout.Part, want: dict[int, str]) -> tuple[layout.Part, dict[str, Any]]:
        request, locks = layout.break_request(now, want, True), []
        tried = now
        for _ in range(2):  # the second time with the lines that have to be locked
            tried = layout.make_part(
                await _call("setPartBreaks", {"part": now.title, "trial": True, **request}), sections, cfg)
            more = [x for x in layout.squeezed(now, want, True, tried, cfg) if x not in locks]
            if not more:
                break
            locks += more
            request = layout.break_request(now, want, True, locks)
        return tried, request

    problems = []
    for group in layout.alike_groups(parts, cfg).values():
        best, chosen = layout.total_unlike(group), {}
        models: list[layout.Part] = []
        for p in group:
            if best > (0, 0) and all(layout.unlike(p, m) != (0, 0) for m in models):
                models.append(p)
        for model in models:
            result, requests = [], {}
            for now in group:
                take, n_pages = now, max(model.page_of_line, default=0) + 1
                seen = [layout.ends_of(now)]
                for pages in range(n_pages, 0, -1):
                    want = layout.ends_like(now, model, pages)
                    if now is model or layout.unlike(take, model) == (0, 0) or want in seen:
                        continue
                    seen.append(want)
                    tried, request = await attempt(now, want)
                    if layout.good_enough(tried, now, cfg) and layout.unlike(tried, model) < layout.unlike(take, model):
                        take, requests[now.title] = tried, request
                result.append(take)
            if layout.total_unlike(result) < best:
                best, chosen = layout.total_unlike(result), {
                    t: (r, next(p for p in result if p.title == t)) for t, r in requests.items()}
        for title, (request, expected) in chosen.items():
            if not layout.asks_something(request):
                continue
            await _call("setPartBreaks", {"part": title, "trial": False, **request})
            out["undos"] += 1
            out["changed"].append(title)
            after = await _part_layout([title])
            done = layout.make_part(after["parts"][0], sections, cfg)
            old = next(p for p in before["parts"] if p["title"] == title)
            if layout.unlike(done, expected) != (0, 0):
                problems.append(f"{title}: not laid out as in the trial")
            if layout.part_signature(old) != layout.part_signature(after["parts"][0]):
                problems.append(f"{title}: something else changed")
    after = await _part_layout(None)
    if not layout.same_main(before, after):
        problems.append("the main score changed")
    different = {}
    for name, group in layout.alike_groups([layout.make_part(p, sections, cfg) for p in after["parts"]], cfg).items():
        starts = {p.title: [p.bars[e + 1].number for e, t in layout.ends_of(p).items() if t == "page"] for p in group}
        if len(set(map(tuple, starts.values()))) > 1:
            different[name] = starts
    if different:
        out["different"] = different
    if out["undos"]:
        out["undo"] = f"call undo {out['undos']} times to restore the old breaks"
    if problems:
        out["verified"], out["mismatches"] = False, problems
    return out


@mcp.tool()
async def align_sections() -> dict[str, Any]:
    """Put the section letters and titles of a line at the same height, in the
    main score and all the parts, as ONE undo step. The main score's tab must be in
    front. Run it last: breaks change what is on a line.

    A title that runs into the next letter pushes it up. When it stands over
    a multi-measure rest, the rest is widened, as long as no line changes.

    `too_long` lists the titles that still don't fit, with the parts and the
    share of their length there is room for (`fits`, the smallest): shorten
    them with title_sections, then call this again. Titles are the same in
    all parts. When only a few parts are concerned, fewer sections on that line
    (apply_part_layout with breaks) keep the full title. Usual steps: "Chorus piano / trombone", "Chorus piano / tb", "Chorus
    Pn / Tb", "Chor. P/Tb"; no shorter than needed.
    """
    before = await _part_layout(None, main_required=True)
    out: dict[str, Any] = {"verified": True, "fixed": []}
    crooked = {p["title"] for p in before["parts"] if layout.section_lines(p)}
    if not crooked:
        return out
    await _call("alignSections", {}, timeout=SLOW_TIMEOUT)
    after = await _part_layout(None, main_required=True)
    bars = layout.make_bars(after["main"])
    long: dict[int, dict[str, Any]] = {}
    uneven = []
    for p in after["parts"]:
        lines = layout.section_lines(p)
        if not lines and p["title"] in crooked:
            out["fixed"].append(p["title"])
        uneven += [p["title"] for line in lines if not line["too_long"]]
        for t in (t for line in lines for t in line["too_long"]):
            it = long.setdefault(t["tick"], {"measure": layout.bar_at(bars, t["tick"]).number, "title": t["title"],
                                             "fits": 1, "parts": []})
            it["fits"] = min(it["fits"], t["fits"])
            it["parts"].append(p["title"])
    problems = [f"{a['title']}: something else changed" for a, b in zip(before["parts"], after["parts"])
                if layout.part_signature(a) != layout.part_signature(b) or a["layout"] != b["layout"]]
    if layout.without_rehearsal_marks(before["main"]) != layout.without_rehearsal_marks(after["main"]):
        problems.append("main score: something else changed")
    problems += [f"{t}: letters still at different heights" for t in uneven]
    out["verified"] = not problems
    out["undo"] = "call undo once to restore the old heights and widths"
    if long:
        out["too_long"] = [long[t] for t in sorted(long)]
    if problems:
        out["mismatches"] = problems
    return out


@mcp.tool()
async def remove_repeated_texts() -> dict[str, Any]:
    """Take out of the staff texts what the system text or the section title at
    the same place already says, in the main score and the parts, as ONE undo
    step. The main score's tab must be in front.

    Beside the system text "Swing, laid back", "Swing, congas" becomes
    "congas" and "Swing" is hidden (never deleted). Only whole phrases count:
    "Swing feel" is left alone. Returns each change.
    """
    before = await _part_layout(None, main_required=True)
    plan = layout.plan_repeats(before["main"])
    out: dict[str, Any] = {"verified": True, "changed": plan["report"]}
    if plan["items"]:
        await _call("editStaffTexts", {"items": plan["items"]})
        after = await _part_layout(None, main_required=True)
        left = ["main score"] if layout.plan_repeats(after["main"])["items"] else []
        left += [p["title"] for p in after["parts"] if layout.plan_repeats(p["content"])["items"]]
        pairs = [(before["main"], after["main"])] + [(a["content"], b["content"])
                                                     for a, b in zip(before["parts"], after["parts"])]
        same = all(layout.without_texts(a) == layout.without_texts(b) for a, b in pairs)
        out["verified"] = not left and same
        out["undo"] = "call undo once to restore the old texts"
        if left:
            out["still_wrong"] = left
        if not same:
            out["mismatches"] = ["something else changed in the score: undo this and report it"]
    return out


@mcp.tool()
async def hide_texts_on_rests(parts: list[str] | None = None) -> dict[str, Any]:
    """Make system texts ("to Latin", "Swing"...) over a part's rests invisible
    in that part, as ONE undo step, so that its silent bars regroup.

    A text on the first bar of a section stays, even over a rest. Staff texts
    and mutes are not touched. Texts are hidden, never deleted, and the main
    score doesn't change. Run number_measures afterwards: rests group
    differently.

    Args:
        parts: part titles as in MuseScore's Parts dialog; omit for all.

    Returns what was hidden per part; `missed`: hidden texts that no other
    style text replaces before the player's next entry (report them);
    `hidden_over_music`: system texts hidden in a part where it plays (report
    them, they are not shown again).
    """
    before = await _part_layout(parts)
    plan = layout.plan_texts_on_rests(before)
    out: dict[str, Any] = {"verified": True, "hidden": plan["report"]}
    if plan["jobs"]:
        await _call("hideSystemTexts", {"parts": plan["jobs"]})
        after = await _part_layout(parts)
        left = layout.plan_texts_on_rests(after)["jobs"]
        same = layout.same_main(before, after) and all(
            layout.without_text_visibility(a) == layout.without_text_visibility(b)
            for a, b in zip(before["parts"], after["parts"]))
        out["verified"] = not left and same
        out["undo"] = "call undo once to show the texts again"
        if left:
            out["still_wrong"] = [j["title"] for j in left]
        if not same:
            out["mismatches"] = ["something else changed in the score: undo this and report it"]
    if plan["missed"]:
        out["missed"] = plan["missed"]
    if plan["over_music"]:
        out["hidden_over_music"] = plan["over_music"]
    return out


@mcp.tool()
async def texts_below_staff(parts: list[str] | None = None) -> dict[str, Any]:
    """Move the texts for the player (style, mutes, playing techniques: staff,
    system and technique texts) below the staff in the parts, as ONE undo step.

    Section titles (rehearsal marks), tempo marks, chord symbols and bar
    numbers stay above. In the drum kit only the system texts move: a staff text
    above it may point at a line, like "cowbell" (config/layout.yaml,
    staff_texts_left_alone).
    The main score doesn't change.

    Args:
        parts: part titles as in MuseScore's Parts dialog; omit for all.
    """
    cfg = layout.load_config()
    before = await _part_layout(parts)
    plan = layout.plan_texts_below(before, cfg)
    out: dict[str, Any] = {"verified": True, "changed": plan["report"]}
    if plan["jobs"]:
        await _call("setTextsBelow", {"parts": plan["jobs"]})
        after = await _part_layout(parts)
        left = layout.plan_texts_below(after, cfg)["jobs"]
        same = layout.same_main(before, after) and all(
            layout.part_signature(a) == layout.part_signature(b) for a, b in zip(before["parts"], after["parts"]))
        out["verified"] = not left and same
        out["undo"] = "call undo once to put the texts back"
        if left:
            out["still_wrong"] = [j["title"] for j in left]
        if not same:
            out["mismatches"] = ["something else changed in the score: undo this and report it"]
    return out


@mcp.tool()
async def number_measures(parts: list[str] | None = None) -> dict[str, Any]:
    """Show measure numbers in the parts where a player looks for them, as ONE
    undo step: at section starts, every 4 bars from there (config/layout.yaml, or the user's preferences)
    and at each entry after a rest. The others are hidden.

    Uses MuseScore's own measure numbers, winds and rhythm section alike. The
    main score doesn't change. Not the same as number_section_bars, which
    counts repeated bars within a section. Running it again after the music
    or the rests changed brings the numbers up to date.

    Args:
        parts: part titles as in MuseScore's Parts dialog; omit for all.
    """
    cfg = layout.load_config()
    before = await _part_layout(parts)
    plan = layout.plan_measure_numbers(before, cfg)
    out: dict[str, Any] = {"verified": True, "changed": plan["report"]}
    if plan["jobs"]:
        await _call("setMeasureNumbers", {"parts": plan["jobs"]})
        after = await _part_layout(parts)
        left = layout.plan_measure_numbers(after, cfg)["jobs"]
        same = layout.same_main(before, after) and all(
            layout.part_signature(a) == layout.part_signature(b) for a, b in zip(before["parts"], after["parts"]))
        out["verified"] = not left and same
        out["undo"] = "call undo once to restore the old measure numbers"
        if left:
            out["still_wrong"] = [j["title"] for j in left]
        if not same:
            out["mismatches"] = ["something else changed in the score: undo this and report it"]
    return out


@mcp.tool()
async def apply_part_layout(part: str, breaks: dict[str, list[int]] | str = "auto",
                            mode: str = "keep") -> dict[str, Any]:
    """Write line and page breaks in ONE part, as ONE undo step. The main
    score and the other parts don't change.

    Args:
        part: the part's title, as in get_part_layout.
        breaks: "auto" finds the breaks: it plans by the rules of SPECS.md
            ("Part layout checker"), tries the plan in MuseScore, learns what
            doesn't fit, plans again, and writes the best layout found, or
            nothing when the part can't be improved. Or the breaks to write:
            {"line_breaks_after": [4, 8], "page_breaks_after": [40]}, measure
            numbers.
        mode: "keep" leaves the part's existing breaks in place and adds to
            them; "replace" removes them first. Use "replace" only when the
            user agrees: breaks they made by hand are lost.

    Run hide_chords_on_rests, regroup_rests, hide_texts_on_rests, texts_below_staff,
    number_measures and number_section_bars first: they change how much room
    the bars take. Section bar numbers are centered again in the same step.
    A line of light bars (slashes, repeats, long notes) that MuseScore would
    wrap is locked, so that it stays on one line; "replace" also removes the
    part's old locks.
    Returns the new `pages` and the `findings` left.
    """
    if mode not in ("keep", "replace"):
        raise ToolError('[bad_request] mode must be "keep" or "replace" (nothing was changed)')
    cfg, replace = layout.load_config(), mode == "replace"
    before = await _part_layout([part])
    if not before["parts"]:
        raise ToolError(f"[bad_part] the part {part!r} has not been opened yet (nothing was changed)")
    sections = layout.score_sections(before)
    now = layout.make_part(before["parts"][0], sections, cfg)
    trials = 0
    if breaks == "auto":
        best: tuple[Any, dict[str, list] | None] = (layout.layout_score(now, cfg), None)
        limits = layout.Limits(extra_systems=cfg["auto_extra_systems"], keep_breaks=not replace)
        while trials < cfg["auto_max_trials"]:
            lines, ends, want = layout.plan_breaks(now, cfg, limits)
            request = layout.break_request(now, want, replace, [x for x in limits.lock if x in lines])
            trials += 1
            tried = layout.make_part(
                await _call("setPartBreaks", {"part": part, "trial": True, **request}), sections, cfg)
            score = layout.layout_score(tried, cfg)
            # On a tie the later trial wins: earlier ones overflowed somewhere, and
            # MuseScore, not the plan, chose where.
            if score < best[0] or (score == best[0] and best[1] is not None):
                best = (score, request)
            if not layout.learn(limits, lines, ends, tried, cfg):
                break
        request = best[1] or {}
    else:
        try:
            want = layout.parse_breaks(now, breaks)
        except layout.LayoutError as e:
            raise ToolError(f"[bad_request] {e} (nothing was changed)") from e
        request = layout.break_request(now, want, replace)
        if layout.asks_something(request):
            tried = layout.make_part(
                await _call("setPartBreaks", {"part": part, "trial": True, **request}), sections, cfg)
            request = layout.break_request(now, want, replace, layout.squeezed(now, want, replace, tried, cfg))
    changed = layout.asks_something(request)
    if changed:
        await _call("setPartBreaks", {"part": part, "trial": False, **request})
    after = await _part_layout([part])
    result = layout.check_part(after["parts"][0], sections, cfg)
    out: dict[str, Any] = {"part": part, "changed": changed, "verified": True}
    if changed:
        done = layout.make_part(after["parts"][0], sections, cfg)
        ticks = {b.tick: b.index for b in now.bars}
        expected = {i: t for i, t in layout.current_breaks(now).items() if now.bars[i].tick not in request["clear"]}
        expected |= {ticks[b["tick"]]: b["type"] for b in request["set"]}
        locks = {(ticks[x["start"]], ticks[x["end"]]) for x in request["lock"]}
        expected = {i: t for i, t in expected.items() if t != "line" or i not in {b for _, b in locks}}
        locks |= set() if request["unlock"] else set(now.locked)
        out["verified"] = (layout.current_breaks(done) == expected and set(done.locked) == locks
                           and layout.same_main(before, after)
                           and layout.part_signature(before["parts"][0]) == layout.part_signature(after["parts"][0]))
        out["undo"] = "call undo once to restore the part's old breaks"
    if trials:
        out["trials"] = trials
    out |= {k: result[k] for k in ("pages", "breaks", "findings")}
    return out


@mcp.tool()
async def piano_staves() -> dict[str, Any]:
    """Piano parts on one treble staff, with the bass staff only on the lines where the
    left hand is written, as ONE undo step. The main score's tab must be in front.

    Where both staves have the same slashes, the bass staff's become rests (main score
    and part) and its chord symbols are hidden if the treble shows them. Written
    notes are never touched or moved. The main score keeps both staves. Run it before
    apply_part_layout, which then starts lines where the left hand enters or
    stops when that gives reasonable lines.

    `left_alone`: slashes of another rhythm in the bass staff. `still_shown`: lines
    where a text, a dynamic or a chord symbol keeps an empty bass staff. `by_hand`:
    MuseScore 4.6 can't hide the staff from a plugin.
    """
    cfg = layout.load_config()
    before = await _part_layout(None, main_required=True)
    plan = piano.plan(before, cfg)
    titles = [p["title"] for p in before["parts"] if piano.two_hands(p["content"], cfg) is not None]
    out: dict[str, Any] = {"verified": True, "cleared": plan["report"], "parts": titles}
    if plan["left_alone"]:
        out["left_alone"] = plan["left_alone"]

    def shown(raw: dict, kept: bool) -> list[dict[str, str]]:
        return [{"part": p["title"], "measures": layout.span(layout.make_bars(p["content"]), a, b)}
                for p in raw["parts"] for a, b, mark in piano.empty_lines(p, cfg) if mark == kept]

    after = before
    if plan["clear"] or plan["hide"] or shown(before, False):
        done = await _call("pianoStaves", {"clear": plan["clear"], "hide": plan["hide"], "parts": titles},
                           timeout=SLOW_TIMEOUT)
        after = await _part_layout(None, main_required=True)
        problems = [f"{f['name']}, bars {f['measures']}: slashes still there" for f in piano.plan(after, cfg)["report"]]
        if piano.without_bass(before, cfg) != piano.without_bass(after, cfg):
            problems.append("main score: something else changed")
        problems += [f"{a['title']}: the part changed" for a, b in zip(before["parts"], after["parts"])
                     if a["title"] not in titles and layout.part_signature(a) != layout.part_signature(b)]
        if done["supported"]:
            problems += [f"{s['part']}, bars {s['measures']}: the empty bass staff still shows" for s in shown(after, False)]
        elif shown(after, False):
            out["by_hand"] = ("MuseScore 4.6: in the piano part's tab, Instruments panel, settings of the piano: hide "
                              "each staff when it is empty")
        out["verified"] = not problems
        out["undo"] = "call undo once to restore the slashes and the bass staff"
        if problems:
            out["mismatches"] = problems
    if shown(after, True):
        out["still_shown"] = shown(after, True)
    return out


@mcp.tool()
async def prepare_conductor(paper: str | None = None) -> dict[str, Any]:
    """Lay out the main score for the conductor, as ONE undo step: landscape,
    two-sided, the title alone on page 1 so that pages 2-3 are the first opening, one system per
    page, 8 bars or so (config/layout.yaml, conductor), the largest staves that
    fit, every bar numbered above the top staff and the piano. Pages are turned
    (after 3, 5, 7...) at the end of a section where possible, else 8 or 4 bars
    into one. The main score's tab must be in front. The parts don't change.

    Replaces all the line and page breaks of the main score. Run it after
    everything that changes the main score (fonts, titles, texts).

    Staff and system texts dragged by hand (a negative minimum distance, which
    lets them into the staff) get the style's distance: `dragged_texts_reset`.
    Their copies in the parts move too: `parts_relaid` names the parts whose
    lines or pages changed; lay them out again with apply_part_layout.

    Returns `openings` (bars on each pair of pages), `turns_inside_a_section`
    and `staff_space` in mm (below 0.9 is hard to read from a stand: larger paper
    helps). `changed` is false when the score was already laid out this way.

    Args:
        paper: "A3" or "A4", only when the user asks for one; omit for the usual
            one (config/layout.yaml, A3).
    """
    cfg = layout.load_config()
    paper = (paper or cfg["conductor"]["paper"]).upper()
    if paper not in cfg["conductor"]["papers"]:
        raise ToolError(f"bad_paper: {paper} is not one of {', '.join(cfg['conductor']['papers'])} (config/layout.yaml)")
    cfg["conductor"]["paper"] = paper
    before = await _part_layout(None, main_required=True)
    bars = layout.make_bars(before["main"])
    sections = layout.find_sections(before["main"])
    style = conductor.page_style(cfg)
    numbers = conductor.staff_numbers(before["main"]["staves"], bars, cfg)
    small, large = cfg["conductor"]["staff_space"]
    sizes = [round(large - i * 0.05, 2) for i in range(int((large - small) / 0.05 + 1.001))]
    now = await _call("getConductor", {"style": style}, timeout=SLOW_TIMEOUT)
    dragged = layout.dragged_texts(before["main"])

    too_wide: set[tuple[int, int]] = set()
    for _ in range(cfg["auto_max_trials"]):
        pages = conductor.plan_pages(len(bars), sections, cfg, too_wide)
        if not conductor.problems(now, pages, bars, numbers, cfg) and not dragged:
            return {"verified": True, "changed": False, "paper": paper, "staff_space": round(now["staff_space"], 2),
                    **conductor.report(pages, bars, sections)}
        request = {"style": style, "page_ends": [bars[b].tick for _, b in pages[:-1]], "staff_numbers": numbers,
                   "staff_spaces": sizes, "chord_distance": cfg["conductor"]["chord_distance"],
                   "reset_dragged": bool(dragged)}
        trial = await _call("setConductor", {**request, "trial": True}, timeout=SLOW_TIMEOUT)
        split = conductor.split_pages(pages, bars, trial)
        if not split - too_wide:
            break
        too_wide |= split
    await _call("setConductor", {**request, "staff_spaces": [trial["staff_space"]]}, timeout=SLOW_TIMEOUT)

    state = await _call("getConductor", {"style": style}, timeout=SLOW_TIMEOUT)
    after = await _part_layout(None, main_required=True)
    mismatches = conductor.problems(state, pages, bars, numbers, cfg)
    if layout.dragged_texts(after["main"]):
        mismatches.append("texts dragged by hand still there")
    if layout.part_signature({"content": before["main"]}) != layout.part_signature({"content": after["main"]}):
        mismatches.append("main score: something else changed")
    moved = [(a, b) for a, b in zip(before["parts"], after["parts"]) if not conductor.same_part(a, b)]
    relaid = [a["title"] for a, b in moved if dragged and conductor.relaid(a, b)]
    mismatches += [f"{a['title']}: the part changed" for a, b in moved if a["title"] not in relaid]
    out = {"verified": not mismatches, "changed": True, "paper": paper, "staff_space": round(state["staff_space"], 2),
           **conductor.report(pages, bars, sections), "undo": "call undo once to restore the old pages"}
    if dragged:
        out["dragged_texts_reset"] = [{k: d[k] for k in ("measure", "name", "text")} for d in dragged]
    if relaid:
        out["parts_relaid"] = relaid
        out["next"] = "apply_part_layout(part) for each of parts_relaid: their texts moved, then get_part_layout()"
    if state["hidden_numbers"]:
        out["numbers_hidden_by_hand"] = [layout.bar_at(bars, t).number for t in state["hidden_numbers"]]
    if mismatches:
        out["mismatches"] = mismatches
    return out


@mcp.tool()
async def undo() -> dict[str, Any]:
    """Undo the last change in MuseScore (one step, e.g. one whole write_passage)."""
    # Undoing use_fonts is as slow as writing it, and a timeout would invite a second undo.
    return await _call("undo", timeout=SLOW_TIMEOUT)


def main() -> None:
    # stdout carries the MCP protocol: log to stderr only.
    logging.basicConfig(
        stream=sys.stderr,
        level=logging.DEBUG if os.environ.get("MUSESCORE_BRIDGE_DEBUG") == "1" else logging.WARNING,
        format="%(asctime)s %(name)s %(levelname)s %(message)s",
    )
    # Create the shared secret before the plugin's first request (D3).
    ensure_token()
    logging.getLogger("musescore_bridge").debug("token file: %s", token_path())
    mcp.run()


if __name__ == "__main__":
    main()
