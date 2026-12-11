"""Fixture for the part layout check (M18): 24 bars, sections A B C.

Bb trumpet: rests 1-8 (bar 3 as two half rests), notes, rests 17-24 with
chord symbols. Trombone: rests, "Tb chorus" in slashes 9-16, rests. Guitar:
slashes with chord symbols, rests with chord symbols 9-16, slashes.
Writes MusicXML; m18_parts.mscz is that file converted by MuseScore 4.7.7
(AppImage -o m18_parts.mscz m18_parts.musicxml), because chord symbols just
imported from MusicXML have no text plugins can read. The parts are
created by tests/live/harness.py (--parts).
    python tests/fixtures/make_m18_parts.py out.musicxml
"""
import sys
def rest(n,voice=1): # whole measure
    return f'<note><rest measure="yes"/><duration>4</duration><voice>{voice}</voice></note>'
def split(): return '<note><rest/><duration>2</duration><voice>1</voice><type>half</type></note>'*2
def whole(p='G',o=4): return f'<note><pitch><step>{p}</step><octave>{o}</octave></pitch><duration>4</duration><voice>1</voice><type>whole</type></note>'
def slash(): return '<note><pitch><step>B</step><octave>4</octave></pitch><duration>1</duration><voice>1</voice><type>quarter</type><notehead>slash</notehead></note>'*4
def harm(r='C',k='major-seventh'): return f'<harmony><root><root-step>{r}</root-step></root><kind>{k}</kind></harmony>'
def words(t): return f'<direction placement="above"><direction-type><words>{t}</words></direction-type></direction>'
def reh(t): return f'<direction placement="above"><direction-type><rehearsal>{t}</rehearsal></direction-type></direction>'
def part(i):
    out=[]
    for n in range(1,25):
        x=''
        if n==1: x+='<attributes><divisions>1</divisions><key><fifths>0</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef>'+('<transpose><diatonic>-1</diatonic><chromatic>-2</chromatic></transpose>' if i==1 else '')+'</attributes>'
        if i==1 and n in(1,9,17): x+=reh('ABC'[(n-1)//8])
        if i==1:   # trumpet: 1-8 rests, 3 split; 9-16 notes; 17-24 rests with chords
            if n>=17: x+=harm('DG'[n%2])  # written pitch
            x+= split() if n==3 else whole() if 9<=n<=16 else rest(n)
        elif i==2: # trombone: rests with voice-2 leftover at 5; chorus slashes 9-16
            if n==9: x+=words('Tb chorus')
            if 9<=n<=16: x+=harm('CF'[n%2])+slash()
            elif n==5: x+=rest(n)+'<backup><duration>4</duration></backup>'+rest(n,2)
            else: x+=rest(n)
        else:      # guitar: chords everywhere; slashes 1-8, rests 9-16, slashes 17-24
            x+=harm('CF'[n%2])
            x+= rest(n) if 9<=n<=16 else slash()
        if n in(8,16): x+='<barline location="right"><bar-style>light-light</bar-style></barline>'
        out.append(f'<measure number="{n}">{x}</measure>')
    return f'<part id="P{i}">{"".join(out)}</part>'
names=['Trumpet','Trombone','Guitar']
open(sys.argv[1],'w').write('<?xml version="1.0" encoding="UTF-8"?><score-partwise version="4.0"><work><work-title>M18 parts</work-title></work><part-list>'+''.join(f'<score-part id="P{i+1}"><part-name>{n}</part-name></score-part>' for i,n in enumerate(names))+'</part-list>'+''.join(part(i+1) for i in range(3))+'</score-partwise>')
