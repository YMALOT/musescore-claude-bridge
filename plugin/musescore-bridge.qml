// MuseScore Bridge: WebSocket server that lets the Python MCP server
// (server/) read and write the open score.
//
// Target: MuseScore Studio 4.6.x and 4.7.x (DECISIONS.md, D18). Uses the
// built-in plugin API `api.websocketserver` (MuseScore >= 4.4.2). Verified
// against the 4.6.5 and 4.7.7 sources (identical in both),
// src/framework/network/api/websocketserverapi.{h,cpp}:
//   listen(port, onNewConnected(id)), onMessage(id, fn(text)), send(id, text).
// Comments below cite the 4.6.5 source; every call, property and enum this
// file uses was checked again against 4.7.7 (D18). Only undo changed.
// Known limits of that API (see DECISIONS.md, D3):
//   - listen() binds QHostAddress::Any (all interfaces), not 127.0.0.1;
//   - listen() does not report failure (e.g. port already in use);
//   - there is no way to stop the server except closing this plugin.
//
// Bootstrap pattern adapted from tskovlund/mcp-score
// (src/mcp_score/musescore/plugin/mcp-score-bridge.qml), MIT License,
// Copyright (c) 2026 Thomas Skovlund Hansen.
// Adding voltas, markers and jumps (writeRepeats) follows
// ghchen99/mcp-musescore (musescore-mcp-websocket.qml), MIT License,
// Copyright (c) 2025 George Chen.
//
// Protocol: each message is a JSON object
//   {"id": <int>, "command": <string>, "params": {...}}
// and each reply echoes the id with either "result" or "error":
//   {"id": <int>, "result": ...}
//   {"id": <int>, "error": {"code": <string>, "message": <string>}}

import QtQuick 2.15
import MuseScore 3.0
import FileIO 3.0

MuseScore {
    id: root
    title: "MuseScore Bridge"
    description: "WebSocket bridge between the open score and the musescore-bridge MCP server."
    version: "0.35.1"
    categoryCode: "composing-arranging-tools"

    // A dialog plugin stays alive (and keeps its server) while its window is
    // open. MuseScore 4 has no persistent dock plugins.
    pluginType: "dialog"
    // Start without a score; commands that need one report it.
    requiresScore: false
    // Compact status strip; enlarge the window to see the message log.
    width: 380
    height: 48

    // Edit here to change the port; set MUSESCORE_BRIDGE_PORT on the Python
    // side to match.
    readonly property int serverPort: 8765
    // Log every message in the window (and via console.log).
    readonly property bool debug: true
    readonly property int maxLogLines: 200

    property string statusText: "Starting..."
    property color statusColor: "#444444"
    property int requestCount: 0
    property string lastRequest: "-"

    ListModel { id: logModel }

    // ── Helpers ─────────────────────────────────────────────────────

    function museScoreVersion() {
        return mscoreMajorVersion + "." + mscoreMinorVersion + "." + mscoreUpdateVersion;
    }

    // Falls, doits, plops, scoops (ChordLine) through Cursor.add (D27):
    // Score::undoAddElement runs `oldChordLine->note()->pitch()` for every
    // staff it adds the line to, the original one included (dom/edit.cpp in
    // 4.6.5, editing/edit.cpp in 4.7.7, same code), and a plugin can't set
    // a chord line's note (no API property; ChordLine::m_note starts as
    // nullptr). 4.7.7 segfaults on every such add (live, 2026-12-08). On
    // 4.6.5 they were seen to work (2026-12-04, score without parts), which
    // the source doesn't explain, so they stay allowed there only without
    // linked parts. 4.7 goes another way, with or without parts (D36):
    // addChordLines below.
    function chordLinesByClone() {
        return mscoreMajorVersion === 4 && mscoreMinorVersion === 7;
    }

    function chordLinesWritable(score) {
        return chordLinesByClone()
            || (mscoreMajorVersion === 4 && mscoreMinorVersion === 6 && score.excerpts.length === 0);
    }

    function addLog(line) {
        var stamp = Qt.formatTime(new Date(), "hh:mm:ss");
        console.log("[musescore-bridge]", line);
        logModel.append({ text: stamp + "  " + line });
        if (logModel.count > maxLogLines) {
            logModel.remove(0, logModel.count - maxLogLines);
        }
    }

    // Keep log lines readable: replies to read commands can be large.
    function clip(s) {
        return s.length > 300 ? s.substring(0, 300) + "... (" + s.length + " chars)" : s;
    }

    function hasWebSocketApi() {
        return typeof api !== "undefined"
            && api !== null
            && api.websocketserver !== undefined
            && api.websocketserver !== null;
    }

    // ── Commands ────────────────────────────────────────────────────

    function cmdPing(params) {
        var score = root.curScore;
        return {
            pong: true,
            musescore_version: museScoreVersion(),
            plugin_version: root.version,
            score_open: !!score,
            // `title` is the score property workTitle; `scoreName` is the
            // file/tab name. Either may be empty.
            score_title: score ? score.title : null,
            score_name: score ? score.scoreName : null
        };
    }

    // ── Reading (M1) ────────────────────────────────────────────────
    //
    // The plugin returns raw data (ticks, MIDI + TPC, fractions as {n, d});
    // the Python side converts to measure/offset, spelled pitch names and
    // parsed chord symbols. API calls verified against the 4.6.5 source,
    // src/engraving/api/v1/*.h, unless noted:
    //   - Note.pitch is concert MIDI pitch; Note.tpc1 is the concert TPC,
    //     tpc2 the transposed one (elements.h; dom/note.h "tpc1 non
    //     transposed"). Neither depends on the Concert Pitch toggle.
    //   - Staff.transpose(tick) returns the instrument's real transposition
    //     (dom/staff.cpp, Staff::transpose).
    //   - Displayed measure number = MeasureBase.no + 1; `no` already
    //     includes noOffset and excluded ("irregular") measures
    //     (rendering/score/measurelayout.cpp, adjustMeasureNo and l.1302).
    //   - Selection.endStaff is EXCLUSIVE although the API doc says
    //     "included" (dom/select.h: `staffEnd // exclusive`;
    //     api selection.cpp selectRange: "endStaff ... excluded").
    //   - Chord symbol text on a transposing staff follows the Concert Pitch
    //     toggle: toggling it rewrites the harmonies (dom/score.cpp,
    //     cmdConcertPitchChanged -> undoTransposeHarmony). We report
    //     `concert_pitch` so Python can bring the text back to concert.
    //   - Enums are reached through the plugin item (root.Element,
    //     root.Segment), as in tskovlund/mcp-score's editing.js.

    function requireScore() {
        if (!root.curScore) {
            throw { code: "no_score", message: "No score is open in MuseScore." };
        }
        return root.curScore;
    }

    function frac(f) {
        return f ? { n: f.numerator, d: f.denominator } : null;
    }

    function concertPitchShown(score) {
        // MStyle.value(key) with the Sid name (api style.h).
        try {
            return !!score.style.value("concertPitch");
        } catch (e) {
            return null;
        }
    }

    // Every measure, in order. An excluded measure at the very start (a
    // pickup) shares `no` with the next one; number it 0, as musicians do.
    function measureList(score) {
        var out = [];
        var m = score.firstMeasure;
        var i = 0;
        while (m) {
            var number = (i === 0 && m.irregular) ? 0 : m.no + 1;
            out.push({
                m: m,
                index: i,
                number: number,
                tick: m.tick.ticks,
                len: m.ticks.ticks,
                irregular: !!m.irregular,
                timesig: frac(m.timesigNominal)
            });
            m = m.nextMeasure;
            i++;
        }
        return out;
    }

    function measureJson(x) {
        return { index: x.index, number: x.number, tick: x.tick, len: x.len,
                 irregular: x.irregular, timesig: x.timesig };
    }

    function staffInfo(score, idx) {
        var st = score.staves[idx];
        var part = st.part;
        var tr = st.transpose(root.fraction(0, 1));
        var partStaves = part.staves;
        var inPart = 0;
        for (var k = 0; k < partStaves.length; k++) {
            if (partStaves[k].is(st)) {
                inPart = k;
            }
        }
        return {
            index: idx,
            part_name: part.partName,
            long_name: part.longName,
            short_name: part.shortName,
            instrument_id: part.instrumentId,
            transposition: { diatonic: tr.diatonic, chromatic: tr.chromatic },
            is_drum: !!part.hasDrumStaff,
            staff_in_part: inPart,
            staves_in_part: partStaves.length,
            visible: !!st.show
        };
    }

    function checkStaff(score, staff) {
        if (staff === undefined || staff === null || staff < 0 || staff >= score.nstaves) {
            throw { code: "bad_staff", message: "Staff index " + staff + " out of range 0.." + (score.nstaves - 1) };
        }
    }

    function cmdGetScoreInfo(params) {
        var score = requireScore();
        var measures = measureList(score);
        var staves = [];
        var refStaff = -1;
        for (var i = 0; i < score.nstaves; i++) {
            var info = staffInfo(score, i);
            staves.push(info);
            if (refStaff < 0 && !info.is_drum) {
                refStaff = i;
            }
        }
        if (refStaff < 0) {
            refStaff = 0;
        }

        var keys = [];
        var tempos = [];
        var seg = score.firstSegment();
        while (seg) {
            if (seg.segmentType === root.Segment.KeySig) {
                var ks = seg.elementAt(refStaff * 4);
                // Generated: repeated at the start of a line. Old ones stay behind
                // with the key of their time when the lines or the key change.
                if (ks && !ks.generated) {
                    keys.push({ tick: seg.tick, concert_key: ks.concertKey, key: ks.actualKey });
                }
            } else if (seg.segmentType === root.Segment.ChordRest) {
                var ann = seg.annotations;
                for (var a = 0; a < ann.length; a++) {
                    if (ann[a].type === root.Element.TEMPO_TEXT) {
                        // TempoText.tempo is in beats (quarters) per second
                        // (dom/tempotext.cpp, default 2.0 = 120 BPM).
                        tempos.push({ tick: seg.tick, tempo_bps: ann[a].tempo, text: ann[a].text });
                    }
                }
            }
            seg = seg.next;
        }

        var ml = [];
        var barlines = [];
        for (var j = 0; j < measures.length; j++) {
            ml.push(measureJson(measures[j]));
            var bl = endBarLine(score, measures[j].m);
            var bt = bl ? barlineName(bl.barlineType) : null;
            if (bt !== "NORMAL") {
                barlines.push({ index: j, number: measures[j].number, type: bt });
            }
        }
        var marks = [];
        var rms = rehearsalMarks(score);
        for (var r = 0; r < rms.length; r++) {
            var mi = measureAtTick(measures, rms[r].tick);
            marks.push({ tick: rms[r].tick, index: mi ? mi.index : null, number: mi ? mi.number : null,
                         staff: rms[r].el.staffIdx, text: rms[r].el.text, title: isSectionTitle(rms[r].el) });
        }
        return {
            title: score.title,
            name: score.scoreName,
            division: root.division,
            concert_pitch: concertPitchShown(score),
            measures: ml,
            staves: staves,
            key_signatures: keys,
            tempos: tempos,
            barlines: barlines,
            rehearsal_marks: marks,
            repeats: repeatsJson(score, measures),
            // Seconds, repeats and jumps played (Score::duration ->
            // repeatList(true), dom/score.cpp).
            duration: score.duration,
            linked_parts: score.excerpts.length,
            chord_lines_writable: chordLinesWritable(score)
        };
    }

    function measureAtTick(measures, tick) {
        var found = null;
        for (var i = 0; i < measures.length; i++) {
            if (measures[i].tick <= tick) {
                found = measures[i];
            } else {
                break;
            }
        }
        return found;
    }

    function cmdGetSelection(params) {
        var score = requireScore();
        var sel = score.selection;
        var measures = measureList(score);
        if (sel.isRange) {
            var last = measures[measures.length - 1];
            var scoreEnd = last.tick + last.len;
            var startTick = sel.startSegment ? sel.startSegment.tick : 0;
            // endSegment is excluded, and null when the range runs to the end.
            var endTick = sel.endSegment ? sel.endSegment.tick : scoreEnd;
            var startM = measureAtTick(measures, startTick);
            var endM = measureAtTick(measures, endTick - 1);
            var staves = [];
            for (var s = sel.startStaff; s < sel.endStaff; s++) {
                staves.push(staffInfo(score, s));
            }
            return {
                kind: "range",
                division: root.division,
                start_tick: startTick,
                end_tick: endTick,
                start_measure: startM ? measureJson(startM) : null,
                end_measure: endM ? measureJson(endM) : null,
                staves: staves
            };
        }
        var elements = sel.elements;
        if (!elements || elements.length === 0) {
            return { kind: "none" };
        }
        var list = [];
        var max = Math.min(elements.length, 50);
        for (var i = 0; i < max; i++) {
            var e = elements[i];
            var item = { type: e.type, name: e.name, staff: e.staffIdx };
            try {
                var t = e.fraction ? e.fraction.ticks : null;
                item.tick = t;
                var m = (t !== null) ? measureAtTick(measures, t) : null;
                item.measure = m ? m.number : null;
            } catch (err) {
                item.tick = null;
            }
            list.push(item);
        }
        return { kind: "list", division: root.division, count: elements.length, elements: list };
    }

    // Articulation and fermata symbols travel by SMuFL name. Element.symbol
    // is the SymId enum value (api elements.h, SYMBOL; propertyvalue.cpp:
    // SYMID <-> int); root.SymId maps names to values (qmlpluginapi.h).
    // Names checked in 4.6.5 api apitypes.h. Python interprets them.
    readonly property var knownSyms: [
        "articAccent", "articMarcato", "articTenuto", "articStaccato", "articStaccatissimo",
        "articStaccatissimoStroke", "articStaccatissimoWedge", "articAccentStaccato",
        "articMarcatoStaccato", "articMarcatoTenuto", "articTenutoAccent", "articTenutoStaccato",
        "articSoftAccent", "articSoftAccentStaccato", "articSoftAccentTenuto",
        "articSoftAccentTenutoStaccato", "articStress", "articUnstress", "articLaissezVibrer",
        "fermata", "fermataShort", "fermataVeryShort", "fermataLong", "fermataVeryLong",
        "fermataShortHenze", "fermataLongHenze"
    ]
    property var symNames: null

    function symName(value) {
        if (symNames === null) {
            var map = {};
            for (var i = 0; i < knownSyms.length; i++) {
                var variants = [knownSyms[i] + "Above", knownSyms[i] + "Below"];
                for (var k = 0; k < variants.length; k++) {
                    var v = root.SymId[variants[k]];
                    if (v !== undefined) {
                        map[v] = variants[k];
                    }
                }
            }
            symNames = map;
        }
        return symNames[value] === undefined ? null : symNames[value];
    }

    function readEvent(el, segTick) {
        var ev = { tick: segTick, duration: frac(el.duration) };
        if (el.tuplet) {
            ev.tuplet = { actual: el.tuplet.actualNotes, normal: el.tuplet.normalNotes };
        }
        if (el.type === root.Element.CHORD) {
            ev.kind = "chord";
            ev.notes = [];
            var notes = el.notes;
            for (var i = 0; i < notes.length; i++) {
                var nt = notes[i];
                ev.notes.push({ pitch: nt.pitch, tpc1: nt.tpc1, tpc2: nt.tpc2,
                                tie_back: !!nt.tieBack, tie_forward: !!nt.tieForward });
            }
            var grace = el.graceNotes;
            if (grace && grace.length > 0) {
                ev.grace_notes = grace.length;
            }
            var artics = el.articulations;
            if (artics && artics.length > 0) {
                ev.artics = [];
                for (var j = 0; j < artics.length; j++) {
                    ev.artics.push({ sym: symName(artics[j].symbol), name: artics[j].subtypeName() });
                }
            }
            // Falls, doits, plops, scoops are ChordLine elements, listed in
            // ChordRest.elements (api elements.h, since 4.6). M8, D16.
            var attached = el.elements;
            for (var c = 0; attached && c < attached.length; c++) {
                if (attached[c].type === root.Element.CHORDLINE) {
                    if (!ev.lines) {
                        ev.lines = [];
                    }
                    ev.lines.push({ type: attached[c].chordLineType, straight: attached[c].chordLineStraight,
                                    wavy: attached[c].chordLineWavy });
                }
            }
        } else if (el.type === root.Element.REST) {
            ev.kind = "rest";
            if (el.isFullMeasureRest) {
                ev.full_measure = true;
            }
        } else if (el.type === root.Element.MEASURE_REPEAT) {
            ev.kind = "measure_repeat";
        } else {
            ev.kind = "other";
            ev.name = el.name;
        }
        return ev;
    }

    function cmdReadPassage(params) {
        var score = requireScore();
        var staff = params.staff;
        checkStaff(score, staff);
        var startNo = params.start_measure;
        var endNo = params.end_measure;
        var voice = (params.voice === undefined) ? null : params.voice;
        if (voice !== null && (voice < 1 || voice > 4)) {
            throw { code: "bad_voice", message: "Voice must be 1-4 (or null for all), got " + voice };
        }

        var all = measureList(score);
        var picked = [];
        for (var i = 0; i < all.length; i++) {
            if (all[i].number >= startNo && all[i].number <= endNo) {
                picked.push(all[i]);
            }
        }
        if (picked.length === 0) {
            throw { code: "bad_measures", message: "No measures numbered " + startNo + ".." + endNo
                    + " (score has " + all[0].number + ".." + all[all.length - 1].number + ")" };
        }

        var voices = [];
        var firstV = voice === null ? 1 : voice;
        var lastV = voice === null ? 4 : voice;
        for (var v = firstV; v <= lastV; v++) {
            voices.push({ voice: v, events: [] });
        }
        var harmonies = [];
        var dynamics = [];
        var fermatas = [];
        var texts = [];

        for (var p = 0; p < picked.length; p++) {
            var seg = picked[p].m.firstSegment;
            while (seg) {
                if (seg.segmentType === root.Segment.ChordRest) {
                    for (var k = 0; k < voices.length; k++) {
                        var el = seg.elementAt(staff * 4 + voices[k].voice - 1);
                        if (el) {
                            voices[k].events.push(readEvent(el, seg.tick));
                        }
                    }
                }
                // Annotations may also sit on TimeTick segments (positions
                // with no note or rest, MuseScore 4.6 "time tick anchors").
                if (seg.segmentType === root.Segment.ChordRest || seg.segmentType === root.Segment.TimeTick) {
                    var ann = seg.annotations;
                    for (var a = 0; a < ann.length; a++) {
                        if (ann[a].type === root.Element.HARMONY) {
                            harmonies.push({ tick: seg.tick, staff: ann[a].staffIdx, text: ann[a].text,
                                             harmony_type: ann[a].harmonyType, play: ann[a].play });
                        } else if (ann[a].type === root.Element.DYNAMIC && ann[a].staffIdx === staff) {
                            dynamics.push({ tick: seg.tick, track: ann[a].track,
                                            dynamic_type: ann[a].dynamicType, text: ann[a].text });
                        } else if (ann[a].type === root.Element.FERMATA && ann[a].staffIdx === staff) {
                            fermatas.push({ tick: seg.tick, track: ann[a].track, sym: symName(ann[a].symbol) });
                        } else {
                            // System text applies to every staff, whichever carries it.
                            var kind = textKind(ann[a]);
                            if (kind === "system" || (kind && ann[a].staffIdx === staff)) {
                                texts.push({ tick: seg.tick, staff: ann[a].staffIdx, kind: kind, text: ann[a].text,
                                             technique: kind === "technique" ? techniqueName(ann[a].playTechType) : null });
                            }
                        }
                    }
                }
                seg = seg.nextInMeasure;
            }
        }

        var startTick = picked[0].tick;
        var endTick = picked[picked.length - 1].tick + picked[picked.length - 1].len;
        var hairpins = [];
        var slurs = [];
        var spannersUnread = null;
        var wantHairpins = params.hairpins !== false;
        var wantSlurs = (params.slurs === undefined) ? wantHairpins : !!params.slurs;
        if (wantHairpins || wantSlurs) {
            var found = findSpanners(score, [staff], startTick, endTick);
            spannersUnread = found.error;
            for (var hp = 0; wantHairpins && hp < found.hairpins.length; hp++) {
                hairpins.push(hairpinJson(found.hairpins[hp], all));
            }
            for (var sl = 0; wantSlurs && sl < found.slurs.length; sl++) {
                if (voice === null || found.slurs[sl].track === staff * 4 + voice - 1) {
                    slurs.push(slurJson(found.slurs[sl], all));
                }
            }
        }

        var ml = [];
        for (var q = 0; q < picked.length; q++) {
            ml.push(measureJson(picked[q]));
        }
        var staffInfos = {};
        for (var h = 0; h < harmonies.length; h++) {
            var si = harmonies[h].staff;
            if (staffInfos[si] === undefined) {
                staffInfos[si] = staffInfo(score, si);
            }
        }
        return {
            division: root.division,
            concert_pitch: concertPitchShown(score),
            staff: staffInfo(score, staff),
            measures: ml,
            voices: voices,
            harmonies: harmonies,
            harmony_staves: staffInfos,
            dynamics: dynamics,
            fermatas: fermatas,
            texts: texts,
            hairpins: hairpins,
            hairpins_unread: wantHairpins ? spannersUnread : null,
            slurs: slurs,
            slurs_unread: wantSlurs ? spannersUnread : null
        };
    }

    // ── Hairpins (M6) and slurs (M14): finding them ─────────────────
    //
    // The 4.6 plugin API has no list of spanners: they are only reachable
    // through a range selection, whose element list includes the segments of
    // the spanners overlapping the range (dom/select.cpp,
    // updateSelectedElements). That list is rebuilt when a command ends
    // (dom/cmd.cpp, Score::update), and selectRange during a command only
    // records ticks (api selection.cpp). So: open a command, select, close it
    // with rollback (nothing to undo, no undo step left), read the list, then
    // put the user's selection back. Hairpins and slurs hidden by the
    // selection filter are missed. (4.7 has Score.spanners, 4.6.5 doesn't:
    // one path for both.)

    function saveSelection(score) {
        var sel = score.selection;
        if (sel.isRange) {
            var measures = measureList(score);
            var last = measures[measures.length - 1];
            return { range: true,
                     start: sel.startSegment ? sel.startSegment.tick : 0,
                     end: sel.endSegment ? sel.endSegment.tick : last.tick + last.len,
                     startStaff: sel.startStaff, endStaff: sel.endStaff };
        }
        var els = [];
        var list = sel.elements;
        for (var i = 0; i < list.length; i++) {
            els.push(list[i]);
        }
        return { range: false, elements: els };
    }

    function restoreSelection(score, saved) {
        var sel = score.selection;
        sel.clear();
        if (saved.range) {
            sel.selectRange(saved.start, saved.end, saved.startStaff, saved.endStaff);
            return;
        }
        for (var i = 0; i < saved.elements.length; i++) {
            sel.select(saved.elements[i], true);
        }
    }

    function containsStaff(list, idx) {
        for (var i = 0; i < list.length; i++) {
            if (list[i] === idx) {
                return true;
            }
        }
        return false;
    }

    // False if it was there already (a spanner has one segment per system).
    function pushOnce(list, sp) {
        for (var i = 0; i < list.length; i++) {
            if (list[i].is(sp)) {
                return false;
            }
        }
        list.push(sp);
        return true;
    }

    // Track of a slur's last note; unset (negative here) means the start's,
    // as Spanner::effectiveTrack2 (dom/spanner.h).
    function slurEndTrack(sp) {
        return sp.spannerTrack2 >= 0 ? sp.spannerTrack2 : sp.track;
    }

    // On the given staves: hairpins that START in [startTick, endTick), and
    // slurs that touch it. A slur's end tick is the START of its last note
    // (Score::addSlur: setTick2(secondChordRest->tick())), so one ending on
    // the first note of the range touches it, but the selection only lists
    // spanners with tick2 > range start (dom/select.cpp): select from the
    // measure before.
    // Must not be called inside an open command (it opens its own).
    function findSpanners(score, staves, startTick, endTick) {
        var lo = staves[0], hi = staves[0];
        for (var s = 1; s < staves.length; s++) {
            lo = Math.min(lo, staves[s]);
            hi = Math.max(hi, staves[s]);
        }
        var before = startTick > 0 ? measureAtTick(measureList(score), startTick - 1) : null;
        var saved = saveSelection(score);
        var out = { hairpins: [], slurs: [], error: null };
        score.startCmd("Claude: find hairpins and slurs");
        var ok = score.selection.selectRange(before ? before.tick : startTick, endTick, lo, hi + 1);
        score.endCmd(true);
        if (!ok) {
            out.error = "range selection refused";
        } else {
            var els = score.selection.elements;
            for (var i = 0; i < els.length; i++) {
                var isSlur = els[i].type === root.Element.SLUR_SEGMENT;
                if (!isSlur && els[i].type !== root.Element.HAIRPIN_SEGMENT) {
                    continue;
                }
                var sp = els[i].spanner;
                var t = sp.spannerTick.ticks;
                if (t >= endTick || !containsStaff(staves, sp.staffIdx)) {
                    continue;
                }
                if (isSlur && t + sp.spannerTicks.ticks >= startTick) {
                    pushOnce(out.slurs, sp);
                } else if (!isSlur && t >= startTick) {
                    pushOnce(out.hairpins, sp);
                }
            }
        }
        restoreSelection(score, saved);
        return out;
    }

    function slurJson(sp, measures) {
        var t = sp.spannerTick.ticks;
        var end = t + sp.spannerTicks.ticks;
        var sm = measureAtTick(measures, t);
        var em = measureAtTick(measures, end);
        return { tick: t, end_tick: end, track: sp.track, end_track: slurEndTrack(sp),
                 start_measure: { number: sm.number, tick: sm.tick },
                 end_measure: { number: em.number, tick: em.tick } };
    }

    function hairpinJson(sp, measures) {
        var t = sp.spannerTick.ticks;
        var end = t + sp.spannerTicks.ticks;
        // The measure the hairpin ends in: a hairpin ending on a barline
        // closes the measure before it.
        var em = measureAtTick(measures, end - 1);
        return { tick: t, end_tick: end, type: sp.hairpinType, track: sp.track, staff: sp.staffIdx,
                 end_measure: em ? { number: em.number, tick: em.tick } : null };
    }

    // ── Writing (M2) ────────────────────────────────────────────────
    //
    // Python sends a complete, gap-free sequence of events covering whole
    // measures in one staff/voice (rests included), already validated, with
    // concert MIDI pitch + tpc1 (concert) + tpc2 (written) per note. All of
    // it happens inside ONE undo step. Verified in the 4.6.5 source:
    //   - api Score.startCmd() "lock[s] the undo stack, so that all changes
    //     made by the plugin, including PluginAPI::cmd(), are committed as a
    //     single command" (api/v1/score.cpp). endCmd(true) rolls it all back.
    //   - Cursor.addNote(pitch, addToChord): addToChord adds to the chord
    //     just entered (dom/noteentry.cpp addPitch, is.lastSegment()). The
    //     spelling is MuseScore's choice (NoteVal(pitch)), so tpc1/tpc2 are
    //     set afterwards; property writes use undoChangeProperty
    //     (api scoreelement.cpp ScoreElement::set).
    //   - Ties: never newElement(Element.TIE) (crashes MuseScore). We select
    //     the first note and run the "tie" action (cmdToggleTie, which ties
    //     to the next note of the same pitch: dom/edit.cpp).

    function chordAt(score, track, tick) {
        var seg = score.findSegmentAtTick(root.Segment.ChordRest, root.fractionFromTicks(tick));
        if (!seg) {
            return null;
        }
        var el = seg.elementAt(track);
        return (el && el.type === root.Element.CHORD) ? el : null;
    }

    function noteWithPitch(chord, pitch) {
        var notes = chord.notes;
        for (var i = 0; i < notes.length; i++) {
            if (notes[i].pitch === pitch) {
                return notes[i];
            }
        }
        return null;
    }

    function fail(code, message) {
        throw { code: code, message: message };
    }

    function writeEvents(score, track, startTick, events) {
        var cursor = score.newCursor();
        cursor.track = track;
        // rewindToFraction, not rewindToTick: rewindToTick then skips to the
        // next segment that has an element in this track (nextInTrack), which
        // jumps ahead in an empty voice 2-4 (api cursor.cpp). addPitch fills
        // an empty voice with rests itself (expandVoice, dom/noteentry.cpp).
        cursor.rewindToFraction(root.fractionFromTicks(startTick));
        if (cursor.tick !== startTick) {
            fail("write_failed", "Could not place the cursor at tick " + startTick + " (got " + cursor.tick + ")");
        }
        for (var i = 0; i < events.length; i++) {
            var ev = events[i];
            if (cursor.tick !== ev.tick) {
                fail("write_failed", "Cursor at tick " + cursor.tick + ", expected " + ev.tick + " (event " + i + ")");
            }
            if (ev.tuplet) {
                startTuplet(cursor, ev, i);
            }
            // Inside a tuplet ev.duration is the written value (D25).
            cursor.setDuration(ev.duration.n, ev.duration.d);
            if (ev.notes.length === 0) {
                cursor.addRest();
            } else {
                cursor.addNote(ev.notes[0].pitch, false);
                for (var k = 1; k < ev.notes.length; k++) {
                    cursor.addNote(ev.notes[k].pitch, true);
                }
            }
        }
    }

    // ── Tuplets (M12, DECISIONS.md D25) ─────────────────────────────
    // Verified in the 4.6.5 and 4.7.7 sources (same code, types renamed):
    //   - Cursor.addTuplet(ratio, span) (api cursor.cpp): refuses (LOGW
    //     only, no error) a tuplet crossing the barline or whose base value
    //     span/normal isn't a note value; otherwise expandVoice, changeCRlen
    //     of the chord/rest at the cursor to `span`, then
    //     Score::cmdCreateTuplet (dom/edit.cpp; editing/edit.cpp in 4.7.7),
    //     which replaces it with `actual` rests of the base value through
    //     undoAddCR. The cursor is left on the tuplet's first rest with the
    //     input duration set to the base value.
    //   - Notes then go in with the WRITTEN value: addPitch/enterRest ->
    //     setNoteRest, which finds the tuplet of the rest it lands on and
    //     limits makeGap to it (dom/cmd.cpp). This is how note input fills
    //     a tuplet in MuseScore itself.
    //   - addTuplet fails silently, so the result is checked here.
    //   - removeElement(tuplet) -> Score::deleteItem -> cmdDeleteTuplet(t,
    //     replaceWithRest=true): undoable, nested tuplets included, leaves a
    //     rest of the tuplet's length (dom/edit.cpp).
    function startTuplet(cursor, ev, i) {
        var t = ev.tuplet;
        cursor.addTuplet(root.fraction(t.actual, t.normal), root.fraction(t.span.n, t.span.d));
        var el = cursor.element;
        if (cursor.tick !== ev.tick || !el || !el.tuplet
                || el.tuplet.actualNotes !== t.actual || el.tuplet.normalNotes !== t.normal) {
            fail("write_failed", "Could not create the " + t.actual + ":" + t.normal + " tuplet at tick "
                 + ev.tick + " (event " + i + ")");
        }
    }

    // Old tuplets in the range would trap the new notes (setNoteRest stays
    // inside the tuplet it lands on), so they go first; the range is
    // rewritten anyway (D9). One at a time, re-scanning after each removal.
    function removeTuplets(score, track, startTick, endTick) {
        var removed = 0;
        for (var guard = 0; guard < 1000; guard++) {
            var found = null;
            var ms = measureList(score);
            for (var i = 0; i < ms.length && !found; i++) {
                if (ms[i].tick + ms[i].len <= startTick || ms[i].tick >= endTick) {
                    continue;
                }
                for (var seg = ms[i].m.firstSegment; seg && !found; seg = seg.nextInMeasure) {
                    if (seg.segmentType !== root.Segment.ChordRest) {
                        continue;
                    }
                    var el = seg.elementAt(track);
                    if (el && el.tuplet) {
                        found = el.tuplet;
                        while (found.tuplet) {
                            found = found.tuplet;
                        }
                    }
                }
            }
            if (!found) {
                return removed;
            }
            root.removeElement(found);
            removed++;
        }
        fail("write_failed", "Could not remove the old tuplets in the range");
    }

    function fixSpellingAndTie(score, track, events) {
        var ties = 0;
        for (var i = 0; i < events.length; i++) {
            var ev = events[i];
            if (ev.notes.length === 0) {
                continue;
            }
            var chord = chordAt(score, track, ev.tick);
            if (!chord) {
                fail("write_failed", "No chord found after writing at tick " + ev.tick);
            }
            for (var k = 0; k < ev.notes.length; k++) {
                var want = ev.notes[k];
                var nt = noteWithPitch(chord, want.pitch);
                if (!nt) {
                    fail("write_failed", "Note " + want.pitch + " missing at tick " + ev.tick);
                }
                if (nt.tpc1 !== want.tpc1) {
                    nt.tpc1 = want.tpc1;
                }
                if (nt.tpc2 !== want.tpc2) {
                    nt.tpc2 = want.tpc2;
                }
            }
        }
        // Ties after all notes exist, so the next note of each tie is there.
        for (var j = 0; j < events.length; j++) {
            var e = events[j];
            for (var t = 0; t < e.notes.length; t++) {
                if (!e.notes[t].tie) {
                    continue;
                }
                var c = chordAt(score, track, e.tick);
                var n = c ? noteWithPitch(c, e.notes[t].pitch) : null;
                if (!n) {
                    fail("write_failed", "Cannot find note to tie at tick " + e.tick);
                }
                if (!n.tieForward) {
                    score.selection.clear();
                    score.selection.select(n, false);
                    root.cmd("tie");
                    if (!n.tieForward) {
                        fail("tie_failed", "The tie action did not tie the note at tick " + e.tick);
                    }
                }
                ties++;
            }
        }
        score.selection.clear();
        return ties;
    }

    // ── Articulations and fermatas (M7, DECISIONS.md D15) ────────────
    // Verified in the 4.6.5 source:
    //   - Cursor.add(ARTICULATION) sets the element's track, then
    //     Chord::addInternal -> undoAddElement (api cursor.cpp,
    //     elements.cpp), the same as Score::toggleArticulation for a single
    //     articulation (dom/cmd.cpp). The cursor must be on the chord.
    //   - Setting `symbol` before adding: Articulation::setSymId (categories
    //     follow the symbol); MuseScore flips Above/Below at layout
    //     (dom/articulation.cpp setUp).
    //   - Fermata: segment annotation; Cursor.add default branch. Setting the
    //     symbol once on a new fermata also sets its time stretch to the
    //     type's default (dom/fermata.cpp setSymIdAndTimeStretch).
    //   - Old chords and their articulations disappear when notes are
    //     rewritten; fermatas belong to the segment, so the rewritten range's
    //     fermatas in this track are removed first (D9: the range is
    //     entirely rewritten).

    function removeFermatas(score, track, startTick, endTick) {
        if (endTick === undefined) {
            return;
        }
        var old = annotationsIn(score, root.Element.FERMATA, [Math.floor(track / 4)], startTick, endTick);
        for (var i = 0; i < old.length; i++) {
            if (old[i].el.track === track) {
                root.removeElement(old[i].el);
            }
        }
    }

    function symbolValue(name) {
        var v = root.SymId[name];
        if (v === undefined) {
            fail("bad_symbol", "Unknown symbol " + name);
        }
        return v;
    }

    function addMarks(score, track, events) {
        for (var i = 0; i < events.length; i++) {
            var ev = events[i];
            var artics = ev.artics || [];
            var lines = ev.lines || [];
            if (artics.length === 0 && lines.length === 0 && !ev.fermata) {
                continue;
            }
            var cursor = score.newCursor();
            cursor.track = track;
            cursor.rewindToFraction(root.fractionFromTicks(ev.tick));
            if (cursor.tick !== ev.tick || !cursor.element) {
                fail("write_failed", "No note or rest at tick " + ev.tick + " for articulations");
            }
            for (var k = 0; k < artics.length; k++) {
                if (cursor.element.type !== root.Element.CHORD) {
                    fail("write_failed", "Articulation on a rest at tick " + ev.tick);
                }
                var a = root.newElement(root.Element.ARTICULATION);
                a.symbol = symbolValue(artics[k]);
                cursor.add(a);
            }
            // Chord lines (M8, D16): built like the palette's (type,
            // straight, wavy; palettecreator.cpp), added like articulations
            // (Cursor.add -> Chord::addInternal -> undoAddElement). With no
            // note set, layout puts the line on the chord's top note.
            // On 4.7 they are already there (addChordLines, D36).
            // Only where chordLinesWritable (D27): elsewhere MuseScore
            // segfaults. Python leaves them out; this is the last guard.
            if (lines.length > 0 && !chordLinesWritable(score)) {
                fail("chord_lines_unsafe", "Falls/doits/plops/scoops can't be written here (MuseScore "
                     + museScoreVersion() + ", " + score.excerpts.length + " part(s)): it would crash (D27)");
            }
            for (var l = 0; l < lines.length && !chordLinesByClone(); l++) {
                if (cursor.element.type !== root.Element.CHORD) {
                    fail("write_failed", "Fall/doit/plop/scoop on a rest at tick " + ev.tick);
                }
                var cl = root.newElement(root.Element.CHORDLINE);
                cl.chordLineType = lines[l].type;
                cl.chordLineStraight = lines[l].straight;
                cl.chordLineWavy = lines[l].wavy;
                cursor.add(cl);
            }
            if (ev.fermata) {
                var f = root.newElement(root.Element.FERMATA);
                f.symbol = symbolValue(ev.fermata);
                cursor.add(f);
            }
        }
    }

    // ── Falls, doits, plops, scoops on 4.7 (M32, DECISIONS.md D36) ───
    // Cursor.add crashes on a chord line without a note (D27) and the API
    // can't set that note, so MuseScore's re-pitch mode does it once per
    // part, on a temporary line that is then cloned. Verified in the 4.7.7
    // source and live:
    //   - Chord.add, unlike Cursor.add, sets no track: the new line has no
    //     staff and undoAddElement returns before the loop that crashes
    //     (editing/edit.cpp, `ostaff == 0`). Main score only: temporary.
    //   - In re-pitch mode Cursor.addNote (cursor synchronized with the
    //     score's input state) -> addPitch -> repitchReplaceNote, which puts
    //     a new note in the chord and calls setNote on the chord's line
    //     (dom/noteentry.cpp). It removes the chord's other notes and the tie
    //     from the previous note: run after writeEvents, before
    //     fixSpellingAndTie, and write the chord's other notes again.
    //   - clone() keeps the note (ChordLine copy constructor). Cursor.add
    //     then looks in the target chord, in the score and in each part, for
    //     a note of the same pitch: the source note takes the target's pitch
    //     for each add, the targets are never changed.
    //   - No cmd() while the temporary line is in the score.
    // Any problem throws chord_lines_failed: writeParts rolls everything
    // back and writes again without the lines.

    function topNote(chord) {
        var top = null;
        for (var i = 0; i < chord.notes.length; i++) {
            if (!top || chord.notes[i].pitch > top.pitch) {
                top = chord.notes[i];
            }
        }
        return top;
    }

    function chordLinesOf(chord) {
        var out = [];
        for (var i = 0; chord && chord.elements && i < chord.elements.length; i++) {
            if (chord.elements[i].type === root.Element.CHORDLINE) {
                out.push(chord.elements[i]);
            }
        }
        return out;
    }

    // Each note-input action starts its mode, switches to it, or, when it is
    // already on, ends note input (notationactioncontroller.cpp
    // toggleNoteInputMethod). After these three, note input is off and the
    // method is the usual one, whatever it was before.
    function leaveNoteInput() {
        root.cmd("note-input-repitch");
        root.cmd("note-input-by-note-name");
        root.cmd("note-input-by-note-name");
    }

    function addChordLines(score, track, events) {
        var targets = [];
        var source = null;
        for (var i = 0; i < events.length; i++) {
            if (events[i].lines && events[i].lines.length > 0) {
                targets.push(events[i]);
                // A single note if there is one: nothing to write again.
                if (!source || (source.notes.length > 1 && events[i].notes.length === 1)) {
                    source = events[i];
                }
            }
        }
        if (targets.length === 0 || !chordLinesByClone()) {
            return;
        }
        try {
            cloneChordLines(score, track, targets, source);
        } catch (e) {
            fail("chord_lines_failed", (e && e.message) || String(e));
        }
    }

    function cloneChordLines(score, track, targets, source) {
        var chord = chordAt(score, track, source.tick);
        var pitch = topNote(chord).pitch;
        score.selection.clear();
        score.selection.select(topNote(chord), false);
        root.cmd("note-input-repitch");

        var seed = root.newElement(root.Element.CHORDLINE);
        seed.chordLineType = source.lines[0].type;
        chord.add(seed);
        var cursor = score.newCursor();
        cursor.inputStateMode = 1;  // Cursor.INPUT_STATE_SYNC_WITH_SCORE (api cursor.h)
        cursor.track = track;
        cursor.rewindToFraction(root.fractionFromTicks(source.tick));
        cursor.addNote(pitch, false);

        // Out of re-pitch mode addNote replaces the whole chord, line included.
        chord = chordAt(score, track, source.tick);
        var made = chordLinesOf(chord);
        if (made.length !== 1 || chord.notes.length !== 1) {
            fail("chord_lines_failed", "MuseScore's re-pitch mode did not start");
        }
        var temporary = made[0];
        var note = chord.notes[0];
        for (var i = 0; i < targets.length; i++) {
            var ev = targets[i];
            var target = chordAt(score, track, ev.tick);
            var wanted = ev === source ? pitch : topNote(target).pitch;
            if (note.pitch !== wanted) {
                note.pitch = wanted;
            }
            for (var l = 0; l < ev.lines.length; l++) {
                var cl = temporary.clone();
                cl.chordLineType = ev.lines[l].type;
                cl.chordLineStraight = ev.lines[l].straight;
                cl.chordLineWavy = ev.lines[l].wavy;
                var at = score.newCursor();
                at.track = track;
                at.rewindToFraction(root.fractionFromTicks(ev.tick));
                if (at.tick !== ev.tick) {
                    fail("chord_lines_failed", "Could not place the cursor at tick " + ev.tick);
                }
                at.add(cl);
            }
        }
        if (note.pitch !== pitch) {
            note.pitch = pitch;
        }
        root.removeElement(temporary);
        for (var k = 0; k < source.notes.length; k++) {
            if (source.notes[k].pitch !== pitch) {
                var n = root.newElement(root.Element.NOTE);
                n.pitch = source.notes[k].pitch;
                chord.add(n);  // sets the tpcs from the pitch; spelled later
            }
        }
        for (var t = 0; t < targets.length; t++) {
            if (chordLinesOf(chordAt(score, track, targets[t].tick)).length !== targets[t].lines.length) {
                fail("chord_lines_failed", "Wrong number of lines at tick " + targets[t].tick);
            }
        }
        leaveNoteInput();
        score.selection.clear();
    }

    // ── Slurs (M14, DECISIONS.md D28) ────────────────────────────────
    // Verified in the 4.6.5 and 4.7.7 sources (same code):
    //   - Cursor.add(SLUR) -> default branch -> undoAddElement, whose spanner
    //     branch (shared with hairpins) also adds it to linked parts (dom/
    //     edit.cpp; editing/edit.cpp in 4.7.7). Score::addElement -> addSpanner
    //     then computes the start and end chords from tick, ticks and tracks
    //     (Anchor::CHORD, dom/spanner.cpp), so no start/end element has to be
    //     given, unlike a chord line's note (D27) or a tie.
    //   - Same property order as hairpins (M6): length, then start tick,
    //     then add. Segments are made at layout.
    //   - spannerTrack2 must NOT be set: the API passes an int, which 4.7.7
    //     reads as size_t without converting (Spanner::setProperty,
    //     v.value<track_idx_t>()) and gets 0, so the slur ends on the top
    //     staff (seen live; 4.6.5 uses v.toInt()). Left unset, undoAddElement
    //     sets it to the slur's own track (effectiveTrack2), in both.
    //     Hairpins set it harmlessly: effectiveTrack2 ignores it for them.
    //   - End tick = start of the last note, as Score::addSlur does.
    //   - removeElement(slur) -> deleteItem default -> undoRemoveElement:
    //     undoable, linked copies included.
    //   - Overwriting notes removes only some of the old slurs (makeGap ->
    //     deleteSlursFromRange skips the first note's), so every slur with an
    //     end in the rewritten range of this voice is removed first.

    // Old slurs of each part, found before the write command opens
    // (findSpanners needs its own). Returns { lists: per part, error }.
    function findOldSlurs(score, parts) {
        var out = { lists: [], error: null };
        var seen = [];  // a slur between two written voices is removed once
        for (var i = 0; i < parts.length; i++) {
            var p = parts[i];
            var list = [];
            if (p.end_tick !== undefined) {
                var track = p.staff * 4 + p.voice - 1;
                var found = findSpanners(score, [p.staff], p.start_tick, p.end_tick);
                out.error = out.error || found.error;
                for (var k = 0; k < found.slurs.length; k++) {
                    var sp = found.slurs[k];
                    var t = sp.spannerTick.ticks;
                    var end = t + sp.spannerTicks.ticks;
                    var touches = (sp.track === track && t >= p.start_tick)
                        || (slurEndTrack(sp) === track && end >= p.start_tick && end < p.end_tick);
                    if (touches && pushOnce(seen, sp)) {
                        list.push(sp);
                    }
                }
            }
            out.lists.push(list);
        }
        return out;
    }

    function addSlurs(score, track, slurs) {
        for (var i = 0; i < slurs.length; i++) {
            var sl = slurs[i];
            if (sl.end_tick <= sl.tick || !chordAt(score, track, sl.tick) || !chordAt(score, track, sl.end_tick)) {
                fail("write_failed", "A slur needs a note at both ends (ticks " + sl.tick + ", " + sl.end_tick + ")");
            }
            var cursor = score.newCursor();
            cursor.track = track;
            cursor.rewindToFraction(root.fractionFromTicks(sl.tick));
            if (cursor.tick !== sl.tick) {
                fail("write_failed", "Could not place the cursor at tick " + sl.tick + " for a slur");
            }
            var s = root.newElement(root.Element.SLUR);
            s.spannerTicks = root.fractionFromTicks(sl.end_tick - sl.tick);
            s.spannerTick = root.fractionFromTicks(sl.tick);
            cursor.add(s);
        }
    }

    function checkWrite(score, params) {
        checkStaff(score, params.staff);
        if (params.voice < 1 || params.voice > 4) {
            fail("bad_voice", "Voice must be 1-4, got " + params.voice);
        }
        if (!params.events || params.events.length === 0) {
            fail("bad_request", "No events to write");
        }
    }

    // One staff/voice; the caller owns startCmd/endCmd.
    function writeOne(score, params, oldSlurs) {
        var track = params.staff * 4 + params.voice - 1;
        for (var i = 0; i < oldSlurs.length; i++) {
            root.removeElement(oldSlurs[i]);
        }
        removeFermatas(score, track, params.start_tick, params.end_tick);
        if (params.end_tick !== undefined) {
            removeTuplets(score, track, params.start_tick, params.end_tick);
        }
        writeEvents(score, track, params.start_tick, params.events);
        addChordLines(score, track, params.events);
        var ties = fixSpellingAndTie(score, track, params.events);
        addMarks(score, track, params.events);
        addSlurs(score, track, params.slurs || []);
        return { written_events: params.events.length, ties: ties, slurs_removed: oldSlurs.length };
    }

    // Writes every part in ONE startCmd/endCmd: startCmd locks the undo
    // stack so every change, cmd("tie") included, becomes a single undo step
    // (api score.cpp, see M2 above). Any failure rolls back every part. When
    // only the falls etc. fail (D36), it starts again without them and says
    // so in lines_failed; Python then lists them to add by hand.
    function writeParts(score, label, parts) {
        var old = findOldSlurs(score, parts);
        var results = [];
        score.startCmd(label);
        try {
            for (var j = 0; j < parts.length; j++) {
                results.push(writeOne(score, parts[j], old.lists[j]));
            }
        } catch (e) {
            score.endCmd(true);
            if (e && e.code === "chord_lines_failed") {
                leaveNoteInput();
                score.selection.clear();
                addLog("falls etc. left out: " + e.message);
                for (var p = 0; p < parts.length; p++) {
                    for (var i = 0; i < parts[p].events.length; i++) {
                        parts[p].events[i].lines = [];
                    }
                }
                var again = writeParts(score, label, parts);
                again.lines_failed = e.message;
                return again;
            }
            if (parts.length > 1 && e && e.message !== undefined) {
                e.message = "part " + j + " (staff " + parts[j].staff + "): " + e.message;
            }
            throw e;
        }
        score.endCmd(false);
        return { parts: results, slurs_unread: old.error };
    }

    function cmdWritePassage(params) {
        var score = requireScore();
        checkWrite(score, params);
        var out = writeParts(score, "Claude: write passage", [params]);
        var result = out.parts[0];
        result.slurs_unread = out.slurs_unread;
        result.lines_failed = out.lines_failed;
        return result;
    }

    // ── Several staves at once (M11) ─────────────────────────────────
    function cmdWriteSection(params) {
        var score = requireScore();
        var parts = params.parts || [];
        if (parts.length === 0) {
            fail("bad_request", "No parts to write");
        }
        for (var i = 0; i < parts.length; i++) {
            checkWrite(score, parts[i]);
        }
        return writeParts(score, "Claude: write section", parts);
    }

    // ── Chord symbols and dynamics (M6, DECISIONS.md D14) ────────────
    //
    // Python sends ticks and ready-made values, already validated. Each
    // command is ONE undo step (startCmd/endCmd as in M2). Verified in the
    // 4.6.5 source:
    //   - newElement(type) + Cursor.add: Harmony and Dynamic go to the
    //     cursor's segment and track via undoAddElement, which also adds them
    //     to linked parts (api cursor.cpp, default branch; dom/edit.cpp).
    //   - Cursor filter ChordRest|TimeTick: rewindToFraction then finds the
    //     segment at that tick, or creates a TimeTick anchor where no note or
    //     rest starts, as MuseScore does for chord symbols between notes
    //     (api cursor.cpp, rewindToFraction).
    //   - Harmony: text is set AFTER cursor.add (the other order crashes,
    //     tskovlund/mcp-score editing.js). MuseScore parses it in the pitch
    //     the staff shows (dom/harmony.cpp setProperty TEXT -> setHarmony);
    //     Python sends written text when Concert Pitch is off.
    //   - Dynamic: the text alone leaves dynamicType OTHER, which plays at no
    //     velocity; set dynamicType (enum) and the symbol text, as the palette
    //     does (dom/dynamic.cpp DYN_LIST, setProperty DYNAMIC_TYPE).
    //   - Hairpin: built like Score::addHairpin (dom/edit.cpp): type, track2,
    //     length and start tick, then added. Properties are set before
    //     cursor.add on purpose: on an element with no tick yet,
    //     Spanner::triggerLayout returns early, and track2staff(nidx) is
    //     ignored by CmdState::setStaff (dom/spanner.cpp, dom/cmd.cpp).
    //   - removeElement(e) = score->deleteItem(e), undoable, linked copies
    //     included (api qmlpluginapi.cpp).

    function annotationsIn(score, type, staves, startTick, endTick) {
        var out = [];
        var measures = measureList(score);
        for (var i = 0; i < measures.length; i++) {
            if (measures[i].tick + measures[i].len <= startTick || measures[i].tick >= endTick) {
                continue;
            }
            var seg = measures[i].m.firstSegment;
            while (seg) {
                var t = seg.tick;
                if (t >= startTick && t < endTick
                        && (seg.segmentType === root.Segment.ChordRest || seg.segmentType === root.Segment.TimeTick)) {
                    var ann = seg.annotations;
                    for (var a = 0; a < ann.length; a++) {
                        if (ann[a].type === type && containsStaff(staves, ann[a].staffIdx) && !isOwnComment(ann[a])) {
                            out.push({ el: ann[a], tick: t, staff: ann[a].staffIdx });
                        }
                    }
                }
                seg = seg.nextInMeasure;
            }
        }
        return out;
    }

    function hasTick(list, tick) {
        for (var i = 0; i < list.length; i++) {
            if (list[i].tick === tick) {
                return true;
            }
        }
        return false;
    }

    // A hairpin's start (and end) must be an element of its own staff: a
    // note/rest at that tick, else a time-tick anchor of that staff
    // (dom/spanner.cpp, startSegment/doComputeStartElement). MuseScore only
    // creates the anchor when no TimeTick segment exists at that tick yet, so
    // the 2nd staff of "trumpets 2-4" got none: the hairpin had no start,
    // couldn't be selected nor read back (found in M6 testing). Add the
    // anchor ourselves when missing; undoAddElement -> Segment::add accepts
    // TIME_TICK_ANCHOR (dom/segment.cpp), Factory creates it safely without
    // a segment parent (dom/factory.cpp). Undone with the rest of the step.
    function ensureAnchor(score, staff, tick) {
        var crSeg = score.findSegmentAtTick(root.Segment.ChordRest, root.fractionFromTicks(tick));
        if (crSeg) {
            for (var v = 0; v < 4; v++) {
                if (crSeg.elementAt(staff * 4 + v)) {
                    return;  // a note or rest of this staff starts here
                }
            }
        }
        var measures = measureList(score);
        var last = measures[measures.length - 1];
        if (tick >= last.tick + last.len) {
            return;  // end of score
        }
        var cursor = score.newCursor();
        cursor.track = staff * 4;
        cursor.filter = root.Segment.TimeTick;
        cursor.rewindToFraction(root.fractionFromTicks(tick));  // creates segment + anchor if none
        if (!cursor.segment || cursor.tick !== tick) {
            fail("write_failed", "No time-tick segment at tick " + tick + " for staff " + staff);
        }
        if (!cursor.segment.elementAt(staff * 4)) {
            cursor.add(root.newElement(root.Element.TIME_TICK_ANCHOR));
        }
    }

    function annotationCursor(score, staff, tick) {
        var cursor = score.newCursor();
        cursor.track = staff * 4;
        cursor.filter = root.Segment.ChordRest | root.Segment.TimeTick;
        cursor.rewindToFraction(root.fractionFromTicks(tick));
        if (!cursor.segment || cursor.tick !== tick) {
            fail("write_failed", "Could not place the cursor at tick " + tick + " on staff " + staff);
        }
        return cursor;
    }

    function partsInfo(score) {
        var out = [];
        var ex = score.excerpts;
        for (var i = 0; i < ex.length; i++) {
            var ps = ex[i].partScore;
            out.push({ title: ex[i].title, concert_pitch: ps ? concertPitchShown(ps) : null });
        }
        return out;
    }

    // A text set on a chord symbol already in the score goes to the linked
    // parts as it is, so a transposing part shows the concert root. Added with
    // its text, a symbol is transposed for each part (undoAddElement,
    // "transpose harmony if necessary": dom/edit.cpp in 4.6.5, editing/edit.cpp
    // in 4.7.7). A new element can't take a text before it is added, a clone
    // can; it also keeps visibility, position and playback. Live on 4.7.7.
    // The new copies in the parts would all take the main score's visibility:
    // what each part shows is put back (D44).
    // A sus chord with alterations is not stacked: MuseScore stacks every
    // modifier, sus4 included, and its 4 would go small on top of the (b9)
    // (dom/chordlist.cpp ParsedChord::renderList, same in 4.6.5 and 4.7.7).
    // harmonyDoNotStackModifiers: api/v1/elements.h in both, a linked
    // property saved in the file (dom/property.cpp). Same rule as
    // notation.unstacked (D46); never turned off here. The copy constructor
    // forgets it (Harmony::Harmony(const Harmony&), 4.6.5 and 4.7.7), and so
    // would the parts' copies: set after the add, which reaches them.
    function replaceHarmony(score, el, tick, text) {
        var copy = el.clone();
        var track = el.track;
        var shown = partCopies(score, Math.floor(track / 4), tick).map(function (c) { return !!c.visible; });
        var flat = !!el.harmonyDoNotStackModifiers || (text.indexOf("sus") >= 0 && text.indexOf("(") >= 0);
        if (copy.text !== text) {
            copy.text = text;
        }
        root.removeElement(el);
        var cursor = annotationCursor(score, Math.floor(track / 4), tick);
        cursor.track = track;
        cursor.add(copy);
        if (flat) {
            copy.harmonyDoNotStackModifiers = true;
        }
        var now = partCopies(score, Math.floor(track / 4), tick);
        for (var i = 0; now.length === shown.length && i < now.length; i++) {
            if (!!now[i].visible !== shown[i]) {
                now[i].visible = shown[i];
            }
        }
    }

    // The chord symbols at this place in the parts of the staff's instrument.
    function partCopies(score, staff, tick) {
        var out = [];
        var ex = score.excerpts || [];
        var info = ex.length ? staffInfo(score, staff) : null;
        for (var x = 0; x < ex.length; x++) {
            var ps = ex[x].partScore;
            for (var s = 0; ps && s < ps.nstaves; s++) {
                if (ps.staves[s].part.partName === info.part_name && staffInfo(ps, s).staff_in_part === info.staff_in_part) {
                    annotationsIn(ps, root.Element.HARMONY, [s], tick, tick + 1).forEach(function (h) { out.push(h.el); });
                }
            }
        }
        return out;
    }

    function cmdWriteChordSymbols(params) {
        var score = requireScore();
        checkStaff(score, params.staff);
        var symbols = params.symbols || [];
        var staves = [params.staff];
        var removed = 0;

        score.startCmd("Claude: write chord symbols");
        try {
            var old = annotationsIn(score, root.Element.HARMONY, staves, params.start_tick, params.end_tick);
            for (var i = 0; i < old.length; i++) {
                if (params.mode === "replace" || hasTick(symbols, old[i].tick)) {
                    root.removeElement(old[i].el);
                    removed++;
                }
            }
            for (var k = 0; k < symbols.length; k++) {
                var cursor = annotationCursor(score, params.staff, symbols[k].tick);
                var h = root.newElement(root.Element.HARMONY);
                cursor.add(h);
                h.text = symbols[k].text;
                if (symbols[k].play !== undefined) {
                    h.play = symbols[k].play;
                }
                replaceHarmony(score, h, symbols[k].tick, symbols[k].text);
            }
        } catch (e) {
            score.endCmd(true);
            throw e;
        }
        score.endCmd(false);
        return { written: symbols.length, removed: removed, parts: partsInfo(score) };
    }

    function cmdWriteDynamics(params) {
        var score = requireScore();
        var staves = params.staves || [];
        for (var s = 0; s < staves.length; s++) {
            checkStaff(score, staves[s]);
        }
        var dyns = params.dynamics || [];
        var pins = params.hairpins || [];

        // Hairpins to remove are found before the write command opens
        // (findSpanners needs its own command).
        var oldPins = [];
        var unread = null;
        if (params.mode === "replace" || pins.length > 0) {
            var found = findSpanners(score, staves, params.start_tick, params.end_tick);
            unread = found.error;
            for (var f = 0; f < found.hairpins.length; f++) {
                var sp = found.hairpins[f];
                if (params.mode === "replace" || hasTick(pins, sp.spannerTick.ticks)) {
                    oldPins.push(sp);
                }
            }
        }
        if (unread && params.mode === "replace") {
            fail("hairpins_unreadable", "Could not list the hairpins to replace (" + unread + "); nothing written");
        }

        var removedDyn = 0;
        score.startCmd("Claude: write dynamics");
        try {
            var old = annotationsIn(score, root.Element.DYNAMIC, staves, params.start_tick, params.end_tick);
            for (var i = 0; i < old.length; i++) {
                if (params.mode === "replace" || hasTick(dyns, old[i].tick)) {
                    root.removeElement(old[i].el);
                    removedDyn++;
                }
            }
            for (var r = 0; r < oldPins.length; r++) {
                root.removeElement(oldPins[r]);
            }
            for (var st = 0; st < staves.length; st++) {
                var staff = staves[st];
                for (var k = 0; k < dyns.length; k++) {
                    var cursor = annotationCursor(score, staff, dyns[k].tick);
                    var d = root.newElement(root.Element.DYNAMIC);
                    d.dynamicType = root.DynamicType[dyns[k].type];
                    d.text = dyns[k].text;
                    cursor.add(d);
                }
                for (var p = 0; p < pins.length; p++) {
                    ensureAnchor(score, staff, pins[p].tick);
                    ensureAnchor(score, staff, pins[p].end_tick);
                    var hc = annotationCursor(score, staff, pins[p].tick);
                    var hp = root.newElement(root.Element.HAIRPIN);
                    hp.hairpinType = pins[p].type === "dim" ? root.HairpinType.DIM_HAIRPIN : root.HairpinType.CRESC_HAIRPIN;
                    hp.spannerTrack2 = staff * 4;
                    hp.spannerTicks = root.fractionFromTicks(pins[p].end_tick - pins[p].tick);
                    hp.spannerTick = root.fractionFromTicks(pins[p].tick);
                    hc.add(hp);
                }
            }
        } catch (e) {
            score.endCmd(true);
            throw e;
        }
        score.endCmd(false);
        return { dynamics_written: dyns.length * staves.length, hairpins_written: pins.length * staves.length,
                 dynamics_removed: removedDyn, hairpins_removed: oldPins.length, hairpins_unread: unread };
    }

    // ── Staff, technique and system text (M15, DECISIONS.md D29) ─────
    // Verified in the 4.6.5 and 4.7.7 sources (same code unless noted):
    //   - STAFF_TEXT and PLAYTECH_ANNOTATION: Cursor.add default branch ->
    //     undoAddElement, "elements with Segment as parent": linked parts
    //     included. SYSTEM_TEXT goes the way of rehearsal marks (M10): one
    //     call gives the copies on system-object staves and in every part.
    //   - Text and type are set before the add (plain setProperty), so those
    //     copies carry them (as ghchen99/mcp-musescore does for staff text).
    //   - Playback: only PlayTechAnnotation acts, by its playTechType, from
    //     its position to the next one in the part (playbackcontext.cpp
    //     updatePlayTechMap, playingTechnique); Mute and Open are the
    //     palette's "mute" and "open" (palettecreator.cpp).
    //   - Not reachable: swing (StaffTextBase::m_swing has no property id)
    //     and Muse Sounds presets (SoundFlag: no property for them either).

    function textKind(el) {
        if (isOwnComment(el)) {
            return null;
        }
        switch (el.type) {
        case root.Element.STAFF_TEXT: return "staff";
        case root.Element.PLAYTECH_ANNOTATION: return "technique";
        case root.Element.SYSTEM_TEXT: return "system";
        case root.Element.EXPRESSION: return "expression";  // read only
        default: return null;
        }
    }

    // Name of a PlayingTechniqueType value (names identical in both apitypes.h).
    function techniqueName(v) {
        var names = ["Natural", "Pizzicato", "Open", "Mute", "Tremolo", "Detache", "Martele", "ColLegno",
                     "SulPonticello", "SulTasto", "Vibrato", "Legato", "Distortion", "Overdrive", "Harmonics", "JazzTone"];
        for (var i = 0; i < names.length; i++) {
            if (root.PlayingTechniqueType[names[i]] === v) {
                return names[i];
            }
        }
        return "type " + v;
    }

    // Does the write replace this old text? "replace": always. "merge": only
    // the same text, or a technique by another, at the same place.
    function textReplaced(el, kind, tick, params) {
        if (params.mode === "replace") {
            return true;
        }
        var shown = el.text.replace(/<[^>]*>/g, "").trim();
        for (var i = 0; i < params.items.length; i++) {
            var it = params.items[i];
            if (it.tick === tick && (params.system || it.staff === el.staffIdx)
                    && (it.text === shown || (kind === "technique" && it.technique))) {
                return true;
            }
        }
        return false;
    }

    // params: system (bool), staves, items [{staff, tick, text (escaped),
    // technique: PlayingTechniqueType name or null}], mode, range ticks.
    function cmdWriteText(params) {
        var score = requireScore();
        var staves = [];
        if (params.system) {
            for (var n = 0; n < score.nstaves; n++) {
                staves.push(n);
            }
        } else {
            staves = params.staves;
            for (var s = 0; s < staves.length; s++) {
                checkStaff(score, staves[s]);
            }
        }
        var types = params.system ? [root.Element.SYSTEM_TEXT] : [root.Element.STAFF_TEXT, root.Element.PLAYTECH_ANNOTATION];
        var removed = 0;
        score.startCmd("Claude: write text");
        try {
            // One at a time, re-scanning: removing a text also removes its
            // linked copies in this score (D19).
            for (var t = 0; t < types.length; t++) {
                for (var found = true, guard = 0; found; guard++) {
                    if (guard > 5000) {
                        fail("write_failed", "Could not remove the old texts");
                    }
                    found = false;
                    var old = annotationsIn(score, types[t], staves, params.start_tick, params.end_tick);
                    for (var i = 0; i < old.length && !found; i++) {
                        if (textReplaced(old[i].el, textKind(old[i].el), old[i].tick, params)) {
                            root.removeElement(old[i].el);
                            removed++;
                            found = true;
                        }
                    }
                }
            }
            for (var k = 0; k < params.items.length; k++) {
                var it = params.items[k];
                var cursor = annotationCursor(score, params.system ? 0 : it.staff, it.tick);
                var el;
                if (params.system) {
                    el = root.newElement(root.Element.SYSTEM_TEXT);
                } else if (it.technique) {
                    el = root.newElement(root.Element.PLAYTECH_ANNOTATION);
                    el.playTechType = root.PlayingTechniqueType[it.technique];
                } else {
                    el = root.newElement(root.Element.STAFF_TEXT);
                }
                el.text = it.text;
                cursor.add(el);
            }
        } catch (e) {
            score.endCmd(true);
            throw e;
        }
        score.endCmd(false);
        return { written: params.items.length, removed: removed };
    }

    // ── Red comments (M30, DECISIONS.md D39) ─────────────────────────
    // Staff texts in the main score only, in a red of their own: that color
    // and excludeFromParts are how they are recognized. No other command sees
    // them (textKind, annotationsIn and scoreContent skip them).
    // Verified in the 4.7.7 source: color, fontSize, placement (api/v1/
    // elements.h) are undoable properties; excludeFromParts set on an element
    // in the score removes its copies in the parts (EngravingObject::
    // undoChangeProperty -> manageExclusionFromParts), as for M18's numbers.
    readonly property string commentColor: "#e1122d"

    function isOwnComment(el) {
        return el.type === root.Element.STAFF_TEXT && !!el.excludeFromParts
            && String(el.color).toLowerCase() === root.commentColor;
    }

    function ownComments(score, staves, startTick, endTick) {
        var out = [];
        var measures = measureList(score);
        for (var i = 0; i < measures.length; i++) {
            for (var seg = measures[i].m.firstSegment; seg; seg = seg.nextInMeasure) {
                if (seg.tick < startTick || seg.tick >= endTick) {
                    continue;
                }
                var ann = seg.annotations;
                for (var a = 0; a < ann.length; a++) {
                    if (isOwnComment(ann[a]) && containsStaff(staves, ann[a].staffIdx)) {
                        out.push({ el: ann[a], tick: seg.tick, staff: ann[a].staffIdx });
                    }
                }
            }
        }
        return out;
    }

    // params: remove (null or {staves, start_tick, end_tick}), items [{staff,
    // tick, text (escaped)}]. Returns every comment then in the score.
    function cmdWriteComments(params) {
        var score = requireMainScore();
        var all = [];
        for (var s = 0; s < score.nstaves; s++) {
            all.push(s);
        }
        var old = params.remove ? ownComments(score, params.remove.staves, params.remove.start_tick, params.remove.end_tick) : [];
        if (old.length > 0 || params.items.length > 0) {
            score.startCmd("Claude: comments");
            try {
                for (var i = 0; i < old.length; i++) {
                    root.removeElement(old[i].el);
                }
                for (var k = 0; k < params.items.length; k++) {
                    var it = params.items[k];
                    checkStaff(score, it.staff);
                    var el = root.newElement(root.Element.STAFF_TEXT);
                    el.text = it.text;
                    annotationCursor(score, it.staff, it.tick).add(el);
                    el.excludeFromParts = true;
                    el.color = root.commentColor;
                    el.fontSize = 8;
                    el.placement = root.Placement.BELOW;
                }
            } catch (e) {
                score.endCmd(true);
                throw e;
            }
            score.endCmd(false);
        }
        var now = ownComments(score, all, 0, Infinity);
        return { removed: old.length, written: params.items.length, comments: now.map(function (c) {
            return { staff: c.staff, tick: c.tick, text: c.el.text };
        }) };
    }

    // ── Adding measures (M9, DECISIONS.md D17) ───────────────────────
    //
    // Score.appendMeasures(n) is the only measure-adding call of the 4.6
    // Plugin API (api/v1/score.h). Verified in the 4.6.5 source: it runs
    // insertMeasure(MEASURE, nullptr) n times (dom/score.cpp), and
    // MasterScore::insertMeasure records undo(new InsertMeasures), adds the
    // measure to linked parts, uses the nominal time signature at the end
    // of the score and fills it with rests (dom/masterscore.cpp). Wrapped
    // in startCmd/endCmd: all n measures are one undo step.
    function cmdAddMeasures(params) {
        var score = requireScore();
        var n = params.count;
        if (typeof n !== "number" || n !== Math.floor(n) || n < 1 || n > 200) {
            fail("bad_request", "count must be an integer 1-200, got " + n);
        }
        var before = score.nmeasures;
        score.startCmd("Claude: add measures");
        try {
            score.appendMeasures(n);
        } catch (e) {
            score.endCmd(true);
            throw e;
        }
        score.endCmd(false);
        return { added: score.nmeasures - before, measures_before: before, measures_after: score.nmeasures };
    }

    // A note or rest of a measure, to select it by: Selection.select takes
    // notes and rests, not chords (UndoMacro::canRecordSelectedElement).
    function anyNoteOrRest(score, m) {
        var seg = m.firstSegment;
        while (seg) {
            if (seg.segmentType === root.Segment.ChordRest) {
                for (var t = 0; t < score.ntracks; t++) {
                    var e = seg.elementAt(t);
                    if (e && e.type === root.Element.CHORD) {
                        return e.notes[0];
                    }
                    if (e && e.type === root.Element.REST) {
                        return e;
                    }
                }
            }
            seg = seg.nextInMeasure;
        }
        return null;
    }

    // Notes starting at `tick` that are tied from before it.
    function tiedInto(score, tick) {
        var out = [];
        for (var t = 0; t < score.ntracks; t++) {
            var c = chordAt(score, t, tick);
            for (var n = 0; c && n < c.notes.length; n++) {
                if (c.notes[n].tieBack) {
                    out.push(c.notes[n]);
                }
            }
        }
        return out;
    }

    // params: index (of the measure to insert before), count.
    // M17, DECISIONS.md D32. The Plugin API has no insert call; MuseScore's
    // "insert-measure" action (same code in 4.6.5 and 4.7.7,
    // notationactioncontroller.cpp -> NotationInteraction::addBoxes) inserts
    // one bar before the selection, in the score and the parts
    // (MasterScore::insertMeasure). "insert-measures" asks for the count in a
    // dialog, hence one action per bar. Like "tie", the actions join the
    // open command, so they make one undo step.
    function cmdInsertMeasures(params) {
        var score = requireScore();
        var n = params.count;
        var index = params.index;
        if (typeof n !== "number" || n !== Math.floor(n) || n < 1 || n > 200) {
            fail("bad_request", "count must be an integer 1-200, got " + n);
        }
        var measures = measureList(score);
        if (typeof index !== "number" || !measures[index]) {
            fail("bad_request", "No measure at index " + index);
        }
        var before = measures.length;
        var tick = measures[index].tick;
        var oldBar = measures[index].m;
        var item = anyNoteOrRest(score, oldBar);
        if (!item) {
            fail("write_failed", "No note or rest to select in measure " + measures[index].number + ". Nothing changed.");
        }
        // Slurs and hairpins over the insertion point: MuseScore stretches
        // them (Score::undoInsertTime). Only reported.
        var staves = [];
        for (var st = 0; st < score.nstaves; st++) {
            staves.push(st);
        }
        var stretched = [];
        if (tick > 0) {
            var found = findSpanners(score, staves, 0, tick + measures[index].len);
            for (var f = 0; f < found.slurs.length + found.hairpins.length; f++) {
                var isSlur = f < found.slurs.length;
                var sp = isSlur ? found.slurs[f] : found.hairpins[f - found.slurs.length];
                var end = sp.spannerTick.ticks + sp.spannerTicks.ticks;
                // A slur's end is the start of its last note (D28).
                if (sp.spannerTick.ticks < tick && (isSlur ? end >= tick : end > tick)) {
                    stretched.push({ kind: isSlur ? "slur" : "hairpin", staff: sp.staffIdx });
                }
            }
        }
        var len = 0;
        var tiesRemoved = [];
        score.startCmd("Claude: insert measures");
        try {
            // A tie into the old bar would hang over the new, empty ones.
            // Removed by its segment, as when deleting a tie by hand: that
            // branch of Score::deleteItem also updates ties into repeat
            // endings. Undoable, linked parts included.
            var tied = tiedInto(score, tick);
            for (var d = 0; d < tied.length; d++) {
                tiesRemoved.push(tied[d].staffIdx);
                var tie = tied[d].tieBack;
                root.removeElement(tie.spannerSegments.length > 0 ? tie.spannerSegments[0] : tie);
            }
            if (tiedInto(score, tick).length > 0) {
                fail("write_failed", "Could not remove the ties into measure " + measures[index].number + ". Nothing changed.");
            }
            for (var i = 0; i < n; i++) {
                score.selection.clear();
                score.selection.select(item, false);
                root.cmd("insert-measure");
                if (score.nmeasures !== before + i + 1) {
                    fail("insert_failed", "MuseScore did not insert the measure. Nothing changed. Either its window needs "
                         + "a click on the score first, or the place is inside a measure-repeat sign.");
                }
            }
            measures = measureList(score);
            for (var k = index; k < index + n; k++) {
                len += measures[k].len;
                if (measureContent(score, measures[k].m, true, true).length > 0) {
                    fail("write_failed", "The inserted measures are not where expected. Nothing changed.");
                }
            }
            if (oldBar.tick.ticks !== tick + len) {
                fail("write_failed", "The inserted measures are not where expected. Nothing changed.");
            }
            // A start repeat moves to the first new bar, but in the parts
            // MasterScore::insertMeasure only removes it (it sets the flag
            // on the main score's bar each time, dom/masterscore.cpp).
            var lists = measuresOfAllScores(score);
            for (var r = index; r <= index + n; r++) {
                setInAllScores(lists, r, "repeatStart", lists[0][r].repeatStart);
            }
        } catch (e) {
            score.endCmd(true);
            throw e;
        }
        score.endCmd(false);
        score.selection.selectRange(tick, tick + len, 0, score.nstaves);
        return { measures_before: before, measures_after: score.nmeasures, ties_removed: tiesRemoved, stretched: stretched };
    }

    // ── Tune structure (M10, DECISIONS.md D19) ──────────────────────

    // Name of a BarLineType value, looked up in the API enum so that no
    // number is hard-coded (names identical in 4.6.5 and 4.7.7 apitypes.h).
    function barlineName(v) {
        var names = ["NORMAL", "SINGLE", "DOUBLE", "START_REPEAT", "LEFT_REPEAT", "END_REPEAT",
                     "RIGHT_REPEAT", "BROKEN", "DASHED", "END", "FINAL", "END_START_REPEAT",
                     "LEFT_RIGHT_REPEAT", "DOTTED", "REVERSE_END", "HEAVY", "DOUBLE_HEAVY"];
        for (var i = 0; i < names.length; i++) {
            if (root.BarLineType[names[i]] !== undefined && root.BarLineType[names[i]] === v) {
                return names[i];
            }
        }
        return "UNKNOWN_" + v;
    }

    // The end barline of a measure: the first BarLine of its EndBarLine
    // segment (one per staff; changing one changes all, see below).
    function endBarLine(score, m) {
        var seg = m.firstSegment;
        while (seg) {
            if (seg.segmentType === root.Segment.EndBarLine) {
                for (var st = 0; st < score.nstaves; st++) {
                    var e = seg.elementAt(st * 4);
                    if (e && e.type === root.Element.BAR_LINE) {
                        return e;
                    }
                }
                return null;
            }
            seg = seg.nextInMeasure;
        }
        return null;
    }

    function rehearsalMarks(score) {
        var out = [];
        var seg = score.firstSegment(root.Segment.ChordRest | root.Segment.TimeTick);
        while (seg) {
            var ann = seg.annotations;
            for (var a = 0; a < ann.length; a++) {
                if (ann[a].type === root.Element.REHEARSAL_MARK) {
                    out.push({ el: ann[a], tick: seg.tick });
                }
            }
            seg = seg.next;
        }
        return out;
    }

    // A section has a boxed letter and, beside it, its title: a second
    // rehearsal mark without a frame, left-aligned. MuseScore gives all the
    // rehearsal marks of a bar the same x, the barline or the end of the
    // header (TLayout::layoutRehearsalMark), so the title follows the letter
    // in every part and layout.
    function isSectionTitle(el) {
        return el.frameType === 0 && el.position === 0;
    }

    // From the barline to the title, in spatiums: past the letter's box.
    function titleOffset(letter, text) {
        var width = 3.5 + 1.4 * (text.length - 1);
        return 1.1 + (letter.position === 0 ? width : letter.position === 1 ? 0 : width / 2);
    }

    // Letter and title on one baseline, in one score. Autoplace lifts each
    // over what lies under it alone (a tempo mark, a measure number), so the
    // lower one is raised to the other. Through minDistance, not the offset:
    // a new offset counts as a drag, and autoplace then rewrites minDistance
    // itself (Autoplace::rebaseMinDistance). Both stay autoplaced, so nothing
    // collides if the layout changes later.
    function alignTitles(score) {
        // By the lines of the pages, also when the score is in continuous view
        inPageView(score, alignTitlesOnLines);
    }

    function alignTitlesOnLines(score) {
        function collect() {
            var at = {};
            function scan(m) {
                for (var seg = m.firstSegment; seg; seg = seg.nextInMeasure) {
                    for (var a = 0; a < seg.annotations.length; a++) {
                        var el = seg.annotations[a];
                        // A bar inside a multi-measure rest has no box: its copy on the rest is drawn.
                        if (el.type === root.Element.REHEARSAL_MARK && el.bbox.width > 0) {
                            var key = seg.tick + ":" + el.staffIdx;
                            at[key] = at[key] || {};
                            at[key][isSectionTitle(el) ? "title" : "letter"] = el;
                        }
                    }
                }
            }
            for (var m = score.firstMeasureMM; m; m = m.nextMeasureMM) {
                scan(m);
            }
            var out = [];
            for (var k in at) {
                if (at[k].title && at[k].letter) {
                    out.push(at[k]);
                }
            }
            return out;
        }
        layOut(score);
        var pairs = collect();
        if (drawnMarks(score).length === 0) {
            return;
        }
        var home = score.style.value("rehearsalMarkPosAbove");
        for (var i = 0; i < pairs.length; i++) {
            // A letter dragged by hand would land on its title, and each would
            // push the other up below. Its place is on the barline.
            if (Math.abs(pairs[i].letter.offsetX - home.x) > 0.02 || Math.abs(pairs[i].letter.offsetY - home.y) > 0.02) {
                pairs[i].letter.offsetX = home.x;
                pairs[i].letter.offsetY = home.y;
            }
            var want = titleOffset(pairs[i].letter, pairs[i].letter.text.replace(/<[^>]*>/g, "").trim());
            if (Math.abs(pairs[i].title.offsetX - want) > 0.02) {
                pairs[i].title.offsetX = want;
            }
        }
        layOut(score);
        var base = Number(score.style.value("rehearsalMarkMinDistance"));
        drawnMarks(score).forEach(function (d) {
            if (Math.abs(Number(d.el.minDistance) - base) > 0.001) {
                d.el.minDistance = base;
            }
        });
        // Then every letter of a line at the height of the highest. A line
        // where a title runs into the next letter is left out: each would
        // push the other up without end (widenForTitles, or a shorter title).
        for (var round = 0; round < 8; round++) {
            layOut(score);
            var lines = {};
            drawnMarks(score).forEach(function (d) { (lines[d.line] = lines[d.line] || []).push(d); });
            var moved = false;
            for (var l in lines) {
                var groups = crowded(lines[l]).length ? byBar(lines[l]) : [lines[l]];
                for (var g = 0; g < groups.length; g++) {
                    var top = Math.min.apply(null, groups[g].map(function (d) { return d.y; }));
                    for (var p = 0; p < groups[g].length; p++) {
                        var gap = groups[g][p].y - top;
                        if (gap > 0.05) {
                            groups[g][p].el.minDistance = Number(groups[g][p].el.minDistance) + gap;
                            moved = true;
                        }
                    }
                }
            }
            if (!moved) {
                break;
            }
        }
    }

    function lineStarts(score) {
        var out = [];
        for (var p = 0; p < score.pages.length; p++) {
            var ys = score.pages[p].systems;
            for (var y = 0; y < ys.length; y++) {
                if (ys[y].firstMeasure) {
                    out.push(ys[y].firstMeasure.tick.ticks);
                }
            }
        }
        return out;
    }

    // The letters and titles as drawn, in order: those of a bar inside a
    // multi-measure rest are copies on the rest. x0, x1, y in spatiums.
    function drawnMarks(score) {
        var starts = lineStarts(score);
        var out = [];
        for (var m = score.firstMeasureMM; m; m = m.nextMeasureMM) {
            for (var seg = m.firstSegment; seg; seg = seg.nextInMeasure) {
                for (var a = 0; a < seg.annotations.length; a++) {
                    var el = seg.annotations[a];
                    if (el.type === root.Element.REHEARSAL_MARK && el.visible && el.bbox.width > 0) {
                        var line = starts.length - 1;
                        while (line > 0 && starts[line] > seg.tick) {
                            line--;
                        }
                        var x = el.pagePos.x + el.bbox.x;
                        out.push({ el: el, tick: seg.tick, line: line, title: isSectionTitle(el), rest: !!m.isMMRestStart,
                                   x0: x, x1: x + el.bbox.width, y: el.pagePos.y });
                    }
                }
            }
        }
        out.sort(function (p, q) { return p.tick - q.tick || (p.title ? 1 : 0) - (q.title ? 1 : 0); });
        return out;
    }

    // Titles of one line that reach the next letter (margin in spatiums).
    function crowded(line, margin) {
        return line.filter(function (d, i) {
            return d.title && line.some(function (n) { return n.tick > d.tick && n.x0 < d.x1 + (margin || 0.4); });
        });
    }

    function byBar(line) {
        var at = {};
        line.forEach(function (d) { (at[d.tick] = at[d.tick] || []).push(d); });
        return Object.keys(at).map(function (k) { return at[k]; });
    }

    // Widen the multi-measure rests under titles that reach the next letter,
    // as long as no line changes; a line that can't be solved keeps its
    // widths. First so that they don't touch, then with a better margin. userStretch: Layout > Increase stretch, used by
    // HorizontalSpacing::chordRestSegmentNaturalWidth for multi-measure rests
    // too (same in 4.6.5 and 4.7.7).
    function widenForTitles(score) {
        inPageView(score, function () {
            widenWithMargin(score, 0.4);
            widenWithMargin(score, 1.3);
        });
    }

    function widenWithMargin(score, margin) {
        function bar(tick) {
            var m = score.firstMeasureMM;
            while (m && m.tick.ticks !== tick) {
                m = m.nextMeasureMM;
            }
            return m;
        }
        function groups() {
            layOut(score);
            var lines = {};
            drawnMarks(score).forEach(function (d) { (lines[d.line] = lines[d.line] || []).push(d); });
            return lines;
        }
        var starts = lineStarts(score).join();
        var lines = groups();
        for (var l in lines) {
            if (!crowded(lines[l], margin).length) {
                continue;
            }
            var saved = {};
            var solved = false;
            for (var round = 0; round < 25 && !solved; round++) {
                var tight = crowded(lines[l], margin);
                if (!tight.length || !tight.every(function (d) { return d.rest; }) || lineStarts(score).join() !== starts) {
                    solved = !tight.length && lineStarts(score).join() === starts;
                    break;
                }
                for (var t = 0; t < tight.length; t++) {
                    var m = bar(tight[t].tick);
                    if (saved[tight[t].tick] === undefined) {
                        saved[tight[t].tick] = m.userStretch;
                    }
                    m.userStretch = Math.min(10, m.userStretch * 1.15);
                }
                lines = groups();
            }
            if (!solved) {
                for (var k in saved) {
                    bar(Number(k)).userStretch = saved[k];
                }
                lines = groups();
            }
        }
    }

    // Letters of a line at the same height, in the score and all the parts.
    function cmdAlignSections(params) {
        var score = requireMainScore();
        score.startCmd("Claude: section letters at the same height");
        try {
            var scores = [score];
            for (var x = 0; x < score.excerpts.length; x++) {
                if (score.excerpts[x].partScore) {
                    scores.push(score.excerpts[x].partScore);
                }
            }
            for (var i = 0; i < scores.length; i++) {
                layOut(scores[i]);
                widenForTitles(scores[i]);
                if (i > 0) {
                    centerNumbers(scores[i]);  // aligns the titles first
                } else {
                    alignTitles(scores[i]);
                }
            }
        } catch (e) {
            score.endCmd(true);
            throw e;
        }
        score.endCmd(false);
        return { scores: scores.length };
    }

    // items: [{tick, letter, title}], title "" for none; ticks that have a
    // rehearsal mark. The letter reuses the old mark, so what was adjusted on
    // it stays. AlignH: LEFT 0, RIGHT 1, HCENTER 2 (types.h).
    function cmdSetSectionTitles(params) {
        var score = requireMainScore();
        score.startCmd("Claude: section letters and titles");
        try {
            for (var i = 0; i < params.items.length; i++) {
                var it = params.items[i];
                var letter = null;
                // Removing a mark removes its copies on other staves: re-scan (D19).
                for (var again = true, guard = 0; again && guard < 100; guard++) {
                    again = false;
                    var rms = rehearsalMarks(score);
                    for (var r = 0; r < rms.length && !again; r++) {
                        if (rms[r].tick === it.tick && isSectionTitle(rms[r].el)) {
                            root.removeElement(rms[r].el);
                            again = true;
                        }
                    }
                }
                rms = rehearsalMarks(score);
                for (var k = 0; k < rms.length; k++) {
                    if (rms[k].tick === it.tick) {
                        letter = rms[k].el;
                        if (letter.text.replace(/<[^>]*>/g, "").trim() !== it.letter) {
                            letter.text = it.letter;
                        }
                    }
                }
                if (!letter) {
                    fail("write_failed", "No rehearsal mark at tick " + it.tick);
                }
                if (it.title) {
                    var title = root.newElement(root.Element.REHEARSAL_MARK);
                    title.text = it.title;
                    title.frameType = 0;
                    title.position = 0;
                    title.offsetX = titleOffset(letter, it.letter);
                    annotationCursor(score, 0, it.tick).add(title);
                }
            }
            alignTitles(score);
            var ex = score.excerpts;
            for (var p = 0; p < ex.length; p++) {
                if (ex[p].partScore) {
                    centerNumbers(ex[p].partScore);
                }
            }
        } catch (e) {
            score.endCmd(true);
            throw e;
        }
        score.endCmd(false);
        return { changed: params.items.length };
    }

    // items: [{staff, tick, text, new_text}]: staff texts of the main score to
    // rewrite, or to hide when new_text is null. Both follow in the parts
    // (EngravingItem::propertyPropagation, from the master score).
    // 4/4 drawn as C, 2/2 as a barred C. timesigType (TIMESIG_TYPE) only
    // changes the drawing, and is always linked between staves and parts
    // (dom/property.cpp; timesig.cpp setProperty; same in 4.6.5 and 4.7.7).
    // Custom numbers are left alone.
    function cmdCommonTime(params) {
        var score = requireMainScore();
        var changed = 0;
        score.startCmd("Claude: C for 4/4, barred C for 2/2");
        try {
            for (var m = score.firstMeasure; m; m = m.nextMeasure) {
                for (var seg = m.firstSegment; seg; seg = seg.nextInMeasure) {
                    for (var s = 0; seg.segmentType === root.Segment.TimeSig && s < score.nstaves; s++) {
                        var sig = seg.elementAt(s * 4);
                        if (!sig || sig.type !== root.Element.TIMESIG || sig.timesigType !== root.TimeSigType.NORMAL
                                || !sig.visible || sig.numeratorString || sig.denominatorString) {
                            continue;
                        }
                        var f = frac(sig.timesig);
                        var to = f.n === 4 && f.d === 4 ? root.TimeSigType.FOUR_FOUR
                               : f.n === 2 && f.d === 2 ? root.TimeSigType.ALLA_BREVE : null;
                        if (to !== null) {
                            sig.timesigType = to;
                            changed++;
                        }
                    }
                }
            }
        } catch (e) {
            score.endCmd(true);
            throw e;
        }
        score.endCmd(changed === 0);
        return { changed: changed };
    }

    readonly property var wordingTypes: ({ staff: root.Element.STAFF_TEXT, system: root.Element.SYSTEM_TEXT,
                                           technique: root.Element.PLAYTECH_ANNOTATION,
                                           expression: root.Element.EXPRESSION })

    // Visible "+" and "o" articulations of a chord when it has both, from the
    // bottom up: [{sign, el}], or null. The "o" may be the string harmonic
    // (SymId stringsHarmonic, symnames.cpp "Harmonic"): another symbol that
    // looks the same, seen in a real chart.
    function muteStack(chord) {
        var out = [];
        for (var i = 0; i < chord.articulations.length; i++) {
            var a = chord.articulations[i];
            var open = a.symbol === root.SymId.brassMuteOpen || a.symbol === root.SymId.stringsHarmonic;
            if (a.visible && (open || a.symbol === root.SymId.brassMuteClosed)) {
                out.push({ sign: open ? "o" : "+", el: a, y: a.pagePos.y, at: i });
            }
        }
        if (out.length < 2) {
            return null;
        }
        out.sort(function (a, b) { return b.y - a.y || a.at - b.at; });
        return out;
    }

    // The joined signs ("+/o") on a chord's top note: [{el, text}]. A text
    // may hold font tags, which are not part of the sign.
    function mutePairs(chord) {
        var out = [];
        var onNote = chord.notes[chord.notes.length - 1].elements;
        for (var i = 0; i < onNote.length; i++) {
            if (onNote[i].type === root.Element.FINGERING) {
                var plain = onNote[i].text.replace(/<[^>]*>/g, "").trim();
                if (/^[+o](\/[+o])+$/.test(plain)) {
                    out.push({ el: onNote[i], text: plain });
                }
            }
        }
        return out;
    }

    // texts, chords: [{staff, tick, (kind), text, new_text}]; signs: [{staff,
    // track, tick, new_text}], with `text` for a sign already joined. The joined sign is a fingering: attached to the
    // note and centered on it (Note.add -> undoAddElement, linked parts
    // included; TLayout::layoutFingering).
    function cmdUnifyNotation(params) {
        var score = requireMainScore();
        var changed = 0;
        score.startCmd("Claude: same notation everywhere");
        try {
            for (var i = 0; i < params.texts.length; i++) {
                var it = params.texts[i];
                var found = annotationsIn(score, root.wordingTypes[it.kind], [it.staff], it.tick, it.tick + 1);
                for (var k = 0; k < found.length; k++) {
                    if (found[k].el.text === it.text && found[k].el.visible) {
                        found[k].el.text = it.new_text;
                        changed++;
                    }
                }
            }
            // Last first, here and for the signs: undo appends what it restores,
            // so this gives back the original order (the stacking, for signs).
            for (var c = params.chords.length - 1; c >= 0; c--) {
                var ch = params.chords[c];
                var hs = annotationsIn(score, root.Element.HARMONY, [ch.staff], ch.tick, ch.tick + 1);
                for (var h = 0; h < hs.length; h++) {
                    if (hs[h].el.text === ch.text) {
                        replaceHarmony(score, hs[h].el, ch.tick, ch.new_text);
                        changed++;
                    }
                }
            }
            for (var n = 0; n < params.names.length; n++) {
                var part = partByTitle(score, params.names[n].part);
                var name = part ? partNameText(part) : null;
                if (!name || name.text !== params.names[n].text) {
                    fail("score_changed", "No instrument name " + params.names[n].text + " in its part");
                }
                name.text = params.names[n].new_text;
                changed++;
            }
            for (var s = 0; s < params.signs.length; s++) {
                var sg = params.signs[s];
                var cursor = score.newCursor();
                cursor.track = sg.track;
                cursor.rewindToFraction(root.fractionFromTicks(sg.tick));
                var chord = cursor.element;
                var isChord = chord && chord.type === root.Element.CHORD && cursor.tick === sg.tick;
                if (sg.text !== undefined) {
                    var joined = (isChord ? mutePairs(chord) : []).filter(function (p) { return p.text === sg.text; });
                    if (!joined.length) {
                        fail("write_failed", "No sign " + sg.text + " at tick " + sg.tick);
                    }
                    joined[0].el.text = joined[0].el.text.replace(sg.text, sg.new_text);
                    changed++;
                    continue;
                }
                var stack = isChord ? muteStack(chord) : null;
                if (!stack) {
                    fail("write_failed", "No stacked mute signs at tick " + sg.tick);
                }
                var f = root.newElement(root.Element.FINGERING);
                f.text = sg.new_text;
                f.fontSize = 12;
                chord.notes[chord.notes.length - 1].add(f);
                stack.sort(function (a, b) { return b.at - a.at; });
                for (var e = 0; e < stack.length; e++) {
                    root.removeElement(stack[e].el);
                }
                changed++;
            }
        } catch (err) {
            score.endCmd(true);
            throw err;
        }
        score.endCmd(changed === 0);
        return { changed: changed };
    }

    function cmdEditStaffTexts(params) {
        var score = requireMainScore();
        var changed = 0;
        score.startCmd("Claude: repeated texts");
        try {
            for (var i = 0; i < params.items.length; i++) {
                var it = params.items[i];
                checkStaff(score, it.staff);
                var found = annotationsIn(score, root.Element.STAFF_TEXT, [it.staff], it.tick, it.tick + 1);
                for (var k = 0; k < found.length; k++) {
                    if (found[k].el.text === it.text && found[k].el.visible) {
                        if (it.new_text === null) {
                            found[k].el.visible = false;
                        } else {
                            found[k].el.text = it.new_text;
                        }
                        changed++;
                    }
                }
            }
        } catch (e) {
            score.endCmd(true);
            throw e;
        }
        score.endCmd(changed === 0);
        return { changed: changed };
    }

    // ── Fonts (M19) ──────────────────────────────────────────────────
    //
    // Style.setValue is undoable (api/v1/style.cpp: undoChangeStyleVal) and
    // changes one score: the main score and each part are set. A text can
    // also have its own font, as a property (fontFace) or inside the text
    // (<font face="..."/>, as in tempo marks).

    function scoresWithParts(score) {
        var out = [{ title: null, score: score }];
        for (var i = 0; i < score.excerpts.length; i++) {
            if (score.excerpts[i].partScore) {
                out.push({ title: score.excerpts[i].title, score: score.excerpts[i].partScore });
            }
        }
        return out;
    }

    // Texts whose own font is not `font`.
    function textsInOtherFonts(score, font) {
        var types = [root.Element.STAFF_TEXT, root.Element.SYSTEM_TEXT, root.Element.PLAYTECH_ANNOTATION,
                     root.Element.REHEARSAL_MARK, root.Element.TEMPO_TEXT, root.Element.EXPRESSION,
                     root.Element.INSTRUMENT_CHANGE];
        var out = [];
        function scan(m) {
            for (var seg = m.firstSegment; seg; seg = seg.nextInMeasure) {
                for (var a = 0; a < seg.annotations.length; a++) {
                    var el = seg.annotations[a];
                    if (types.indexOf(el.type) < 0) {
                        continue;
                    }
                    var inside = (el.text.match(/<font face="[^"]*"\/?>/g) || []).some(function (f) {
                        return f.indexOf("\"" + font + "\"") < 0 && f.indexOf("\"ScoreText\"") < 0;
                    });
                    if (inside || el.fontFace !== font) {
                        out.push({ el: el, tick: seg.tick, inside: inside });
                    }
                }
            }
        }
        for (var m = score.firstMeasure; m; m = m.nextMeasure) {
            scan(m);
        }
        for (var mm = score.firstMeasureMM; mm; mm = mm.nextMeasureMM) {
            if (mm.isMMRestStart) {
                scan(mm);
            }
        }
        return out;
    }

    function cmdGetFonts(params) {
        var list = scoresWithParts(requireMainScore());
        var out = [];
        for (var i = 0; i < list.length; i++) {
            var values = {};
            for (var k = 0; k < params.keys.length; k++) {
                var v = list[i].score.style.value(params.keys[k]);
                values[params.keys[k]] = v === undefined ? null : v;
            }
            out.push({ title: list[i].title, values: values, own_fonts: textsInOtherFonts(list[i].score, params.text).length });
        }
        return { scores: out, installed: Qt.fontFamilies() };
    }

    // values: [[key, value]], written in that order; text: the texts' font.
    function cmdSetFonts(params) {
        var score = requireMainScore();
        var list = scoresWithParts(score);
        var changed = 0;
        score.startCmd("Claude: fonts");
        try {
            for (var i = 0; i < list.length; i++) {
                var style = list[i].score.style;
                for (var k = 0; k < params.values.length; k++) {
                    var old = style.value(params.values[k][0]);
                    if (old !== undefined && old !== params.values[k][1]) {
                        style.setValue(params.values[k][0], params.values[k][1]);
                        changed++;
                    }
                }
            }
            for (var s = 0; s < list.length; s++) {
                var own = textsInOtherFonts(list[s].score, params.text);
                for (var t = 0; t < own.length; t++) {
                    if (own[t].inside) {
                        own[t].el.text = own[t].el.text.replace(/<font face="(?!ScoreText")[^"]*"(\/?)>/g,
                                                                "<font face=\"" + params.text + "\"$1>");
                    }
                    if (own[t].el.fontFace !== params.text) {
                        own[t].el.fontFace = params.text;
                    }
                    changed++;
                }
            }
            if (changed) {
                alignTitles(score);
                layOut(score);
                for (var p = 1; p < list.length; p++) {
                    centerNumbers(list[p].score);
                }
            }
        } catch (e) {
            score.endCmd(true);
            throw e;
        }
        score.endCmd(changed === 0);
        return { changed: changed };
    }

    // What makes a bar not empty: a chord in any track, or any annotation
    // (chord symbol, dynamic, text...). Rehearsal marks count only when
    // `keepMarks` (labels off): otherwise the structure replaces them.
    // Markers and jumps (M16) count only when `keepRepeats`, likewise.
    function measureContent(score, m, keepMarks, keepRepeats) {
        var found = [];
        if (keepRepeats) {
            var signs = measureSigns(m);
            for (var g = 0; g < signs.length; g++) {
                found.push("\"" + signs[g].text + "\" " + signs[g].name);
            }
        }
        var seg = m.firstSegment;
        while (seg) {
            if (seg.segmentType === root.Segment.ChordRest) {
                for (var t = 0; t < score.ntracks; t++) {
                    var e = seg.elementAt(t);
                    if (e && e.type === root.Element.CHORD) {
                        found.push("notes on staff " + Math.floor(t / 4));
                        break;
                    }
                }
            }
            if (seg.segmentType === root.Segment.ChordRest || seg.segmentType === root.Segment.TimeTick) {
                var ann = seg.annotations;
                for (var a = 0; a < ann.length; a++) {
                    if (!keepMarks && ann[a].type === root.Element.REHEARSAL_MARK) {
                        continue;
                    }
                    found.push((ann[a].text ? "\"" + ann[a].text + "\" " : "") + ann[a].name);
                }
            }
            seg = seg.nextInMeasure;
        }
        return found;
    }

    // Removes the measures from tick `fromTick` to the end, in one score.
    // removeElement(measure) = Score::deleteItem -> undoRemoveMeasures +
    // undoInsertTime, undoable, but for that score only (RemoveMeasures in
    // dom/undo.cpp does not touch linked parts; Score::deleteMeasures loops
    // over scoreList() itself, dom/edit.cpp). Last measure first.
    function removeTail(sc, fromTick) {
        var ms = [];
        var m = sc.firstMeasure;
        while (m) {
            if (m.tick.ticks >= fromTick) {
                ms.push(m);
            }
            m = m.nextMeasure;
        }
        for (var i = ms.length - 1; i >= 0; i--) {
            root.removeElement(ms[i]);
        }
        return ms.length;
    }

    // ── Repeats, voltas, markers, jumps (M16, DECISIONS.md D31) ─────

    // The markers (segno, coda...) and jumps (D.S....) of a measure: they
    // hang on the measure itself, not on a segment (Cursor.add, case JUMP /
    // MARKER, api cursor.cpp).
    function measureSigns(m) {
        var out = [];
        var els = m.elements;
        for (var i = 0; i < els.length; i++) {
            if (els[i].type === root.Element.MARKER || els[i].type === root.Element.JUMP) {
                out.push(els[i]);
            }
        }
        return out;
    }

    function markerName(v) {
        var names = ["SEGNO", "VARSEGNO", "CODA", "VARCODA", "CODETTA", "FINE", "TOCODA", "TOCODASYM",
                     "DA_CODA", "DA_DBLCODA", "USER"];
        for (var i = 0; i < names.length; i++) {
            if (root.MarkerType[names[i]] === v) {
                return names[i];
            }
        }
        return "UNKNOWN_" + v;
    }

    // Every volta of the score, or null when they can't be listed:
    // Score.spanners came with 4.7, and a range selection skips voltas
    // (Selection::updateSelectedElements, dom/select.cpp, both versions).
    function findVoltas(score) {
        var sp = score.spanners;
        if (sp === undefined || sp === null) {
            return null;
        }
        var out = [];
        for (var i = 0; i < sp.length; i++) {
            if (sp[i].type === root.Element.VOLTA) {
                out.push(sp[i]);
            }
        }
        return out;
    }

    function voltaJson(v, measures) {
        var t = v.spannerTick.ticks;
        var first = measureAtTick(measures, t);
        var last = measureAtTick(measures, t + v.spannerTicks.ticks - 1);
        var passes = [];
        var e = v.volta_ending;
        for (var i = 0; e && i < e.length; i++) {
            passes.push(e[i]);
        }
        return { start: first ? first.index : null, start_number: first ? first.number : null,
                 end: last ? last.index : null, end_number: last ? last.number : null,
                 passes: passes, text: v.beginText, closed: v.endHookType !== root.HookType.NONE };
    }

    function repeatsJson(score, measures) {
        var out = { starts: [], ends: [], voltas: null, signs: [] };
        for (var i = 0; i < measures.length; i++) {
            var m = measures[i].m;
            if (m.repeatStart) {
                out.starts.push({ index: i, number: measures[i].number });
            }
            if (m.repeatEnd) {
                out.ends.push({ index: i, number: measures[i].number, count: m.repeatCount });
            }
            var signs = measureSigns(m);
            for (var s = 0; s < signs.length; s++) {
                var el = signs[s];
                var j = { index: i, number: measures[i].number, text: el.text };
                if (el.type === root.Element.MARKER) {
                    j.marker = markerName(el.markerType);
                } else {
                    j.jump_to = el.jumpTo;
                    j.play_until = el.playUntil;
                    j.continue_at = el.continueAt;
                }
                out.signs.push(j);
            }
        }
        var voltas = findVoltas(score);
        if (voltas !== null) {
            out.voltas = [];
            for (var v = 0; v < voltas.length; v++) {
                out.voltas.push(voltaJson(voltas[v], measures));
            }
        }
        return out;
    }

    function hasRepeats(score) {
        var r = repeatsJson(score, measureList(score));
        return r.starts.length + r.ends.length > 0;
    }

    // The measures of the score and of each part, as one list per score.
    // Measures are not linked (dom/excerpt.cpp copies their flags when a
    // part is made): Measure::undoChangeProperty stays in its own score.
    function measuresOfAllScores(score) {
        var scores = [score];
        for (var x = 0; x < score.excerpts.length; x++) {
            if (score.excerpts[x].partScore) {
                scores.push(score.excerpts[x].partScore);
            }
        }
        var out = [];
        for (var s = 0; s < scores.length; s++) {
            var list = [];
            var m = scores[s].firstMeasure;
            while (m) {
                list.push(m);
                m = m.nextMeasure;
            }
            if (s > 0 && list.length !== out[0].length) {
                fail("write_failed", "A part has " + list.length + " measures, the score " + out[0].length);
            }
            out.push(list);
        }
        return out;
    }

    function setInAllScores(lists, i, name, value) {
        for (var s = 0; s < lists.length; s++) {
            if (lists[s][i][name] !== value) {
                lists[s][i][name] = value;
            }
        }
    }

    // Removes every volta, marker, jump and start repeat. End repeats go
    // with the barlines. One removal at a time, then a new scan: copies on
    // other system-object staves go with the first one (D19).
    function clearRepeats(score) {
        for (var guard = 0; guard < 1000; guard++) {
            var voltas = findVoltas(score);
            if (!voltas || voltas.length === 0) {
                break;
            }
            root.removeElement(voltas[0]);
        }
        var lists = measuresOfAllScores(score);
        for (var i = 0; i < lists[0].length; i++) {
            for (var g = 0; g < 100; g++) {
                var signs = measureSigns(lists[0][i]);
                if (signs.length === 0) {
                    break;
                }
                root.removeElement(signs[0]);
            }
            setInAllScores(lists, i, "repeatStart", false);
        }
    }

    // MuseScore prints "3x" over an end repeat played more than twice
    // (Score::undoUpdatePlayCountText), as an annotation of the barline's
    // segment. Right for a vamp, wrong under a "1., 2." ending: hidden there.
    // The setting doesn't follow links (PLAY_COUNT_TEXT_SETTING,
    // dom/property.cpp), hence every score.
    function showPlayCount(lists, i, show) {
        var want = show ? root.AutoCustomHide.AUTO : root.AutoCustomHide.HIDE;
        for (var s = 0; s < lists.length; s++) {
            var seg = lists[s][i].firstSegment;
            while (seg) {
                var ann = seg.segmentType === root.Segment.EndBarLine ? seg.annotations : [];
                for (var a = 0; a < ann.length; a++) {
                    if (ann[a].type === root.Element.PLAY_COUNT_TEXT && ann[a].playCountTextSetting !== want) {
                        ann[a].playCountTextSetting = want;
                    }
                }
                seg = seg.nextInMeasure;
            }
        }
    }

    // r: {starts: [index], ends: [{index, count, show_count}], voltas: [{start, end,
    // passes, text, closed}], signs: [{index, marker} | {index, text,
    // jump_to, play_until, continue_at}]}. The end repeat barlines are
    // already set. Returns the voltas as they are once in the score, the
    // only way to check them on 4.6.
    // Adding voltas, markers and jumps with Cursor.add follows
    // ghchen99/mcp-musescore (MIT, see README.md); undoAddElement copies these
    // system objects to the parts (dom/edit.cpp, editing/edit.cpp in 4.7.7).
    function writeRepeats(score, measures, r) {
        var i;
        var lists = measuresOfAllScores(score);
        var counts = {};
        for (i = 0; i < r.ends.length; i++) {
            counts[r.ends[i].index] = r.ends[i].count;
        }
        for (i = 0; i < measures.length; i++) {
            setInAllScores(lists, i, "repeatCount", counts[i] === undefined ? 2 : counts[i]);
        }
        for (i = 0; i < r.ends.length; i++) {
            showPlayCount(lists, r.ends[i].index, r.ends[i].show_count);
        }
        for (i = 0; i < r.starts.length; i++) {
            setInAllScores(lists, r.starts[i], "repeatStart", true);
        }
        var written = [];
        for (i = 0; i < r.voltas.length; i++) {
            var v = r.voltas[i];
            var a = measures[v.start];
            var b = measures[v.end];
            var volta = root.newElement(root.Element.VOLTA);
            // spannerTrack2 is left alone (D28).
            volta.spannerTick = root.fractionFromTicks(a.tick);
            volta.spannerTicks = root.fractionFromTicks(b.tick + b.len - a.tick);
            // A plain JS array is turned into an empty list, so the volta is
            // never played right (PropertyValue::fromQVariant, INT_VEC:
            // v.value<QList<int>>()). The list read from the property is a
            // typed one: fill it and give it back.
            var passes = volta.volta_ending;
            for (var n = 0; n < v.passes.length; n++) {
                passes.push(v.passes[n]);
            }
            volta.volta_ending = passes;
            volta.beginText = v.text;
            volta.endHookType = v.closed ? root.HookType.HOOK_90 : root.HookType.NONE;
            annotationCursor(score, 0, a.tick).add(volta);
            var w = voltaJson(volta, measures);
            if (w.passes.join() !== v.passes.join()) {
                fail("write_failed", "The ending \"" + v.text + "\" did not take its passes (" + v.passes.join()
                     + "): MuseScore has (" + w.passes.join() + "). Nothing changed.");
            }
            written.push(w);
        }
        for (i = 0; i < r.signs.length; i++) {
            var sign = r.signs[i];
            var el;
            if (sign.marker) {
                el = root.newElement(root.Element.MARKER);
                // Also sets the text and the label jumps look for
                // (Marker::setMarkerType, dom/marker.cpp).
                el.markerType = root.MarkerType[sign.marker];
            } else {
                // No jump-type property: MuseScore derives the type from
                // these three (Jump::jumpType, dom/jump.cpp).
                el = root.newElement(root.Element.JUMP);
                el.text = sign.text;
                el.jumpTo = sign.jump_to;
                el.playUntil = sign.play_until;
                el.continueAt = sign.continue_at;
            }
            annotationCursor(score, 0, measures[sign.index].tick).add(el);
        }
        return written;
    }

    // params: target_count (measures in the score afterwards), ends
    // (measure indexes that end a section, last one included), labels
    // ([{index, text}] or null to leave rehearsal marks alone), repeats
    // (see writeRepeats; null leaves repeats, voltas and jumps alone).
    //
    // Barlines: setting barlineType on an EndBarLine-segment BarLine goes
    // ScoreElement::set -> undoChangeProperty (api scoreelement.cpp) ->
    // BarLine::undoChangeProperty -> Score::undoChangeBarLineType(bl, t,
    // allStaves=true) (dom/barline.cpp, dom/edit.cpp; editing/edit.cpp in
    // 4.7.7): every staff and linked part, undoable. Rehearsal marks:
    // Cursor.add -> undoAddElement (api cursor.cpp default branch), and
    // removeElement removes linked copies too, hence the re-scan loop.
    function cmdApplyStructure(params) {
        var score = requireScore();
        var target = params.target_count;
        var ends = params.ends || [];
        var labels = params.labels;
        var repeats = params.repeats || null;
        var repeatEnds = [];
        for (var q = 0; repeats && q < repeats.ends.length; q++) {
            repeatEnds.push(repeats.ends[q].index);
        }
        if (typeof target !== "number" || target < 1 || target !== Math.floor(target)) {
            fail("bad_request", "target_count must be a positive integer, got " + target);
        }
        var measures = measureList(score);
        var before = measures.length;
        for (var i = 0; i < ends.length; i++) {
            if (ends[i] < 0 || ends[i] >= target) {
                fail("bad_request", "section end index " + ends[i] + " outside 0.." + (target - 1));
            }
        }

        // Refuse before changing anything if bars to remove are not empty.
        if (target < before) {
            var blocked = [];
            for (var k = target; k < before; k++) {
                var c = measureContent(score, measures[k].m, !labels, !repeats);
                if (c.length > 0) {
                    blocked.push("m." + measures[k].number + ": " + c.slice(0, 3).join(", "));
                }
            }
            if (blocked.length > 0) {
                fail("not_empty", "The score has " + (before - target) + " bar(s) too many, but some are not empty, "
                     + "nothing changed. " + blocked.slice(0, 8).join("; "));
            }
        }

        // On 4.6 existing voltas can't be found, so can't be removed.
        if (repeats && findVoltas(score) === null && hasRepeats(score)) {
            fail("repeats_present", "The score already has repeat barlines. MuseScore 4.6 doesn't let a plugin find "
                 + "voltas, so old ones could stay under the new ones. Nothing changed: undo the previous structure, "
                 + "or delete the repeat barlines and voltas by hand, then try again.");
        }

        var removed = 0;
        var resets = 0;
        var marksRemoved = 0;
        var voltasWritten = null;
        score.startCmd("Claude: apply structure");
        try {
            if (repeats) {
                clearRepeats(score);
            }
            if (target > before) {
                score.appendMeasures(target - before);
            } else if (target < before) {
                var fromTick = measures[target].tick;
                removed = removeTail(score, fromTick);
                var ex = score.excerpts;
                for (var x = 0; x < ex.length; x++) {
                    if (ex[x].partScore) {
                        removeTail(ex[x].partScore, fromTick);
                    }
                }
            }
            // New measures get their barline segments at layout (D19).
            measures = measureList(score);
            var last = measures[measures.length - 1];
            score.doLayout(root.fractionFromTicks(0), root.fractionFromTicks(last.tick + last.len));
            measures = measureList(score);
            if (measures.length !== target) {
                fail("write_failed", "Expected " + target + " measures after resizing, found " + measures.length);
            }

            for (var j = 0; j < measures.length; j++) {
                var want = null;
                var next = j + 1 < measures.length ? measures[j + 1].m : null;
                if (!repeats && (measures[j].m.repeatEnd || (next && next.repeatStart))) {
                    // Left alone: a double or final barline would remove
                    // the repeat (Score::undoChangeBarLineType).
                    continue;
                }
                if (repeatEnds.indexOf(j) >= 0) {
                    want = "END_REPEAT";
                } else if (j === measures.length - 1) {
                    want = "END";
                } else if (ends.indexOf(j) >= 0) {
                    want = "DOUBLE";
                }
                var bl = endBarLine(score, measures[j].m);
                if (!bl) {
                    fail("write_failed", "No end barline found in measure " + measures[j].number);
                }
                var cur = barlineName(bl.barlineType);
                if (want === null && (cur === "DOUBLE" || cur === "END" || cur === "END_REPEAT")) {
                    want = "NORMAL";
                    resets++;
                }
                if (want !== null && cur !== want) {
                    bl.barlineType = root.BarLineType[want];
                }
            }

            if (repeats) {
                voltasWritten = writeRepeats(score, measures, repeats);
            }

            if (labels) {
                for (var guard = 0; guard < 1000; guard++) {
                    var rms = rehearsalMarks(score);
                    if (rms.length === 0) {
                        break;
                    }
                    root.removeElement(rms[0].el);
                    marksRemoved++;
                }
                for (var l = 0; l < labels.length; l++) {
                    var cursor = annotationCursor(score, 0, measures[labels[l].index].tick);
                    var rm = root.newElement(root.Element.REHEARSAL_MARK);
                    // Text set before add (not owned yet: plain setProperty,
                    // api scoreelement.cpp), so the copies undoAddElement
                    // makes on other system-object staves carry it.
                    rm.text = labels[l].text;
                    cursor.add(rm);
                }
            }
        } catch (e) {
            score.endCmd(true);
            throw e;
        }
        score.endCmd(false);
        return { measures_before: before, measures_after: score.nmeasures, removed: removed,
                 barlines_reset: resets, rehearsal_marks_removed: marksRemoved, voltas: voltasWritten };
    }

    // One step back in MuseScore's undo history. The action code is "undo"
    // up to 4.6 and "action://notation/undo" from 4.7 (UNDO_ACTION_CODE in
    // notationactioncontroller.cpp: src/notation/internal/ at v4.6.5,
    // src/notationscene/internal/ at v4.7.7). PluginAPI::cmd passes unknown
    // names through unchanged in both versions (qmlpluginapi.cpp). D18.
    // ── Part layout (M18, DECISIONS.md D21) ─────────────────────────
    //
    // Verified in 4.6.5 and 4.7.7 (api/v1) and live on 4.7.7:
    //   - curScore is the score of the tab in front, so a part when a part
    //     tab is; Score.excerpts lists the parts from any of them.
    //   - Parts whose tab is closed are not laid out after an edit
    //     (Score::update skips them, cmd.cpp): doLayout on the partScore
    //     first. It also works on a closed part.
    //   - `visible` set in the main score reaches the linked part, unless
    //     that element was edited in the part; set in a part, it unlinks
    //     the element (EngravingItem::propertyPropagation). Hence main only.
    //   - Invisible annotations do not break multi-measure rests
    //     (measurelayout.cpp, validMMRestMeasure, breakMultiMeasureRest).

    // Title of the part whose tab is in front, null for the main score.
    function partInFront(score) {
        var ex = score.excerpts;
        for (var i = 0; i < ex.length; i++) {
            if (ex[i].partScore && ex[i].partScore.is(score)) {
                return ex[i].title;
            }
        }
        return null;
    }

    // Only for commands that edit the main score: a part gives no access to
    // it, and keeping a reference from earlier is unsafe (the wrapper holds a
    // bare pointer, dangling once the score is closed). Commands that edit
    // parts only work from any tab: excerpts is the main score's list, and
    // all the tabs share one undo stack (Score::undoStack, score.cpp).
    function requireMainScore() {
        var score = requireScore();
        var title = partInFront(score);
        if (title !== null) {
            throw { code: "part_in_front", message: "The part \"" + title + "\" is in front in MuseScore, and "
                    + "this changes the main score. Click the main score's tab, then try again." };
        }
        return score;
    }

    function layOut(score) {
        score.doLayout(root.fraction(0, 1), root.fraction(-1, 1));
    }

    // Per bar and staff: chords with normal heads, chords with slash heads,
    // segments holding a rest, measure repeats. Plus the annotations.
    // A 2- or 4-bar repeat has one sign, in its 1st or 2nd bar; its other
    // bars hold a rest that is not drawn, laid out with an empty bbox
    // (Rest::shouldNotBeDrawn, restlayout.cpp). TAB staves can hide rests
    // too, hence the sign required nearby. Those bars count as repeats;
    // joined: the sign sits on the barline after this bar.
    // skipNumbers: without the conductor's bar numbers (addStaffNumbers).
    function scoreContent(score, withRests, skipNumbers) {
        var measures = measureList(score);
        var bars = [];
        var harmonies = [];
        var texts = [];
        var marks = [];
        var wording = [];
        var timesigs = [];
        var tempos = [];
        var stacks = [];
        var pairs = [];
        var restItems = [];
        var undrawn = [];
        for (var i = 0; i < measures.length; i++) {
            var x = measures[i];
            var counts = [];
            undrawn.push([]);
            for (var s = 0; s < score.nstaves; s++) {
                counts.push({ notes: 0, slashes: 0, rests: 0, repeats: 0 });
            }
            var seg = x.m.firstSegment;
            while (seg) {
                var isCR = seg.segmentType === root.Segment.ChordRest;
                if (seg.segmentType === root.Segment.TimeSig) {
                    for (var ts = 0; ts < score.nstaves; ts++) {
                        var sig = seg.elementAt(ts * 4);
                        if (sig && sig.type === root.Element.TIMESIG) {
                            var f44 = frac(sig.timesig);
                            timesigs.push({ tick: seg.tick, staff: ts, n: f44.n, d: f44.d, type: sig.timesigType,
                                            top: sig.numeratorString || "", bottom: sig.denominatorString || "",
                                            visible: !!sig.visible });
                        }
                    }
                }
                if (isCR) {
                    for (var st = 0; st < score.nstaves; st++) {
                        var rest = false;
                        for (var v = 0; v < 4; v++) {
                            var el = seg.elementAt(st * 4 + v);
                            if (!el) {
                                continue;
                            }
                            if (el.type === root.Element.CHORD) {
                                var stack = muteStack(el);
                                if (stack) {
                                    stacks.push({ tick: seg.tick, staff: st, track: st * 4 + v,
                                                  signs: stack.map(function (x) { return x.sign; }) });
                                }
                                var joined = mutePairs(el);
                                for (var f = 0; f < joined.length; f++) {
                                    pairs.push({ tick: seg.tick, staff: st, track: st * 4 + v, text: joined[f].text });
                                }
                                if (el.notes[0].headGroup === root.NoteHeadGroup.HEAD_SLASH) {
                                    if (!counts[st].slashes) {
                                        counts[st].first_slash = seg.tick;
                                    }
                                    counts[st].slashes++;
                                } else {
                                    counts[st].notes++;
                                }
                            } else if (el.type === root.Element.REST) {
                                rest = true;
                                if (v === 0 && el.bbox.width === 0) {
                                    undrawn[i][st] = true;
                                }
                                if (withRests) {
                                    restItems.push({ bar: i, staff: st, voice: v, tick: seg.tick,
                                                     duration: frac(el.duration), tuplet: !!el.tuplet,
                                                     visible: !!el.visible, full: !!el.isFullMeasureRest });
                                }
                            } else if (el.type === root.Element.MEASURE_REPEAT) {
                                counts[st].repeats++;
                            }
                        }
                        if (rest) {
                            counts[st].rests++;
                        }
                    }
                }
                if (isCR || seg.segmentType === root.Segment.TimeTick) {
                    var ann = seg.annotations;
                    for (var a = 0; a < ann.length; a++) {
                        var e = ann[a];
                        if (isOwnComment(e) || (skipNumbers && isOwnNumber(e))) {
                            continue;
                        }
                        var item = { tick: seg.tick, staff: e.staffIdx, visible: !!e.visible };
                        if (e.type === root.Element.TEMPO_TEXT) {
                            tempos.push({ tick: seg.tick, text: e.text, visible: !!e.visible });
                        }
                        for (var kind in root.wordingTypes) {
                            if (e.type === root.wordingTypes[kind]) {
                                wording.push({ tick: seg.tick, staff: e.staffIdx, visible: !!e.visible, kind: kind,
                                               text: e.text });
                            }
                        }
                        if (e.type === root.Element.HARMONY) {
                            item.text = e.text;
                            item.unstacked = !!e.harmonyDoNotStackModifiers;
                            harmonies.push(item);
                        } else if (e.type === root.Element.STAFF_TEXT || e.type === root.Element.SYSTEM_TEXT) {
                            item.text = e.text;
                            item.system = e.type === root.Element.SYSTEM_TEXT;
                            if (Number(e.minDistance) < 0) {  // left by a drag (D45)
                                item.min_distance = Math.round(Number(e.minDistance) * 1000) / 1000;
                            }
                            texts.push(item);
                        } else {
                            item.name = e.name;
                            marks.push(item);
                        }
                    }
                }
                seg = seg.nextInMeasure;
            }
            var bl = endBarLine(score, x.m);
            var bar = measureJson(x);
            bar.staves = counts;
            bar.barline = bl ? barlineName(bl.barlineType) : null;
            bar.break_mmr = !!x.m.breakMmr;
            bar.breaks = [];
            var els = x.m.elements;
            for (var b = 0; b < els.length; b++) {
                if (els[b].type === root.Element.LAYOUT_BREAK) {
                    var t = els[b].layoutBreakType;
                    bar.breaks.push(t === root.LayoutBreak.LINE ? "line" : t === root.LayoutBreak.PAGE ? "page"
                                    : t === root.LayoutBreak.SECTION ? "section" : "nobreak");
                }
            }
            bars.push(bar);
        }
        var covered = [];
        for (var c = 0; c < bars.length; c++) {
            for (var cs = 0; cs < score.nstaves; cs++) {
                var n = bars[c].staves[cs];
                if (undrawn[c][cs] && !n.notes && !n.slashes && !n.repeats && n.rests === 1
                        && ((c > 0 && bars[c - 1].staves[cs].repeats) || (c > 1 && bars[c - 2].staves[cs].repeats)
                            || (c + 1 < bars.length && bars[c + 1].staves[cs].repeats))) {
                    covered.push([c, cs]);
                }
            }
        }
        for (var d = 0; d < covered.length; d++) {
            var before = covered[d][0] > 0 ? bars[covered[d][0] - 1] : null;
            if (before && before.staves[covered[d][1]].repeats && !before.staves[covered[d][1]].covered) {
                before.joined = true;
            }
            var cb = bars[covered[d][0]].staves[covered[d][1]];
            cb.rests = 0;
            cb.repeats = 1;
            cb.covered = true;
        }
        var staves = [];
        for (var k = 0; k < score.nstaves; k++) {
            staves.push(staffInfo(score, k));
        }
        var rms = rehearsalMarks(score);
        var rehearsal = [];
        for (var r = 0; r < rms.length; r++) {
            rehearsal.push({ tick: rms[r].tick, text: rms[r].el.text, title: isSectionTitle(rms[r].el) });
        }
        return { concert_pitch: concertPitchShown(score), staves: staves, bars: bars, harmonies: harmonies,
                 texts: texts, marks: marks, rehearsal_marks: rehearsal, rests: restItems,
                 wording: wording, timesigs: timesigs, tempos: tempos, mute_stacks: stacks, mute_pairs: pairs };
    }

    // Pages and systems as tick ranges, and the multi-measure rests shown.
    function scoreLayout(score) {
        var pages = [];
        for (var p = 0; p < score.pages.length; p++) {
            var systems = [];
            var ys = score.pages[p].systems;
            for (var y = 0; y < ys.length; y++) {
                var f = ys[y].firstMeasure;
                var l = ys[y].lastMeasure;
                if (f && l) {  // else a title or text frame
                    var sys = { start_tick: f.tick.ticks, end_tick: l.tick.ticks + l.ticks.ticks,
                                locked: !!ys[y].isLocked };
                    if (score.nstaves === 2) {  // a piano part: the staves this line shows
                        sys.staves = [0, 1].filter(function (n) { return ys[y].show(n); });
                    }
                    systems.push(sys);
                }
            }
            pages.push({ systems: systems });
        }
        var mm = [];
        var m = score.firstMeasureMM;
        while (m) {
            if (m.isMMRestStart) {
                mm.push({ tick: m.tick.ticks, len: m.ticks.ticks });
            }
            m = m.nextMeasureMM;
        }
        return { pages: pages, mmrests: mm };
    }

    // The instrument name in a part's title frame, null when there is none.
    // MeasureBase.prev and .elements, and subStyle: api/v1/elements.h, same in
    // 4.6.5 and 4.7.7; the styles are in Tid (qmlpluginapi.h).
    function partNameText(part) {
        for (var b = part.firstMeasure ? part.firstMeasure.prev : null; b; b = b.prev) {
            var els = b.elements;
            for (var i = 0; i < els.length; i++) {
                if (els[i].type === root.Element.TEXT && els[i].subStyle === root.Tid.INSTRUMENT_EXCERPT) {
                    return els[i];
                }
            }
        }
        return null;
    }

    // A laid-out part. numbers: our section bar numbers (M19) and how far
    // each is from the center of its bar, in spatiums.
    function partJson(title, part, withRests) {
        var own = ownNumbers(part);
        var numbers = [];
        for (var i = 0; i < own.length; i++) {
            numbers.push({ tick: own[i].tick, text: own[i].el.text, off: Math.round(own[i].off * 100) / 100,
                           above: own[i].el.placement === root.Placement.ABOVE, placed: own[i].placed });
        }
        // MuseScore's own measure numbers, per bar or multi-measure rest shown.
        var measureNumbers = [];
        for (var m = part.firstMeasureMM; m; m = m.nextMeasureMM) {
            var mode = m.measureNumberMode;
            measureNumbers.push({ tick: m.tick.ticks,
                                  mode: mode === root.MeasureNumberMode.SHOW ? "show"
                                      : mode === root.MeasureNumberMode.HIDE ? "hide" : "auto",
                                  shown: mode === root.MeasureNumberMode.SHOW
                                      || (mode === root.MeasureNumberMode.AUTO && !!m.showsMeasureNumberInAutoMode) });
        }
        var found = playerTexts(part);
        var playerTextList = [];
        for (var t = 0; t < found.length; t++) {
            playerTextList.push({ tick: found[t].tick, text: found[t].el.text,
                                  system: found[t].el.type === root.Element.SYSTEM_TEXT,
                                  above: found[t].el.placement === root.Placement.ABOVE,
                                  pulled: textPulledIn(found[t].el) });
        }
        var name = partNameText(part);
        var sectionMarks = drawnMarks(part).map(function (d) {
            return { tick: d.tick, line: d.line, title: d.title, text: d.el.text, x0: Math.round(d.x0 * 10) / 10,
                     x1: Math.round(d.x1 * 10) / 10, y: Math.round(d.y * 100) / 100 };
        });
        return { title: title, section_marks: sectionMarks, name_text: name ? name.text : null, content: scoreContent(part, withRests), layout: scoreLayout(part), numbers: numbers,
                 measure_numbers: measureNumbers, player_texts: playerTextList, texts_on_staff: textsOnStaff(part) };
    }

    // main is null when a part's tab is in front; the rests inside bars are
    // then read in the parts. main_required: refuse instead.
    // Visible texts drawn across a staff's lines: [{tick, staff, type, text,
    // overlap}], overlap in spatiums. EngravingItem.pos is relative to the
    // staff's top line for an annotation (EngravingItem::pagePos adds the
    // measure's and system's staff y to it), bbox is around pos, both in
    // spatiums (api/v1/elements.h, v4.7.0). The staff's height is (lines - 1)
    // x lineDistance, in spatiums; Staff.staffHeight(tick) is documented in
    // spatiums but returns raster units (330.7 for 5 lines at 82.68, seen live
    // on 4.7.7; D47). A text touching the lines is let through: 0.4 sp into
    // them at least.
    readonly property var textOnStaffTypes: [root.Element.STAFF_TEXT, root.Element.SYSTEM_TEXT,
        root.Element.PLAYTECH_ANNOTATION, root.Element.EXPRESSION, root.Element.REHEARSAL_MARK,
        root.Element.TEMPO_TEXT, root.Element.HARMONY]
    function textsOnStaff(score) {
        var out = [];
        function scan(m) {
            for (var seg = m.firstSegment; seg; seg = seg.nextInMeasure) {
                var ann = seg.annotations;
                for (var a = 0; a < ann.length; a++) {
                    var el = ann[a];
                    if (!el.visible || root.textOnStaffTypes.indexOf(el.type) < 0 || !el.staff || el.bbox.height <= 0) {
                        continue;
                    }
                    var at = root.fractionFromTicks(seg.tick);
                    var height = (Number(el.staff.lines(at)) - 1) * Number(el.staff.lineDistance(at));
                    var top = el.posY + el.bbox.y;
                    var overlap = Math.min(top + el.bbox.height, height) - Math.max(top, 0);
                    if (height > 0 && overlap >= 0.4) {
                        out.push({ tick: seg.tick, staff: el.staffIdx, type: el.name, text: el.text,
                                   overlap: Math.round(overlap * 10) / 10 });
                    }
                }
            }
        }
        for (var m = score.firstMeasureMM; m; m = m.nextMeasureMM) {
            scan(m);
        }
        return out;
    }

    function cmdGetPartLayout(params) {
        var score = params.main_required ? requireMainScore() : requireScore();
        var front = partInFront(score);
        var wanted = params.parts || null;
        var parts = [];
        var titles = [];
        var ex = score.excerpts;
        for (var i = 0; i < ex.length; i++) {
            titles.push(ex[i].title);
            if (!ex[i].partScore || (wanted && wanted.indexOf(ex[i].title) < 0)) {
                continue;
            }
            layOut(ex[i].partScore);
            parts.push(partJson(ex[i].title, ex[i].partScore, front !== null));
        }
        var main = front === null ? scoreContent(score, true, true) : null;
        if (main) {
            layOut(score);
        }
        return { division: root.division, name: score.scoreName, part_titles: titles,
                 part_in_front: front, main: main, main_texts_on_staff: main ? textsOnStaff(score) : null, parts: parts };
    }

    // runs: [{staff, voice (0-3), tick, rests: [{n, d}]}] in the main score.
    // Each run replaces rests by rests of the same total length (checked in
    // Python on what was just read). Cursor.addRest -> enterRest ->
    // setNoteRest: undoable, linked parts included, stays inside the gap.
    // full: [{staff, voice, tick}] = silent bars to turn into one
    // full-measure rest. addRest can't make one (setNoteRest is called with
    // rhythmic = false), so: select the bar's first rest, then MuseScore's
    // "full-measure-rest" action, which skips bars with notes
    // (Score::cmdFullMeasureRest). select(element) takes effect inside a
    // command, selectRange does not ("delete" then does nothing). Same code
    // in 4.6.5 and 4.7.7.
    function cmdRewriteRests(params) {
        var score = requireMainScore();
        var runs = params.runs || [];
        var full = params.full || [];
        var saved = saveSelection(score);
        score.startCmd("Claude: regroup rests");
        try {
            for (var i = 0; i < runs.length; i++) {
                var r = runs[i];
                checkStaff(score, r.staff);
                var cursor = score.newCursor();
                cursor.track = r.staff * 4 + r.voice;
                cursor.rewindToFraction(root.fractionFromTicks(r.tick));
                for (var k = 0; k < r.rests.length; k++) {
                    var el = cursor.element;
                    if (!el || el.type !== root.Element.REST || (k === 0 && cursor.tick !== r.tick)) {
                        fail("score_changed", "No rest at tick " + cursor.tick + " on staff " + r.staff);
                    }
                    cursor.setDuration(r.rests[k].n, r.rests[k].d);
                    cursor.addRest();
                }
            }
            for (var f = 0; f < full.length; f++) {
                checkStaff(score, full[f].staff);
                var c = score.newCursor();
                c.track = full[f].staff * 4 + full[f].voice;
                c.rewindToFraction(root.fractionFromTicks(full[f].tick));
                if (c.tick !== full[f].tick || !c.element || c.element.type !== root.Element.REST) {
                    fail("score_changed", "No rest at tick " + full[f].tick + " on staff " + full[f].staff);
                }
                score.selection.select(c.element);
                root.cmd("full-measure-rest");
                c.rewindToFraction(root.fractionFromTicks(full[f].tick));
                if (!c.element || !c.element.isFullMeasureRest) {
                    fail("write_failed", "MuseScore did not make a full-measure rest at tick " + full[f].tick
                         + " on staff " + full[f].staff + " (leave note input mode, then try again)");
                }
            }
            score.selection.clear();
        } catch (e) {
            score.endCmd(true);
            throw e;
        }
        score.endCmd(false);
        // Only a range (kept as ticks) is put back: a selected rest may be
        // one of those just replaced.
        if (saved.range) {
            restoreSelection(score, saved);
        }
        return { rewritten: runs.length, full: full.length };
    }

    function concertKeyAt(score, staff, tick) {
        var key = 0;
        for (var m = score.firstMeasure; m && m.tick.ticks <= tick; m = m.nextMeasure) {
            for (var seg = m.firstSegment; seg && seg.tick <= tick; seg = seg.nextInMeasure) {
                var ks = seg.segmentType === root.Segment.KeySig ? seg.elementAt(staff * 4) : null;
                if (ks && !ks.generated) {
                    key = ks.concertKey;
                }
            }
        }
        return key;
    }

    // A note of the key, so without an accidental, at least a tone away from
    // the bar's other notes, so that it changes none of theirs either.
    function slashPitch(score, staff, tick) {
        var tonic = 60 + (((concertKeyAt(score, staff, tick) * 7) % 12) + 12) % 12;
        var used = [];
        var m = score.firstMeasure;
        while (m.nextMeasure && m.nextMeasure.tick.ticks <= tick) {
            m = m.nextMeasure;
        }
        for (var seg = m.firstSegment; seg; seg = seg.nextInMeasure) {
            for (var v = 0; seg.segmentType === root.Segment.ChordRest && v < 4; v++) {
                var el = seg.elementAt(staff * 4 + v);
                for (var n = 0; el && el.type === root.Element.CHORD && n < el.notes.length; n++) {
                    if (el.notes[n].headGroup !== root.NoteHeadGroup.HEAD_SLASH) {
                        used.push(el.notes[n].pitch);
                    }
                }
            }
        }
        var steps = [0, 7, 2, 5, 9, 4, 12, 14, -3, -5, 17, 19];
        for (var i = 0; i < steps.length; i++) {
            if (used.every(function (p) { return Math.abs(p - tonic - steps[i]) > 1; })) {
                return tonic + steps[i];
            }
        }
        return tonic;
    }

    // ── Written keys of transposing instruments (M35, DECISIONS.md D42) ──
    // Verified in the 4.6.5 and 4.7.7 sources:
    //   - Staff.transpose(tick) follows the key: it is the interval between the
    //     written and the concert key, after the part's preference for sharps or
    //     flats (dom/staff.cpp). "Auto" gives at most 6 accidentals (transposeKey).
    //   - That preference can't be set by a plugin (apiv1 Part doesn't have it),
    //     and KeySig.actualKey always goes to the linked staves, so also to a
    //     main score in concert pitch (propertyLink(KEY), dom/property.cpp).
    //   - Note.tpc2 goes to the linked notes too; only written pitch shows it.
    //   - The text of a chord symbol changed in a part goes to the main score,
    //     unless textLinkedToMaster is false (EngravingItem::propertyPropagation).

    // Staves that transpose by more than octaves: where the key or the interval changes.
    function transposingStaves(score) {
        var measures = measureList(score);
        var out = [];
        for (var s = 0; s < score.nstaves; s++) {
            var st = score.staves[s];
            if (st.part.hasDrumStaff) {
                continue;
            }
            var changes = [];
            var transposes = false;
            var key = 0;
            for (var i = 0; i < measures.length; i++) {
                for (var seg = measures[i].m.firstSegment; seg && seg.tick === measures[i].tick; seg = seg.nextInMeasure) {
                    var ks = seg.segmentType === root.Segment.KeySig ? seg.elementAt(s * 4) : null;
                    if (ks && !ks.generated) {
                        key = ks.concertKey;
                    }
                }
                var tr = st.transpose(root.fractionFromTicks(measures[i].tick));
                var last = changes.length ? changes[changes.length - 1] : null;
                if (!last || last.concert !== key || last.diatonic !== tr.diatonic || last.chromatic !== tr.chromatic) {
                    changes.push({ tick: measures[i].tick, concert: key, diatonic: tr.diatonic, chromatic: tr.chromatic });
                }
                transposes = transposes || tr.chromatic % 12 !== 0;
            }
            if (transposes) {
                out.push({ staff: s, name: st.part.partName, changes: changes });
            }
        }
        return out;
    }

    function harmonyTexts(score) {
        var all = [];
        for (var s = 0; s < score.nstaves; s++) {
            all.push(s);
        }
        return annotationsIn(score, root.Element.HARMONY, all, 0, Infinity).map(function (h) {
            return { tick: h.tick, staff: h.staff, text: h.el.text, visible: !!h.el.visible };
        });
    }

    // grace: index in the chord's grace notes, -1 for the chord itself.
    function cmdGetSpelling(params) {
        var score = requireMainScore();
        var staves = transposingStaves(score);
        var measures = measureList(score);
        var notes = [];
        for (var i = 0; i < measures.length; i++) {
            for (var seg = measures[i].m.firstSegment; seg; seg = seg.nextInMeasure) {
                if (seg.segmentType !== root.Segment.ChordRest) {
                    continue;
                }
                for (var s = 0; s < staves.length; s++) {
                    for (var v = 0; v < 4; v++) {
                        var track = staves[s].staff * 4 + v;
                        var el = seg.elementAt(track);
                        if (!el || el.type !== root.Element.CHORD) {
                            continue;
                        }
                        for (var g = -1; g < el.graceNotes.length; g++) {
                            var list = (g < 0 ? el : el.graceNotes[g]).notes;
                            for (var n = 0; n < list.length; n++) {
                                notes.push({ staff: staves[s].staff, track: track, tick: seg.tick, grace: g, note: n,
                                             pitch: list[n].pitch, tpc1: list[n].tpc1, tpc2: list[n].tpc2,
                                             tie_back: !!list[n].tieBack,
                                             slash: list[n].headGroup === root.NoteHeadGroup.HEAD_SLASH });
                            }
                        }
                    }
                }
            }
        }
        var parts = [];
        var ex = score.excerpts;
        for (var p = 0; p < ex.length; p++) {
            var own = ex[p].partScore && !concertPitchShown(ex[p].partScore) ? transposingStaves(ex[p].partScore) : [];
            if (own.length) {
                parts.push({ title: ex[p].title, staves: own, harmonies: harmonyTexts(ex[p].partScore) });
            }
        }
        return { concert_pitch: concertPitchShown(score), bars: measures.map(measureJson), staves: staves, notes: notes,
                 harmonies: harmonyTexts(score), parts: parts };
    }

    // Chord symbols of the parts only. Undoing "text, then unlinked" the other way
    // round (unlinked first) would copy the main score's concert text into the
    // part: TextBase::setProperty(TEXT_LINKED_TO_MASTER) relinks, dom/textbase.cpp.
    // So: the text while still linked, which changes the main score and the other
    // parts with that staff (same new text), then unlink, then the main score back.
    function setPartChords(score, chords) {
        var all = [];
        for (var s = 0; s < score.nstaves; s++) {
            all.push(s);
        }
        var main = chords.length ? annotationsIn(score, root.Element.HARMONY, all, 0, Infinity) : [];
        var old = main.map(function (h) { return h.el.text; });
        var items = [];
        for (var c = 0; c < chords.length; c++) {
            var ch = chords[c];
            var found = annotationsIn(partByTitle(score, ch.part), root.Element.HARMONY, [ch.staff], ch.tick, ch.tick + 1)
                .filter(function (h) { return h.el.text === ch.text; });
            if (!found.length) {
                fail("score_changed", "No chord symbol " + ch.text + " at tick " + ch.tick + " in " + ch.part);
            }
            items.push({ el: found[0].el, text: ch.new_text });
        }
        for (var i = 0; i < items.length; i++) {
            if (items[i].el.text !== items[i].text) {
                items[i].el.text = items[i].text;
            }
        }
        for (var u = 0; u < items.length; u++) {
            items[u].el.textLinkedToMaster = false;
        }
        for (var m = 0; m < main.length; m++) {
            if (main[m].el.text !== old[m]) {
                main[m].el.text = old[m];
            }
        }
    }

    // notes: [{track, tick, grace, note, pitch, tpc2}] in the main score;
    // chords: [{part, staff, tick, text, new_text}] in the parts.
    function cmdSetSpelling(params) {
        var score = requireMainScore();
        score.startCmd("Claude: simpler keys and spellings");
        try {
            for (var i = 0; i < params.notes.length; i++) {
                var it = params.notes[i];
                var chord = chordAt(score, it.track, it.tick);
                if (chord && it.grace >= 0) {
                    chord = chord.graceNotes[it.grace];
                }
                var note = chord ? chord.notes[it.note] : null;
                if (!note || note.pitch !== it.pitch) {
                    fail("score_changed", "No note " + it.pitch + " at tick " + it.tick);
                }
                note.tpc2 = it.tpc2;
            }
            setPartChords(score, params.chords);
        } catch (e) {
            score.endCmd(true);
            throw e;
        }
        score.endCmd(false);
        return { notes: params.notes.length, chords: params.chords.length };
    }

    // What Tools > Fill with slashes writes (Chord::setSlash(true, true),
    // dom/chord.cpp, same in 4.6.5 and 4.7.7). The action itself crashes
    // MuseScore inside startCmd (D22). noStem, play and stemDirection do not
    // all reach the linked part, hence a call for each copy.
    function makeSlash(chord) {
        chord.noStem = true;
        chord.beamMode = root.Beam.NONE;
        chord.stemDirection = root.Direction.DOWN;
        var note = chord.notes[0];
        note.headGroup = root.NoteHeadGroup.HEAD_SLASH;
        note.fixed = true;
        note.fixedLine = 4;
        note.play = false;
    }

    function firstVoiceChord(score, staff, tick) {
        var cursor = score.newCursor();
        cursor.track = staff * 4;
        cursor.rewindToFraction(root.fractionFromTicks(tick));
        var el = cursor.segment && cursor.tick === tick ? cursor.element : null;
        return el && el.type === root.Element.CHORD ? el : null;
    }

    // slashes, lead (rests before the first slash): [{staff, tick, n, d}];
    // show: [{staff, tick}] chord symbols to make visible; chords: [{staff,
    // tick, text}] to add, silent: the rhythm section already plays them.
    function cmdWriteFills(params) {
        var score = requireMainScore();
        score.startCmd("Claude: slashes and chord symbols for fills");
        try {
            var all = params.lead.concat(params.slashes);
            for (var i = 0; i < all.length; i++) {
                var it = all[i];
                checkStaff(score, it.staff);
                var cursor = score.newCursor();
                cursor.track = it.staff * 4;
                cursor.rewindToFraction(root.fractionFromTicks(it.tick));
                if (cursor.tick !== it.tick || !cursor.element || cursor.element.type !== root.Element.REST) {
                    fail("score_changed", "No rest at tick " + it.tick + " on staff " + it.staff);
                }
                cursor.setDuration(it.n, it.d);
                if (i < params.lead.length) {
                    cursor.addRest();
                    continue;
                }
                var pitch = slashPitch(score, it.staff, it.tick);
                cursor.addNote(pitch, false);
                var chord = firstVoiceChord(score, it.staff, it.tick);
                if (!chord) {
                    fail("write_failed", "No slash written at tick " + it.tick + " on staff " + it.staff);
                }
                makeSlash(chord);
                var info = staffInfo(score, it.staff);
                for (var x = 0; x < score.excerpts.length; x++) {
                    var ps = score.excerpts[x].partScore;
                    for (var s = 0; ps && s < ps.nstaves; s++) {
                        var copy = ps.staves[s].part.partName === info.part_name ? firstVoiceChord(ps, s, it.tick) : null;
                        if (copy && copy.notes[0].pitch === pitch
                                && copy.notes[0].headGroup === root.NoteHeadGroup.HEAD_SLASH) {
                            makeSlash(copy);
                        }
                    }
                }
            }
            for (var v = 0; v < params.show.length; v++) {
                var at = params.show[v];
                var hs = annotationsIn(score, root.Element.HARMONY, [at.staff], at.tick, at.tick + 1);
                for (var h = 0; h < hs.length; h++) {
                    hs[h].el.visible = true;
                }
            }
            for (var c = 0; c < params.chords.length; c++) {
                var ch = params.chords[c];
                var el = root.newElement(root.Element.HARMONY);
                annotationCursor(score, ch.staff, ch.tick).add(el);
                el.text = ch.text;
                el.play = false;
                replaceHarmony(score, el, ch.tick, ch.text);
            }
        } catch (e) {
            score.endCmd(true);
            throw e;
        }
        score.endCmd(false);
        return { slashes: params.slashes.length };
    }

    // items: [{staff, tick}] in the main score.
    function cmdSetChordVisibility(params) {
        var score = requireMainScore();
        var items = params.items || [];
        var want = {};
        var staves = [];
        var last = 0;
        for (var i = 0; i < items.length; i++) {
            checkStaff(score, items[i].staff);
            want[items[i].staff + ":" + items[i].tick] = true;
            if (!containsStaff(staves, items[i].staff)) {
                staves.push(items[i].staff);
            }
            last = Math.max(last, items[i].tick);
        }
        var changed = 0;
        score.startCmd("Claude: chord symbol visibility");
        try {
            var found = annotationsIn(score, root.Element.HARMONY, staves, 0, last + 1);
            for (var k = 0; k < found.length; k++) {
                if (want[found[k].staff + ":" + found[k].tick] && found[k].el.visible !== params.visible) {
                    found[k].el.visible = params.visible;
                    changed++;
                }
            }
        } catch (e) {
            score.endCmd(true);
            throw e;
        }
        score.endCmd(changed === 0);
        return { changed: changed };
    }

    // main: [{staff, tick}] to hide in the main score; parts: [{title, shown:
    // [{staff, tick}]}], all the symbols the part shows. The main score first:
    // `visible` set there reaches the copies still linked to it; set in a part
    // it stays in the part (EngravingItem::propertyPropagation, UNLINK; same
    // rule in 4.6.5 and 4.7.7).
    function cmdPlaceChordSymbols(params) {
        var score = requireMainScore();
        var changed = 0;
        function apply(sc, wanted) {
            var all = [];
            for (var s = 0; s < sc.nstaves; s++) {
                all.push(s);
            }
            var found = annotationsIn(sc, root.Element.HARMONY, all, 0, Infinity);
            for (var i = 0; i < found.length; i++) {
                var want = wanted(found[i]);
                if (!!found[i].el.visible !== want) {
                    found[i].el.visible = want;
                    changed++;
                }
            }
        }
        function keys(items) {
            var out = {};
            items.forEach(function (x) { out[x.staff + ":" + x.tick] = true; });
            return out;
        }
        score.startCmd("Claude: where chord symbols are shown");
        try {
            var hide = keys(params.main);
            apply(score, function (h) { return !!h.el.visible && !hide[h.staff + ":" + h.tick]; });
            for (var p = 0; p < params.parts.length; p++) {
                var part = partByTitle(score, params.parts[p].title);
                var show = keys(params.parts[p].shown);
                apply(part, function (h) { return !!show[h.staff + ":" + h.tick]; });
                layOut(part);
                centerNumbers(part);
            }
            layOut(score);
        } catch (e) {
            score.endCmd(true);
            throw e;
        }
        score.endCmd(changed === 0);
        return { changed: changed };
    }

    // ── Fixing the parts (M19, DECISIONS.md D21) ─────────────────────
    //
    // These commands edit partScores in one command of the score in front,
    // main score or part: one undo step, shared by all tabs. Verified in the 4.6.5 and 4.7.7
    // sources and live on 4.7.7:
    //   - Line and page breaks are never linked between scores
    //     (Score::undoAddElement, LAYOUT_BREAK; excerpt.cpp skips them when
    //     a part is made), so adding or removing one stays in that part.
    //   - A break on the last bar of a multi-measure rest is copied to the
    //     rest at layout (measurelayout.cpp): always edit the real measure.
    //   - A staff text added in a part is linked to the main score; setting
    //     excludeFromParts removes the copies elsewhere
    //     (EngravingItem::manageExclusionFromParts). It is saved with the
    //     score, so it also tells our numbers from texts typed by hand.
    //   - Positions (pagePos, bbox, offsetX) are in spatiums.

    function partByTitle(score, title) {
        var ex = score.excerpts;
        for (var i = 0; i < ex.length; i++) {
            if (ex[i].title === title && ex[i].partScore) {
                return ex[i].partScore;
            }
        }
        fail("bad_part", "No part named \"" + title + "\"");
    }

    // Without tags: a font size or style set on a text is written in it.
    function isOwnNumber(el) {
        return el.type === root.Element.STAFF_TEXT && !!el.excludeFromParts && /^\d+$/.test(el.text.replace(/<[^>]*>/g, ""));
    }

    // Horizontal center for a bar's number: the repeat sign, else the
    // slashes (first to last), else the bar's own music area: a rhythm that
    // ends early, or the sign of a 2- or 4-bar repeat, which sits on a
    // barline (the number of bars it covers is not in the API).
    function barCenter(x, staff) {
        var items = [];
        var left = null;
        for (var seg = x.m.firstSegment; seg; seg = seg.nextInMeasure) {
            if (seg.segmentType !== root.Segment.ChordRest) {
                continue;
            }
            if (left === null) {
                left = seg.pagePos.x;
            }
            var el = seg.elementAt(staff * 4);
            if (el) {
                var item = el.type === root.Element.CHORD ? el.notes[0] : el;
                var a = item.pagePos.x + item.bbox.x;
                items.push({ a: a, b: a + item.bbox.width, tick: seg.tick,
                             sign: el.type === root.Element.MEASURE_REPEAT });
            }
        }
        var right = x.m.pagePos.x + x.m.bbox.width;
        if (left === null) {
            left = x.m.pagePos.x;
        }
        var middle = (left + right) / 2;
        if (items.length === 0) {
            return middle;
        }
        var last = items[items.length - 1];
        var center = (items[0].a + last.b) / 2;
        if (items[0].sign) {
            return Math.abs(center - middle) < (right - left) / 4 ? center : middle;
        }
        return last.tick - x.tick >= x.len / 2 ? center : middle;
    }

    // A drawn element as {l, t, r, b} on its page, in spatiums.
    function pageBox(el) {
        var l = el.pagePos.x + el.bbox.x;
        var t = el.pagePos.y + el.bbox.y;
        return { l: l, t: t, r: l + el.bbox.width, b: t + el.bbox.height };
    }

    // Height (offsetY) of a number centered at x. Just above
    // the staff, or above what sticks out of it there (notes, stems, hooks,
    // beams, articulations), hence under the chord symbols. MuseScore's
    // autoplace would stack it on top of any chord symbol that overlaps it
    // sideways, so it is off for our numbers; only a chord symbol or a text
    // that the number would really touch is stepped over. Measure.pagePos.y is the top line of the part's first
    // staff, where our numbers are (checked live on 4.7.7).
    function numberHeight(measures, i, el, x) {
        var gap = 0.4;
        var top = measures[i].m.pagePos.y;
        var l = x - el.bbox.width / 2 - 0.4;
        var r = x + el.bbox.width / 2 + 0.4;
        var limit = top;
        function rise(item) {
            if (item && item.visible) {
                var b = pageBox(item);
                if (b.l < r && b.r > l) {
                    limit = Math.min(limit, b.t);
                }
            }
        }
        var seg;
        for (seg = measures[i].m.firstSegment; seg; seg = seg.nextInMeasure) {
            if (seg.segmentType !== root.Segment.ChordRest) {
                continue;
            }
            for (var v = 0; v < 4; v++) {
                var cr = seg.elementAt(v);
                if (!cr) {
                    continue;
                }
                if (cr.type !== root.Element.CHORD) {
                    rise(cr);
                    continue;
                }
                for (var n = 0; n < cr.notes.length; n++) {
                    rise(cr.notes[n]);
                }
                for (var a = 0; a < cr.articulations.length; a++) {
                    rise(cr.articulations[a]);
                }
                rise(cr.stem);
                rise(cr.hook);
                rise(cr.beam);
            }
        }
        var boxes = [];
        // A chord symbol may reach into the next bar, or start before its own.
        for (var k = Math.max(0, i - 1); k <= Math.min(measures.length - 1, i + 1); k++) {
            for (seg = measures[k].m.firstSegment; seg; seg = seg.nextInMeasure) {
                var ann = seg.annotations;
                for (var q = 0; q < ann.length; q++) {
                    if (!ann[q].visible || ann[q].staffIdx !== 0 || isOwnNumber(ann[q])) {
                        continue;
                    }
                    var b = pageBox(ann[q]);
                    if (b.l < r && b.r > l) {
                        boxes.push(b);
                    }
                }
            }
        }
        boxes.sort(function(p, q) { return q.b - p.b; });  // from the staff up
        var bottom = limit - gap;
        for (var h = 0; h < boxes.length; h++) {
            if (boxes[h].t < bottom && boxes[h].b > bottom - el.bbox.height) {
                bottom = boxes[h].t - gap;
            }
        }
        return bottom - top - (el.bbox.y + el.bbox.height);
    }

    // Our numbers in a laid-out part: [{el, tick, staff, off, y, placed}],
    // off = how far the number is sideways from where it should be, y =
    // numberHeight, placed = it is at that height.
    function ownNumbers(part) {
        var out = [];
        var measures = measureList(part);
        for (var i = 0; i < measures.length; i++) {
            for (var seg = measures[i].m.firstSegment; seg; seg = seg.nextInMeasure) {
                var ann = seg.annotations;
                for (var a = 0; a < ann.length; a++) {
                    if (isOwnNumber(ann[a])) {
                        var el = ann[a];
                        var center = barCenter(measures[i], el.staffIdx);
                        var y = numberHeight(measures, i, el, center);
                        out.push({ el: el, tick: seg.tick, staff: el.staffIdx, y: y,
                                   off: center - (el.pagePos.x + el.bbox.x + el.bbox.width / 2),
                                   placed: !el.autoplace && Math.abs(el.offsetY - y) <= 0.02 });
                    }
                }
            }
        }
        return out;
    }

    // Offsets are fixed, so they are set again whenever bars change width.
    // Several rounds: chord symbols come down once the numbers no longer push
    // them up.
    function centerNumbers(part) {
        alignTitles(part); // first: the numbers step over the titles
        var list = [];
        for (var round = 0; round < 4; round++) {
            layOut(part);
            list = ownNumbers(part);
            var moved = false;
            for (var i = 0; i < list.length; i++) {
                var n = list[i];
                if (!n.placed) {
                    moved = true;
                    if (n.el.autoplace) {
                        n.el.autoplace = false;
                    }
                    n.el.offsetY = n.y;
                }
                if (Math.abs(n.off) > 0.02) {
                    moved = true;
                    n.el.offsetX = n.el.offsetX + n.off;
                }
            }
            if (!moved) {
                break;
            }
        }
        layOut(part);
        return list.length;
    }

    // parts: [{title, remove: [tick], items: [{tick, text}]}]. Only our own
    // numbers are removed; new ones go on the part's first staff.
    function cmdWriteBarNumbers(params) {
        var score = requireScore();
        var removed = 0;
        var written = 0;
        score.startCmd("Claude: number section bars");
        try {
            for (var p = 0; p < params.parts.length; p++) {
                var job = params.parts[p];
                var part = partByTitle(score, job.title);
                layOut(part);
                var old = ownNumbers(part);
                for (var i = 0; i < old.length; i++) {
                    if (job.remove.indexOf(old[i].tick) >= 0) {
                        root.removeElement(old[i].el);
                        removed++;
                    }
                }
                for (var k = 0; k < job.items.length; k++) {
                    var el = root.newElement(root.Element.STAFF_TEXT);
                    el.text = job.items[k].text;
                    annotationCursor(part, 0, job.items[k].tick).add(el);
                    el.excludeFromParts = true;
                    // Whatever the style says for staff texts. Before any
                    // offset: the height then follows the style for "above".
                    el.placement = root.Placement.ABOVE;
                    written++;
                }
                centerNumbers(part);
            }
        } catch (e) {
            score.endCmd(true);
            throw e;
        }
        score.endCmd(false);
        return { written: written, removed: removed };
    }

    // parts: [{title, show: [tick], hide: [tick]}], ticks of bars or
    // multi-measure rests as shown. Measure.measureNumberMode is in the API
    // since 4.6 (elements.h). Set in a part it stays in that part (checked
    // live on 4.7.7). A multi-measure rest is a measure of its own, with its
    // own mode: walk firstMeasureMM, not the real measures.
    function cmdSetMeasureNumbers(params) {
        var score = requireScore();
        var changed = 0;
        score.startCmd("Claude: measure numbers");
        try {
            for (var p = 0; p < params.parts.length; p++) {
                var job = params.parts[p];
                var part = partByTitle(score, job.title);
                layOut(part);
                for (var m = part.firstMeasureMM; m; m = m.nextMeasureMM) {
                    var t = m.tick.ticks;
                    var mode = job.show.indexOf(t) >= 0 ? root.MeasureNumberMode.SHOW
                             : job.hide.indexOf(t) >= 0 ? root.MeasureNumberMode.HIDE : null;
                    if (mode !== null && m.measureNumberMode !== mode) {
                        m.measureNumberMode = mode;
                        changed++;
                    }
                }
                centerNumbers(part);
            }
        } catch (e) {
            score.endCmd(true);
            throw e;
        }
        score.endCmd(changed === 0);
        return { changed: changed };
    }

    // Visible texts for the player: staff, system and playing technique texts
    // (styles, mutes...), without numbers (bar counts stay above). A
    // multi-measure rest is a measure of its own with its own copies of the
    // texts, the ones drawn: both are listed.
    function playerTexts(part) {
        var out = [];
        function collect(m) {
            for (var seg = m.firstSegment; seg; seg = seg.nextInMeasure) {
                var ann = seg.annotations;
                for (var a = 0; a < ann.length; a++) {
                    var el = ann[a];
                    if ((el.type === root.Element.STAFF_TEXT || el.type === root.Element.SYSTEM_TEXT
                            || el.type === root.Element.PLAYTECH_ANNOTATION)
                            && el.visible && !/^\(?\d+\)?$/.test(el.text.replace(/<[^>]*>/g, "").trim())) {
                        out.push({ el: el, tick: seg.tick });
                    }
                }
            }
        }
        for (var m = part.firstMeasure; m; m = m.nextMeasure) {
            collect(m);
        }
        for (var mm = part.firstMeasureMM; mm; mm = mm.nextMeasureMM) {
            if (mm.isMMRestStart) {
                collect(mm);
            }
        }
        return out;
    }

    // parts: [{title, ticks}]: system texts made invisible in that part.
    // `visible` set in a part stays in that part (propertyPropagation:
    // UNLINK), and an invisible text no longer splits a multi-measure rest
    // (breakMultiMeasureRest, rendering/score/measurelayout.cpp; same in 4.6.5
    // and 4.7.7). The copy on a multi-measure rest is hidden too.
    function cmdHideSystemTexts(params) {
        var score = requireScore();
        var changed = 0;
        score.startCmd("Claude: hide system texts over rests");
        try {
            for (var p = 0; p < params.parts.length; p++) {
                var part = partByTitle(score, params.parts[p].title);
                layOut(part);
                var list = playerTexts(part);
                for (var i = 0; i < list.length; i++) {
                    if (list[i].el.type === root.Element.SYSTEM_TEXT
                            && params.parts[p].ticks.indexOf(list[i].tick) >= 0) {
                        list[i].el.visible = false;
                        changed++;
                    }
                }
                layOut(part);
                centerNumbers(part);
            }
        } catch (e) {
            score.endCmd(true);
            throw e;
        }
        score.endCmd(changed === 0);
        return { changed: changed };
    }

    // parts: [{title, system_only}]; system_only leaves the staff's own texts
    // where they are. `placement` set in a part stays in that part
    // (EngravingItem::propertyPropagation: UNLINK). MuseScore then takes the
    // style's height for "below" (EngravingObject::undoChangeProperty,
    // PLACEMENT), except for a text moved by hand: that one is set here. Only
    // after a layout: a new offset counts as a drag, and layout flips the
    // placement back if the text was still on the other side of the staff
    // (Autoplace::rebaseOffset, rendering/score/autoplace.cpp).
    // A text below the staff with a negative minDistance: autoplace lets it
    // that far into what lies above it, the staff included. MuseScore stores
    // one when a text is dragged by hand (Autoplace::rebaseMinDistance); a
    // copy moved below in a part keeps the one of the main score, where it
    // was above, and lands on the lines.
    function textPulledIn(el) {
        return el.placement === root.Placement.BELOW && Number(el.minDistance) < 0;
    }

    function cmdSetTextsBelow(params) {
        var score = requireScore();
        var changed = 0;
        score.startCmd("Claude: texts below the staff");
        try {
            for (var p = 0; p < params.parts.length; p++) {
                var part = partByTitle(score, params.parts[p].title);
                layOut(part);
                var list = playerTexts(part);
                var moved = [];
                for (var i = 0; i < list.length; i++) {
                    var el = list[i].el;
                    if (params.parts[p].system_only && el.type !== root.Element.SYSTEM_TEXT) {
                        continue;
                    }
                    var pulled = textPulledIn(el);
                    if (el.placement === root.Placement.ABOVE || pulled) {
                        if (!pulled) {
                            el.placement = root.Placement.BELOW;
                        }
                        // minDistance is a POSITION property like placement: set in
                        // a part, it stays there (property.cpp, v4.7.0; checked live
                        // on 4.7.7, D45). Before the layout: it is not a drag.
                        var base = Number(part.style.value(el.type === root.Element.SYSTEM_TEXT ? "systemTextMinDistance"
                                                                                                 : "staffTextMinDistance"));
                        if (Number(el.minDistance) < base) {
                            el.minDistance = base;
                        }
                        moved.push(el);
                        changed++;
                    }
                }
                layOut(part);
                for (var k = 0; k < moved.length; k++) {
                    var y = part.style.value(moved[k].type === root.Element.SYSTEM_TEXT ? "systemTextPosBelow"
                                                                                        : "staffTextPosBelow").y;
                    if (Math.abs(moved[k].offsetY - y) > 0.01) {
                        moved[k].offsetY = y;
                    }
                }
                centerNumbers(part);
            }
        } catch (e) {
            score.endCmd(true);
            throw e;
        }
        score.endCmd(changed === 0);
        return { changed: changed };
    }

    // set: [{tick, type: "line" | "page"}] and clear: [tick], ticks of
    // measures of one part. Section breaks and "keep together" are never
    // touched. lock: [{start, end}], ticks of the first and last bars of lines
    // that would not fit otherwise: MuseScore squeezes a locked system onto
    // one line (HorizontalSpacing::squeezeSystemToFit). Score.makeIntoSystem is
    // in the API since 4.6; it removes the line break at the end of the line
    // (the lock replaces it) and keeps a page break. unlock: remove the part's
    // locks first. addRemoveSystemLocks(0, false) does it on the selection,
    // which must be set before the command: inside one, selectRange only
    // takes effect at its end (api/v1/selection.cpp). With trial, the result is laid out, read, then rolled back:
    // nothing is left in the score nor in the undo history.
    function cmdSetPartBreaks(params) {
        var score = requireScore();
        var part = partByTitle(score, params.part);
        var want = {};
        for (var i = 0; i < params.set.length; i++) {
            want[params.set[i].tick] = params.set[i].type;
        }
        var result = null;
        var measures = measureList(part);
        var saved = null;
        if (params.unlock) {
            var lastBar = measures[measures.length - 1];
            saved = saveSelection(part);
            // + 1: past the end, the range has no end segment and includes the
            // whole last bar; else it stops at the last bar's last segment, and
            // a lock on the last line can be missed.
            part.selection.selectRange(0, lastBar.tick + lastBar.len + 1, 0, part.nstaves);
        }
        score.startCmd("Claude: part layout");
        try {
            if (params.unlock) {
                part.addRemoveSystemLocks(0, false);
            }
            for (var k = 0; k < measures.length; k++) {
                var x = measures[k];
                var type = want[x.tick];
                if (!type && params.clear.indexOf(x.tick) < 0) {
                    continue;
                }
                var old = [];
                for (var e = 0; e < x.m.elements.length; e++) {
                    var b = x.m.elements[e];
                    if (b.type === root.Element.LAYOUT_BREAK && (b.layoutBreakType === root.LayoutBreak.LINE
                                                                || b.layoutBreakType === root.LayoutBreak.PAGE)) {
                        old.push(b);
                    }
                }
                for (var o = 0; o < old.length; o++) {
                    root.removeElement(old[o]);
                }
                if (type) {
                    var cursor = part.newCursor();
                    cursor.track = 0;
                    cursor.rewindToFraction(root.fractionFromTicks(x.tick));
                    if (!cursor.measure || cursor.measure.tick.ticks !== x.tick) {
                        fail("write_failed", "Could not place the cursor at tick " + x.tick);
                    }
                    var brk = root.newElement(root.Element.LAYOUT_BREAK);
                    brk.layoutBreakType = type === "page" ? root.LayoutBreak.PAGE : root.LayoutBreak.LINE;
                    cursor.add(brk);
                }
            }
            var locks = params.lock || [];
            if (locks.length) {
                layOut(part);
            }
            for (var q = 0; q < locks.length; q++) {
                part.makeIntoSystem(shownMeasureAt(part, locks[q].start), shownMeasureAt(part, locks[q].end));
            }
            centerNumbers(part);
            if (params.trial) {
                result = partJson(params.part, part, false);
            }
        } catch (err) {
            score.endCmd(true);
            layOut(part);
            if (saved) {
                restoreSelection(part, saved);
            }
            throw err;
        }
        score.endCmd(!!params.trial);
        layOut(part);
        if (saved) {
            restoreSelection(part, saved);
        }
        return result || partJson(params.part, part, false);
    }

    // ── Piano parts on one staff (M34, DECISIONS.md D41) ─────────────
    //
    // clear: [{staff, tick, end}] = bars of the main score to empty; hide:
    // [{staff, tick}] = chord symbols to hide; parts: titles of the piano parts.
    // Verified in the 4.7.7 source and live:
    //   - hideWhenEmpty and hideStavesWhenIndividuallyEmpty are declared for
    //     EngravingItem only: on a Staff or a Part they are undefined.
    //   - System.setHideStaffIfEmpty (4.7) marks every measure of the system
    //     (Score::cmdSetHideStaffIfEmptyOverride), undoable, saved with them. A
    //     line hides the staff if one of its measures is marked and all are
    //     empty (computeHideMode, systemlayout.cpp), so the marks still work
    //     after the breaks change. A multi-measure rest is a measure of its
    //     own, not saved: the real bars are marked too, with those rests off.
    //   - Removing a repeat sign leaves a full-measure rest (Score::deleteItem).
    function cmdPianoStaves(params) {
        var score = requireMainScore();
        var parts = params.parts.map(function (t) { return partByTitle(score, t); });
        var saved = saveSelection(score);
        var supported = mscoreMajorVersion > 4 || (mscoreMajorVersion === 4 && mscoreMinorVersion >= 7);
        function mark(part) {
            layOut(part);
            for (var p = 0; p < part.pages.length; p++) {
                var ys = part.pages[p].systems;
                for (var y = 0; y < ys.length; y++) {
                    if (ys[y].firstMeasure) {
                        ys[y].setHideStaffIfEmpty(1, root.AutoOnOff.ON);
                    }
                }
            }
        }
        score.startCmd("Claude: piano staves");
        try {
            for (var i = 0; i < params.clear.length; i++) {
                emptyBar(score, params.clear[i]);
            }
            for (var h = 0; h < params.hide.length; h++) {
                var at = params.hide[h];
                annotationsIn(score, root.Element.HARMONY, [at.staff], at.tick, at.tick + 1).forEach(function (x) {
                    x.el.visible = false;
                });
            }
            for (var k = 0; supported && k < parts.length; k++) {
                var joined = parts[k].style.value("createMultiMeasureRests");
                if (joined) {
                    parts[k].style.setValue("createMultiMeasureRests", false);
                    mark(parts[k]);
                    parts[k].style.setValue("createMultiMeasureRests", true);
                }
                mark(parts[k]);
                centerNumbers(parts[k]);
            }
        } catch (e) {
            score.endCmd(true);
            restoreSelection(score, saved);
            throw e;
        }
        score.endCmd(false);
        restoreSelection(score, saved);
        return { supported: supported };
    }

    function emptyBar(score, bar) {
        checkStaff(score, bar.staff);
        for (var v = 3; v >= 0; v--) {
            var cursor = score.newCursor();
            cursor.track = bar.staff * 4 + v;
            cursor.rewindToFraction(root.fractionFromTicks(bar.tick));
            var found = [];
            for (var seg = cursor.measure.firstSegment; seg; seg = seg.nextInMeasure) {
                var el = seg.segmentType === root.Segment.ChordRest ? seg.elementAt(bar.staff * 4 + v) : null;
                if (el && (el.type === root.Element.CHORD || el.type === root.Element.MEASURE_REPEAT || v > 0)) {
                    found.push(el);
                }
            }
            for (var f = 0; f < found.length; f++) {
                root.removeElement(found[f]);
            }
        }
        var c = score.newCursor();
        c.track = bar.staff * 4;
        c.rewindToFraction(root.fractionFromTicks(bar.tick));
        if (c.element && c.element.type === root.Element.REST && !c.element.isFullMeasureRest) {
            score.selection.select(c.element);  // see cmdRewriteRests
            root.cmd("full-measure-rest");
        }
    }

    // ── The conductor's score (M33, DECISIONS.md D40) ────────────────
    //
    // Verified in the 4.6.5 and 4.7.7 sources and live on 4.7.7:
    //   - Style.setValue is undoable and changes one score (see Fonts). Page
    //     sizes are in inches; spatium is in MuseScore's units (1200 per
    //     inch), as Style.value gives it.
    //   - "insert-vbox" puts a frame before the selected element's bar or
    //     frame (NotationInteraction::addBoxes). A frame can't be selected from
    //     a plugin, its texts can (UndoMacro::canRecordSelectedElement).
    //     MuseScore copies the frame into every part; excludeFromParts removes
    //     the copies (Box::manageExclusionFromParts).
    //   - Breaks are never linked between scores (see cmdSetPartBreaks).
    //   - Measure.measureNumberMode set in the main score changes the parts too
    //     (seen live on 4.7.7), the style settings don't: every bar is
    //     numbered through measureNumberInterval.

    // Title, authors... alone on page 1: a page break on the last frame before the
    // first bar.
    function hasTitlePage(score) {
        var f = score.firstMeasure.prev;
        for (var i = 0; f && i < f.elements.length; i++) {
            if (f.elements[i].type === root.Element.LAYOUT_BREAK && f.elements[i].layoutBreakType === root.LayoutBreak.PAGE) {
                return true;
            }
        }
        return false;
    }

    // Whether every page's last staff ends above the bottom margin.
    function stavesFit(score) {
        var bottom = (score.style.value("pageHeight") - score.style.value("pageOddBottomMargin")) * 1200
                     / score.style.value("spatium");
        for (var p = 0; p < score.pages.length; p++) {
            var ys = score.pages[p].systems;
            for (var y = 0; y < ys.length; y++) {
                if (!ys[y].lastMeasure) {
                    continue;
                }
                for (var seg = ys[y].lastMeasure.firstSegment; seg; seg = seg.nextInMeasure) {
                    var line = seg.segmentType === root.Segment.EndBarLine ? seg.elementAt((score.nstaves - 1) * 4) : null;
                    if (line && pageBox(line).b > bottom + 0.05) {
                        return false;
                    }
                }
            }
        }
        return true;
    }

    // In continuous view a score has one page with one system. Score.layoutMode
    // (0: page view) is the view only, not in the undo history; put back after.
    function inPageView(score, work) {
        return inView(score, 0, work);
    }

    function inView(score, mode, work) {
        var view = score.layoutMode;
        if (view === mode) {
            return work(score);
        }
        score.layoutMode = mode;
        try {
            return work(score);
        } finally {
            score.layoutMode = view;
            layOut(score);
        }
    }

    // params.style: the keys to read.
    function conductorState(score, params) {
        layOut(score);
        var style = {};
        for (var k in params.style) {
            style[k] = score.style.value(k);
        }
        var hidden = [];
        for (var m = score.firstMeasure; m; m = m.nextMeasure) {
            if (m.measureNumberMode === root.MeasureNumberMode.HIDE) {
                hidden.push(m.tick.ticks);
            }
        }
        var staffNumbers = conductorNumbers(score).map(function (n) {
            return { tick: n.tick, staff: n.el.staffIdx, text: n.el.text.replace(/<[^>]*>/g, "") };
        });
        var own = conductorNumbers(score);
        function clash(n) { return chordShortfall(n, 0) > 0.02; }
        var onChords = own.map(clash);
        var onChordsLine = inView(score, 2, function () { layOut(score); return own.map(clash); });
        var offs = offsetsInContinuousView(score, own);
        function ticks(test) {
            return own.filter(function (n, i) { return test(i); }).map(function (n) { return n.tick; });
        }
        return { numbers_on_chords: ticks(function (i) { return onChords[i] || onChordsLine[i]; }),
                 numbers_off: ticks(function (i) { return Math.abs(offs[i]) > 0.3; }),
                 staff_numbers: staffNumbers, style: style, staff_space: score.style.value("spatium") * 25.4 / 1200, title_page: hasTitlePage(score),
                 pages: scoreLayout(score).pages, fits: stavesFit(score), hidden_numbers: hidden };
    }

    // Texts of the main score with a negative minDistance, left by a drag
    // (Autoplace::rebaseMinDistance): autoplace lets them that far into the
    // staff (D45, D47). They get the style's distance; their offset stays.
    // Set in the main score, it also reaches the linked copies in the parts
    // that kept the main score's value. Bar numbers we place (autoplace off)
    // are left alone. Returns how many were reset.
    function resetDraggedTexts(score) {
        var count = 0;
        for (var m = score.firstMeasure; m; m = m.nextMeasure) {
            for (var seg = m.firstSegment; seg; seg = seg.nextInMeasure) {
                var ann = seg.annotations;
                for (var a = 0; a < ann.length; a++) {
                    var el = ann[a];
                    if ((el.type === root.Element.STAFF_TEXT || el.type === root.Element.SYSTEM_TEXT)
                            && el.autoplace && Number(el.minDistance) < 0) {
                        el.minDistance = Number(score.style.value(el.type === root.Element.SYSTEM_TEXT
                                                                  ? "systemTextMinDistance" : "staffTextMinDistance"));
                        count++;
                    }
                }
            }
        }
        return count;
    }

    // style: values; page_ends: ticks of the last bars of the pages; staff_numbers:
    // [{staff, tick, text}], see addStaffNumbers; staff_spaces: sizes in mm, largest
    // first: the first with which all the staves fit is kept; chord_distance: see
    // placeStaffNumbers; reset_dragged: see resetDraggedTexts. All line and page
    // breaks and system locks of the main score are replaced. trial: read, then roll back.
    function cmdSetConductor(score, params) {
        var measures = measureList(score);
        var last = measures[measures.length - 1];
        var saved = saveSelection(score);
        score.selection.selectRange(0, last.tick + last.len + 1, 0, score.nstaves);  // see cmdSetPartBreaks
        var state = null;
        score.startCmd("Claude: conductor's score");
        try {
            score.addRemoveSystemLocks(0, false);
            for (var k in params.style) {
                if (score.style.value(k) === undefined) {
                    fail("write_failed", "This MuseScore has no style setting " + k);
                }
                score.style.setValue(k, params.style[k]);
            }
            for (var i = 0; i < measures.length; i++) {
                var m = measures[i].m;
                var old = [];
                for (var e = 0; e < m.elements.length; e++) {
                    var b = m.elements[e];
                    if (b.type === root.Element.LAYOUT_BREAK && (b.layoutBreakType === root.LayoutBreak.LINE
                                                                || b.layoutBreakType === root.LayoutBreak.PAGE)) {
                        old.push(b);
                    }
                }
                for (var o = 0; o < old.length; o++) {
                    root.removeElement(old[o]);
                }
                if (params.page_ends.indexOf(measures[i].tick) >= 0) {
                    var brk = root.newElement(root.Element.LAYOUT_BREAK);
                    brk.layoutBreakType = root.LayoutBreak.PAGE;
                    m.add(brk);
                }
            }
            if (!hasTitlePage(score)) {
                addTitlePage(score);
            }
            if (params.reset_dragged) {
                resetDraggedTexts(score);
            }
            var oldNumbers = conductorNumbers(score);
            for (var n = 0; n < oldNumbers.length; n++) {
                root.removeElement(oldNumbers[n].el);
            }
            addStaffNumbers(score, params.staff_numbers);
            alignTitles(score);  // heights left from the old lines would count in the size
            for (var s = 0; s < params.staff_spaces.length; s++) {
                score.style.setValue("spatium", params.staff_spaces[s] * 1200 / 25.4);
                score.style.setValue("minHarmonyDistance", params.chord_distance);
                layOut(score);
                if (!stavesFit(score)) {
                    continue;
                }
                alignTitles(score);
                placeStaffNumbers(score);  // may raise the chord symbols
                if (stavesFit(score)) {
                    break;
                }
            }
            // Heights of letters and titles set in the main score change the
            // parts too (seen live on 4.7.7): level them again there.
            for (var x = 0; !params.trial && x < score.excerpts.length; x++) {
                if (score.excerpts[x].partScore) {
                    centerNumbers(score.excerpts[x].partScore);
                }
            }
            state = conductorState(score, params);
        } catch (err) {
            score.endCmd(true);
            layOut(score);
            restoreSelection(score, saved);
            throw err;
        }
        score.endCmd(!!params.trial);
        layOut(score);
        restoreSelection(score, saved);
        return state;
    }

    // Bar numbers on one more staff (the piano). MuseScore shows its own
    // on several staves only along with all the system texts ("on system object
    // staves", Staff::shouldShowMeasureNumbers), so these are staff texts,
    // excluded from the parts.
    function conductorNumbers(score) {
        var out = [];
        for (var m = score.firstMeasure; m; m = m.nextMeasure) {
            for (var seg = m.firstSegment; seg; seg = seg.nextInMeasure) {
                for (var a = 0; a < seg.annotations.length; a++) {
                    if (isOwnNumber(seg.annotations[a])) {
                        out.push({ el: seg.annotations[a], tick: seg.tick, m: m });
                    }
                }
            }
        }
        return out;
    }

    // items: [{staff, tick, text}]
    function addStaffNumbers(score, items) {
        for (var i = 0; i < items.length; i++) {
            var el = root.newElement(root.Element.STAFF_TEXT);
            el.text = items[i].text;
            annotationCursor(score, items[i].staff, items[i].tick).add(el);
            el.excludeFromParts = true;
            el.placement = root.Placement.ABOVE;
            el.fontSize = score.style.value("measureNumberFontSize");
            el.fontStyle = score.style.value("measureNumberFontStyle");
            el.sizeSpatiumDependent = score.style.value("measureNumberFontSpatiumDependent");
        }
    }

    // Boxes of the visible chord symbols of the number's staff that it meets
    // sideways. One may reach into the next bar, or start before its own.
    function chordsOver(n, margin) {
        var box = pageBox(n.el);
        var out = [];
        var bars = [n.m.prevMeasure, n.m, n.m.nextMeasure];
        for (var i = 0; i < bars.length; i++) {
            // same system only: the others are on other pages
            if (!bars[i] || Math.abs(bars[i].pagePos.y - n.m.pagePos.y) > 0.01
                    || (i === 0 && bars[i].pagePos.x > n.m.pagePos.x) || (i === 2 && bars[i].pagePos.x < n.m.pagePos.x)) {
                continue;
            }
            for (var seg = bars[i].firstSegment; seg; seg = seg.nextInMeasure) {
                for (var a = 0; a < seg.annotations.length; a++) {
                    var el = seg.annotations[a];
                    if (el.type === root.Element.HARMONY && el.visible && el.staffIdx === n.el.staffIdx) {
                        var c = pageBox(el);
                        if (c.l < box.r + margin && c.r > box.l - margin) {
                            out.push(c);
                        }
                    }
                }
            }
        }
        return out;
    }

    // How much the chord symbols must rise to clear the number below them; 0: clear.
    function chordShortfall(n, gap) {
        var chords = chordsOver(n, 0.2);
        var top = pageBox(n.el).t;
        var out = 0;
        for (var i = 0; i < chords.length; i++) {
            out = Math.max(out, chords[i].b + gap - top);
        }
        return out;
    }

    // Top of the notes of the number's staff that it meets sideways, or null.
    function notesUnder(n) {
        var box = pageBox(n.el);
        var out = null;
        function rise(item) {
            if (item && item.visible) {
                var b = pageBox(item);
                if (b.l < box.r + 0.2 && b.r > box.l - 0.2) {
                    out = out === null ? b.t : Math.min(out, b.t);
                }
            }
        }
        for (var seg = n.m.firstSegment; seg; seg = seg.nextInMeasure) {
            for (var v = 0; v < 4; v++) {
                var el = seg.elementAt(n.el.staffIdx * 4 + v);
                if (!el || el.type === root.Element.BAR_LINE) {
                    continue;
                }
                if (el.type !== root.Element.CHORD) {
                    rise(el);  // clef, key, time signature, rest
                    continue;
                }
                for (var k = 0; k < el.notes.length; k++) {
                    rise(el.notes[k]);
                }
                for (var a = 0; a < el.articulations.length; a++) {
                    rise(el.articulations[a]);
                }
                rise(el.stem);
                rise(el.hook);
                rise(el.beam);
            }
        }
        return out;
    }

    // How far each number is from the left end of its bar in continuous view. A
    // bar that starts a page has no clef nor key there: an offset measured
    // in page view would put its number in the bar before.
    function offsetsInContinuousView(score, list) {
        return inView(score, 2, function () {  // LayoutMode.LINE
            layOut(score);
            return list.map(function (n) { return n.m.pagePos.x - (n.el.pagePos.x + n.el.bbox.x); });
        });
    }

    // At the left end of the bar in continuous view, so a little after the clef
    // and key at the start of a page, and never on or above a
    // chord symbol: autoplace stacks a staff text on top of one that it meets
    // sideways, so it is off for those numbers. They keep the usual height, and
    // the chord symbols of the main score rise by what is missing. Through
    // the style (minHarmonyDistance, styledef.cpp of 4.6.5 and 4.7.7): a height set
    // on a chord symbol would change the parts too.
    function placeStaffNumbers(score) {
        layOut(score);
        var list = conductorNumbers(score);
        var i;
        for (i = 0; i < list.length; i++) {
            var el = list[i].el;
            if (!el.autoplace) {  // placed for another staff size
                el.autoplace = true;
                el.offsetY = score.style.value("staffTextPosAbove").y;
            }
        }
        var offs = offsetsInContinuousView(score, list);
        for (i = 0; i < list.length; i++) {
            if (Math.abs(offs[i]) > 0.02) {
                list[i].el.offsetX = list[i].el.offsetX + offs[i];
            }
        }
        layOut(score);
        // Bars are not as wide in continuous view: a chord symbol may meet a number
        // in one view only.
        function near(n) { return chordsOver(n, 1).length > 0; }
        var onPage = list.map(near);
        var onLine = inView(score, 2, function () { layOut(score); return list.map(near); });
        var fixed = list.filter(function (n, k) { return onPage[k] || onLine[k]; });
        function shortfall() {
            return fixed.reduce(function (most, n) { return Math.max(most, chordShortfall(n, 0.2)); }, 0);
        }
        for (i = 0; i < fixed.length; i++) {
            fixed[i].el.autoplace = false;
            fixed[i].el.offsetY = score.style.value("staffTextPosAbove").y;
        }
        for (var round = 0; fixed.length && round < 5; round++) {
            layOut(score);
            for (i = 0; i < fixed.length; i++) {
                var notes = notesUnder(fixed[i]);
                var over = notes === null ? 0 : pageBox(fixed[i].el).b + 0.3 - notes;
                if (over > 0.02) {
                    fixed[i].el.offsetY = fixed[i].el.offsetY - over;
                }
            }
            layOut(score);
            var missing = Math.max(shortfall(), inView(score, 2, function () { layOut(score); return shortfall(); }));
            if (missing <= 0.02) {
                break;
            }
            score.style.setValue("minHarmonyDistance", Number(score.style.value("minHarmonyDistance")) + missing);
        }
        layOut(score);
    }

    function addTitlePage(score) {
        if (!score.firstMeasure.prev) {  // no title: an empty frame, for a blank page 1
            var target = null;
            for (var seg = score.firstMeasure.firstSegment; seg && !target; seg = seg.nextInMeasure) {
                var cr = seg.segmentType === root.Segment.ChordRest ? seg.elementAt(0) : null;
                target = cr && cr.type === root.Element.CHORD ? cr.notes[0] : cr;
            }
            if (!target || !score.selection.select(target, false)) {
                fail("write_failed", "Could not select the first bar to put a page before it");
            }
            root.cmd("insert-vbox");
            if (!score.firstMeasure.prev) {
                fail("write_failed", "MuseScore did not insert the first page's frame");
            }
            score.firstMeasure.prev.excludeFromParts = true;
        }
        var brk = root.newElement(root.Element.LAYOUT_BREAK);
        brk.layoutBreakType = root.LayoutBreak.PAGE;
        score.firstMeasure.prev.add(brk);
    }

    // The bar at this tick, or the multi-measure rest that shows it.
    function shownMeasureAt(part, tick) {
        for (var m = part.firstMeasureMM; m; m = m.nextMeasureMM) {
            if (tick >= m.tick.ticks && tick < m.tick.ticks + m.ticks.ticks) {
                return m;
            }
        }
        fail("write_failed", "No bar at tick " + tick);
    }

    function undoActionCode() {
        return (mscoreMajorVersion > 4 || (mscoreMajorVersion === 4 && mscoreMinorVersion >= 7))
            ? "action://notation/undo" : "undo";
    }

    function cmdUndo(params) {
        requireScore();
        root.cmd(undoActionCode());
        return { undone: true };
    }

    // Close the bridge window, keep the server (D5). While the window is
    // MuseScore's current page, notation actions such as "tie" are refused
    // (UiCtxDialogOpened, context/internal/uicontextresolver.cpp) until the
    // user clicks the score; an auto-started bridge has nobody to click.
    // PluginAPI::quit() emits closeRequested (api qmlpluginapi.cpp, 4.6.5
    // and 4.7.7). Deferred so the reply is sent first.
    function cmdCloseWindow(params) {
        Qt.callLater(function() { root.quit(); });
        return { closing: true };
    }

    function dispatch(command, params) {
        switch (command) {
        case "ping": return cmdPing(params);
        case "getScoreInfo": return cmdGetScoreInfo(params);
        case "getSelection": return cmdGetSelection(params);
        case "readPassage": return cmdReadPassage(params);
        case "writePassage": return cmdWritePassage(params);
        case "writeSection": return cmdWriteSection(params);
        case "writeChordSymbols": return cmdWriteChordSymbols(params);
        case "writeDynamics": return cmdWriteDynamics(params);
        case "writeText": return cmdWriteText(params);
        case "writeComments": return cmdWriteComments(params);
        case "addMeasures": return cmdAddMeasures(params);
        case "insertMeasures": return cmdInsertMeasures(params);
        case "applyStructure": return cmdApplyStructure(params);
        case "getPartLayout": return cmdGetPartLayout(params);
        case "pianoStaves": return cmdPianoStaves(params);
        case "getConductor": return inPageView(requireMainScore(), function (score) { return conductorState(score, params); });
        case "setConductor": return inPageView(requireMainScore(), function (score) { return cmdSetConductor(score, params); });
        case "rewriteRests": return cmdRewriteRests(params);
        case "setChordVisibility": return cmdSetChordVisibility(params);
        case "placeChordSymbols": return cmdPlaceChordSymbols(params);
        case "writeBarNumbers": return cmdWriteBarNumbers(params);
        case "setMeasureNumbers": return cmdSetMeasureNumbers(params);
        case "setTextsBelow": return cmdSetTextsBelow(params);
        case "setSectionTitles": return cmdSetSectionTitles(params);
        case "editStaffTexts": return cmdEditStaffTexts(params);
        case "writeFills": return cmdWriteFills(params);
        case "alignSections": return cmdAlignSections(params);
        case "commonTime": return cmdCommonTime(params);
        case "unifyNotation": return cmdUnifyNotation(params);
        case "getSpelling": return cmdGetSpelling(params);
        case "setSpelling": return cmdSetSpelling(params);
        case "getFonts": return cmdGetFonts(params);
        case "setFonts": return cmdSetFonts(params);
        case "hideSystemTexts": return cmdHideSystemTexts(params);
        case "setPartBreaks": return cmdSetPartBreaks(params);
        case "undo": return cmdUndo(params);
        case "closeWindow": return cmdCloseWindow(params);
        default:
            throw { code: "unknown_command", message: "Unknown command: " + command };
        }
    }

    // ── Shared secret (DECISIONS.md, D3) ────────────────────────────
    // The MCP server writes a random token to ~/.musescore-bridge/token;
    // every request must carry it. FileIO is registered for plugins as
    // `import FileIO 3.0` (src/framework/extensions/api/v1/extapiv1.cpp).

    FileIO { id: tokenFile }

    property string expectedToken: ""

    function loadToken() {
        tokenFile.source = tokenFile.homePath() + "/.musescore-bridge/token";
        if (!tokenFile.exists()) {
            return "";
        }
        return tokenFile.read().trim();
    }

    function tokenValid(token) {
        if (!token) {
            return false;
        }
        if (expectedToken && token === expectedToken) {
            return true;
        }
        // First request, or the file was recreated: read it again.
        expectedToken = loadToken();
        return expectedToken !== "" && token === expectedToken;
    }

    function handleMessage(clientId, text) {
        var request;
        try {
            request = JSON.parse(text);
        } catch (e) {
            if (debug) {
                addLog("<- #" + clientId + " " + clip(text));
            }
            return { id: null, error: { code: "invalid_json", message: "Invalid JSON: " + e.message } };
        }

        var id = (request.id === undefined) ? null : request.id;
        var token = request.token;
        delete request.token;  // never show the secret in the log
        if (debug) {
            addLog("<- #" + clientId + " " + clip(JSON.stringify(request)));
        }
        if (!tokenValid(token)) {
            addLog("rejected request #" + id + ": missing or wrong token");
            return { id: id, error: { code: "unauthorized",
                     message: "Missing or wrong token. The MCP server writes it to ~/.musescore-bridge/token "
                              + "on startup; restart the MCP server if the file is missing." } };
        }
        if (!request.command) {
            return { id: id, error: { code: "bad_request", message: "Missing 'command' field" } };
        }

        try {
            return { id: id, result: dispatch(request.command, request.params || {}) };
        } catch (e) {
            if (e && e.code) {
                return { id: id, error: { code: e.code, message: e.message } };
            }
            return { id: id, error: { code: "plugin_exception", message: (e && e.message) || String(e) } };
        }
    }

    // ── Server ──────────────────────────────────────────────────────

    function startServer() {
        if (!hasWebSocketApi()) {
            statusText = "ERROR: this MuseScore build has no plugin WebSocket API "
                + "(api.websocketserver is undefined).\n"
                + "MuseScore " + museScoreVersion() + " detected; this plugin targets 4.6.x and 4.7.x.";
            statusColor = "#b00020";
            addLog(statusText);
            return;
        }

        api.websocketserver.listen(serverPort, function(clientId) {
            addLog("client #" + clientId + " connected");
            api.websocketserver.onMessage(clientId, function(text) {
                root.requestCount++;
                root.lastRequest = Qt.formatTime(new Date(), "hh:mm:ss");
                var reply = JSON.stringify(handleMessage(clientId, text));
                if (debug) {
                    addLog("-> #" + clientId + " " + clip(reply));
                }
                api.websocketserver.send(clientId, reply);
            });
        });

        // Supported: 4.6 and 4.7 (D18). Other versions only get a warning.
        var versionNote = (mscoreMajorVersion === 4 && (mscoreMinorVersion === 6 || mscoreMinorVersion === 7))
            ? ""
            : " - untested version, target 4.6.x / 4.7.x";
        statusText = "Bridge listening on :" + serverPort + "  (MuseScore " + museScoreVersion() + ")" + versionNote;
        statusColor = versionNote ? "#a05a00" : "#1b5e20";
        // Started before any score was opened: MuseScore then refuses some
        // notation commands (Concert Pitch, note input) in this session
        // (found in M1 testing, DECISIONS.md D10).
        if (!root.curScore) {
            statusText = "Started with no score open: MuseScore may refuse Concert Pitch, note input... "
                + "Restart MuseScore, open the score, then start the bridge.";
            statusColor = "#a05a00";
        }
        addLog(statusText);
        addLog("Tips: keep this window open; click the score before using shortcuts. "
               + "MuseScore does not report bind errors: if the server can't connect, check the port is free.");
    }

    onRun: startServer()

    // ── Window ──────────────────────────────────────────────────────
    // A one-line status strip (dot, state, request count, last request).
    // The message log is below it, visible when the window is enlarged.

    Rectangle {
        anchors.fill: parent
        color: "#ffffff"

        Rectangle {
            id: dot
            width: 12; height: 12; radius: 6
            color: root.statusColor
            anchors { left: parent.left; leftMargin: 10; top: parent.top; topMargin: 10 }
        }

        Text {
            id: status
            anchors { left: dot.right; leftMargin: 8; right: parent.right; rightMargin: 10; top: parent.top; topMargin: 6 }
            text: root.statusText
            color: root.statusColor
            elide: Text.ElideRight
            maximumLineCount: 1
            font.pixelSize: 12
        }

        Text {
            id: activity
            anchors { left: status.left; right: parent.right; rightMargin: 10; top: status.bottom; topMargin: 2 }
            text: root.requestCount + " request(s), last at " + root.lastRequest
            color: "#666666"
            font.pixelSize: 11
        }

        Rectangle {
            anchors { top: activity.bottom; bottom: parent.bottom; left: parent.left; right: parent.right; margins: 8 }
            visible: height > 20
            color: "#f4f4f4"
            border.color: "#dddddd"
            clip: true

            ListView {
                id: logView
                anchors.fill: parent
                anchors.margins: 4
                model: logModel
                delegate: Text {
                    width: logView.width
                    text: model.text
                    font.family: "Consolas"
                    font.pixelSize: 11
                    wrapMode: Text.WrapAnywhere
                }
                onCountChanged: positionViewAtEnd()
            }
        }
    }
}
