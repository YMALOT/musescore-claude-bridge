# Sample prompts

*English · [Français](sample-prompts.fr.md)*

Things you can type to Claude, with what to put in them so that it works the
first time. Talk naturally: Claude turns your words into tool calls. All
pitches are concert pitch, spelled (`Bb4`, `F#3`). Every request that changes
the score is one undo step (Ctrl+Z in MuseScore, or "undo that").

Before anything else: open the score in MuseScore, start **Plugins →
MuseScore Bridge**, and click the score.

## Lay out the form

Lay out the form **at the start of an arrangement, before writing any notes**.
In one step, Claude:

- gives the score the right number of bars;
- puts a double barline after each section and a final barline at the end;
- writes the rehearsal marks;
- writes the repeats, endings and jumps.

What to say:

- **Every section, in order, with its number of bars.** Name a section to get
  that name in its rehearsal mark ("Intro", "Solos"). Leave it unnamed to get
  A, B, C...
  > *"Lay out the form: Intro 8, A 8, A 8, B 8, A 8, Solos 32, Shout 16,
  > Coda 4."*

- **Count every written bar, endings included.** An 8-bar A with a one-bar
  first ending and a one-bar second ending is written as 9 bars.
  > *"Intro 4. Then A, 8 bars, repeated, with a one-bar 1st and 2nd ending
  > (9 written bars). Then B 8 and A 8."*

- **Repeats several times**: say how many times the section is played.
  > *"Solos: 16 bars, played 3 times."*

- **Endings longer than a bar**, or several passes on one ending:
  > *"A: 8 bars with a 2-bar 1st ending for passes 1 and 2, and a 2-bar
  > 3rd ending."*

- **Signs and jumps**: say where the segno, the coda, the "To Coda" and the
  jump go. The segno and the coda go on a section's first bar, the jump on
  its last bar. The "To Coda" goes on the last bar unless you give a bar
  inside the section. A jump needs its signs, or Claude asks for them.
  > *"Intro 4. A 8 with the segno, the To Coda on its 6th bar. B 8, ending
  > with D.S. al Coda. Coda 4."*
  >
  > *"A 16, Fine at its end. B 8 with D.C. al Fine."*

- **An existing score**: Claude adds empty bars at the end, or removes empty
  bars from the end. It never deletes bars that hold notes or text: it
  refuses and changes nothing. Its rehearsal marks are replaced by the new
  ones. To keep them, say so:
  > *"Fit the score to this form, but keep my rehearsal marks: ..."*

  With repeats or signs in the request, every repeat, ending and jump already
  in the score is replaced. MuseScore 4.6 refuses to replace existing
  repeats: remove them by hand first, or use 4.7.

- **A pickup bar** (bar 0) is left alone. The first section starts at bar 1.

Claude answers with each section's bars ("A: 5-13, B: 14-21"), read back from
the score. Use those numbers in later requests. When the parts are prepared
later, the section names move beside boxed letters (A, B, C).

## Arrange

> *"Harmonize the lead trumpet in bars 17-24 for the four trumpets, four-way
> close, drop 2 on the long notes."*
>
> *"Voice the melody of the alto 1 in bars 33-40 for the five saxes, bari
> doubling the lead an octave down."*
>
> *"Same passage, but in spreads for the whole band, trumpets on top."*
>
> *"Harmonize the selection."* (select the passage in MuseScore first)

Before writing, Claude:

1. reads the chords and the other staves;
2. proposes the voicings;
3. checks them against each instrument's range, the low-interval limits,
   voice crossings and line writing.

It then writes every staff as one undo step. The dynamics, articulations
and slurs of the lead are copied to each voice, and you get a report bar by
bar. Name a technique ("drop 2", "quartal", "So What", "constant
structures", "unison") or let Claude choose. The
[arranging rules](arranging-rules.md) list the techniques.

> *"Copy the alto 1 to the bari an octave lower, bars 33-40."*
>
> *"Put the same dynamics as the lead on the other trumpets, bars 17-24."*
>
> *"Write Cup mute on the trumpets at bar 25 and Open at bar 41."*
>
> *"Write the chord symbols Dm9 | G13 | Cmaj9 | A7(b9) in bars 9-12 on the
> piano."*

## Check

> *"Proofread the saxes in letter B."* Likely mistakes show up as red
> comments under the notes.
>
> *"Remove the comments."* (do this before printing)
>
> *"Who plays where in the second chorus?"*
>
> *"Read me the bass line in bars 49-56."*

## Get the parts ready

First open the parts in MuseScore (**Parts → Open all**) and click the main
score's tab.

> *"Prepare for individual export."*

The first time, Claude shows the style it will apply, both for the parts
and for the conductor's score, and asks if you want to change it:

- the fonts;
- the chord-symbol spelling;
- how often measure numbers appear;
- the optional steps (fills, mutes announced on rests, texts below the
  staff...);
- the conductor's paper, bars per page and which staves show chord symbols.

Your answers are saved in `~/.musescore-bridge/preferences.yaml` and used
for every later score without asking again. Type `/setup` to change them.

Smaller requests:

> *"Can I export the parts?"* (checks only, changes nothing)
>
> *"Prepare the conductor's score on A4."*
>
> *"Lay out the trumpet 2 part again."*
>
> *"Put the texts below the staff in the bass part."*

## Preferences

> *"/setup"* (fonts, chord symbols, measure numbers, steps to skip, the
> conductor's score, your style)
>
> *"Use standard chord symbols (Cm7, Cmaj7)."*
>
> *"Don't announce the mutes on the rests any more."*
>
> *"I play latin jazz."* (used when Claude voices a passage)
