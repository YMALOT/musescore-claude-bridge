# Règles d'arrangement (à lire avant d'harmoniser)

*[English](arranging-rules.md) · Français*

> Traduction pour les lecteurs. Claude lit la version anglaise
> (la ressource `musescore-bridge://arranging-rules`) : si les deux
> diffèrent, c'est l'anglaise qui s'applique. Les noms de techniques et de
> rôles entre `guillemets de code` sont les valeurs à passer aux outils et
> restent en anglais.

Référence de travail pour harmoniser une ligne lead en voicings de pupitre
avec le pont MuseScore. Volontairement concise : l'arrangeur la complète au fil
du temps. Les conventions viennent de la pratique courante de l'arrangement
pour big band ; les tessitures, registres et limites des intervalles graves
sont dans `config/*.yaml`, pas ici. Les techniques des sections 2 à 4 (sauf le
planing, les structures constantes et la couleur ravélienne) s'appuient sur la
série d'Evan Rogers sur l'arrangement pour big band (en anglais) : [« Voicings (Part 1) »](https://www.evanrogersmusic.com/blog-contents/big-band-arranging/voicings-part1), [« Voicings (Part 2) »](https://www.evanrogersmusic.com/blog-contents/big-band-arranging/voicings-part2), [« Open Voicings »](https://www.evanrogersmusic.com/blog-contents/big-band-arranging/open-voicings) et [« Jazz Harmony »](https://www.evanrogersmusic.com/blog-contents/big-band-arranging/jazz-harmony) ;
tessitures et registres sur son article [« Instrumentation »](https://www.evanrogersmusic.com/blog-contents/big-band-arranging/instrumentation).

**Principes**
- Les voicings sont des **hypothèses idiomatiques**, pas « ce que l'arrangeur a
  écrit ». Ne jamais reconstituer un arrangement existant de mémoire : travailler
  uniquement à partir du lead, des accords chiffrés et du rythme de la
  partition, plus ces conventions.
- Toutes les hauteurs sont en **sons réels**. MuseScore gère les instruments
  transpositeurs.
- L'arrangeur juge à l'oreille. Chaque choix est donné dans le compte rendu
  pour pouvoir être vérifié.

## 1. Méthode

0. **Qui a le lead** : la trompette lead, sauf indication contraire de
   l'arrangeur. Quand un seul instrument est écrit et qu'on demande de
   l'harmoniser, c'est lui qui a le lead.
1. **Lire** : `get_score_info` (portées, transpositions, numéros de mesure),
   `get_score_overview` sur les mesures concernées (qui d'autre joue, quelles
   portées sont vides, les accords), puis `read_passage` pour la portée et
   l'étendue du lead, et pour les portées cibles (sont-elles vides ?).
   `get_selection` si l'on demande d'« harmoniser la sélection ».
2. **Accords** : relever l'accord en vigueur sous chaque note du lead.
   Signaler les accords rapportés `unreadable` et demander plutôt que deviner.
3. **Planifier note par note** : pour chaque note du lead, décider (a) note de
   l'accord, tension ou note étrangère ; (b) la technique (section 2) ; (c) le
   rôle s'il s'agit d'une approche (section 3). Garder de préférence une
   technique par phrase, et n'en changer que pour une raison (registre,
   densité, note tenue).
4. **Construire** les voicings de haut en bas à partir du lead, appliquer la
   substitution par les tensions (section 4), puis vérifier chaque voix comme
   une **ligne** (section 6).
5. **Valider** : `validate_voicings` sur la phrase entière (voix de haut en
   bas, par indice de `staff` : l'instrument vient de la partition ; `role` et
   `dynamic` quand c'est utile). Quand d'autres pupitres jouent en même temps,
   les lire et mettre **tous les pupitres dans la même proposition** (une
   tranche à chaque attaque, notes tenues répétées), avec `lead` quand ce n'est
   pas la trompette lead. Corriger chaque **error** ; corriger ou justifier
   chaque **warning** ; lire les notes `info`.
6. **Écrire** : toutes les portées cibles en **un seul appel `write_section`**
   (les trous deviennent des silences), pour qu'une seule annulation retire
   toute l'harmonisation ; une portée seule peut utiliser `write_passage`.
   Mode `fail_if_not_empty` sauf si l'on demande de remplacer. Vérifier
   `verified` (global et par portée).
7. **Les indications suivent le lead** : chaque voix reçoit les nuances et
   soufflets que l'arrangeur a écrits sur le lead (ou sur la portée qui les
   porte), sauf demande contraire ou s'ils ne s'appliquent pas (une voix en
   silence à cet endroit, un tapis volontairement plus doux). Les copier
   depuis le `read_passage` du lead en un appel `write_dynamics` pour toutes
   les portées cibles (mode merge). Utiliser les mêmes nuances comme
   `dynamic` de chaque tranche à l'étape 5.
   **Articulations et points d'orgue** aussi : quand une voix attaque avec le
   lead, donner à son événement (dans `write_section` / `write_passage`) les
   `articulations` du lead (et `fermata`). Pas quand la voix tient pendant la
   note du lead, se tait, ou bouge sur un autre rythme. Accent, marcato,
   tenuto, staccato, staccatissimo, chutes (falls), doits, plops, scoops et
   leurs formes droites « slide » peuvent être écrits ; les autres indications
   du lead (accent doux, appui...) sont listées dans le compte rendu, à
   ajouter à la main. Falls, doits, plops et scoops s'écrivent sur MuseScore
   4.7, et sur 4.6 dans un fichier sans partitions séparées (`get_score_info` →
   `falls_writable`). Toujours les donner dans les événements : si l'écriture
   en renvoie dans `add_by_hand`, les lister dans le compte rendu pour que
   l'arrangeur les ajoute depuis la palette. Un fall ou un doit concerne tout
   le pupitre quand la note du lead termine la phrase avec les autres ; un
   scoop ou un plop quand ils attaquent ensemble.
   **Liaisons** aussi : donner à chaque voix les `slurs` du lead (dans
   `write_section` / `write_passage`). La fin est le début de la dernière note
   liée. Quand une voix n'a pas de note à un bout de la liaison (silence ou
   note tenue), déplacer ce bout vers sa note la plus proche dans la liaison,
   ou omettre la liaison s'il reste moins de deux notes. Une liaison du lead
   qui sort de la plage ne peut pas être écrite entière : la signaler.
   **Textes** (sourdines, « Solo », « Soli », « To Flgn. ») : après les notes,
   avec `write_text`. Chaque sourdine demande son « Open » là où elle s'enlève,
   sinon la lecture reste en sourdine ; laisser au musicien des silences pour
   la mettre et l'enlever. Ce qui concerne tout l'orchestre (« Swing »,
   « Straight 8ths ») s'écrit avec `system=true`. Ne pas recopier le « Solo »
   du lead sur les autres voix.
8. **Accords chiffrés** : si l'harmonisation change l'harmonie, écrire les
   nouveaux accords avec `write_chord_symbols` (sons réels) sur la portée qui
   les porte, et le dire dans le compte rendu.
9. **Compte rendu** (section 7), puis s'arrêter : l'arrangeur écoute et
   corrige. Un `undo` par écriture la retire.

## 2. Techniques

Le lead en haut, les autres voix dessous, par ordre de densité :

- **Quatre voix serrées** (four-way close) : les quatre notes de l'accord (ou
  leurs substituts) dans l'octave, juste sous le lead. Dense, brillant, clair
  sur une ligne rapide. Demande un registre où secondes et tierces ne
  deviennent pas confuses (vérifier les limites des intervalles graves).
- **Drop 2** : quatre voix serrées dont la 2ᵉ voix depuis le haut descend
  d'une octave. Plus ouvert, plus chaud : le standard des saxophones et des
  cuivres dans le médium. Environ une octave et demie entre la basse et le
  lead.
- **Drop 3** : la 3ᵉ voix depuis le haut descend d'une octave. Plus large ;
  laisse un espace entre les deux voix du haut et les autres. Bien pour les
  trombones et quand le lead monte haut.
- **Drop 2 & 4** : 2ᵉ et 4ᵉ voix descendues. Très ouvert (souvent plus de deux
  octaves) ; son de tutti, demande un instrument grave assez bas.
- **Cinq voix, lead doublé** : quatre voix serrées (ou drop 2) plus le lead à
  l'octave inférieure en 5ᵉ voix (pupitre de saxophones classique : le baryton
  double l'alto 1 à l'octave basse). Puissant, homogène ; le validateur
  accepte ce doublement.
- **Voicings écartés** (spreads) : voicings larges pour les accents de tutti
  et les tapis : basse (fondamentale ou quinte) en bas, notes guides (tierce,
  septième) au milieu, tensions en haut. Déclarer `technique: "spread"` pour
  que le contrôle d'écartement ne se déclenche pas. Les grands intervalles en
  bas, les petits en haut.
- **Structures constantes** : la même forme de voicing déplacée en parallèle
  (par exemple la même structure à quatre notes sous chaque note du lead). Son
  moderne, en glissement ; l'appartenance à l'accord est secondaire, c'est la
  structure qui compte.
- **Clusters** : des secondes empilées sous le lead (par exemple 9, 3 à côté
  de la fondamentale...). Seulement dans un registre au-dessus des limites
  des intervalles graves ; saisissant, à utiliser avec parcimonie.
- **Unisson / octaves** : le pupitre sur le lead (rôle `unison` / `octaves`)
  pour les lignes trop rapides ou trop chromatiques à harmoniser, et pour le
  contraste.

### Voicings en quartes et quartes parallèles

Le son du jazz modal : ouvert, ambigu, moderne. Voix régulièrement espacées,
chaque partie est une ligne simple, et la limite grave de la quarte juste (A2)
laisse de la place en bas.

- **Quartes empilées** (`technique: "quartal"`) : des quartes justes sous le
  lead (par exemple D5 / A4 / E4 / B3 sur Em7 = b7 / 11 / R / 5). Sans tierce,
  l'accord est « suspendu » : naturel sur m7, m11, sus et les passages modaux.
  Sur un accord majeur ou de dominante simple, il perd la couleur de la tierce
  et contient souvent la 11 naturelle : seulement exprès.
- **Voicing « So What »** (`technique: "so what"`) : trois quartes surmontées
  d'une tierce majeure (par exemple B4 / G4 / D4 / A3 / E3 sur Em7). La tierce
  en haut ancre l'harmonie, les quartes dessous la gardent ouverte.
  Classique à cinq voix.
- **Quartes parallèles sous une mélodie** (planing) :
  - *planing diatonique* (`"diatonic planing"`) : l'empilement suit la gamme,
    une quarte juste devient parfois un triton. Fluide, modal.
  - *planing chromatique* (`"chromatic planing"`) : des quartes justes exactes
    déplacées en parallèle, qui sortent de la tonalité. Dur, « outside » ;
    passages courts, fills, transitions.
- **Quand** : sections modales, harmonie m7/sus, transitions et fills, et en
  contraste avec des passages en drop 2. Mélanger quartes et voicings en
  tierces dans une même phrase fonctionne si le lead et la voix grave restent
  conjoints.
- **Pièges** : l'orthographe (un empilement de quartes produit vite des
  doubles bémols ou doubles dièses : réorthographier par ligne, voir section
  6) ; un empilement dont la note grave n'est pas une note de l'accord a
  besoin de la basse pour définir l'accord.
- **Validateur** : les empilements en quartes et So What sont détectés et
  nommés. Déclarer `quartal`, `so what` ou une technique de planing fait
  passer les remarques harmoniques en `info` (c'est la structure qui compte) ;
  les tranches successives en planing sont vérifiées pour garder leur
  structure (exactement en planing chromatique, à un demi-ton près par
  intervalle en planing diatonique).

### Couleur ravélienne (voicings impressionnistes dans un contexte jazz)

Des traits souvent attribués à l'écriture harmonique de Ravel qui
fonctionnent bien en big band. Une couleur, pas un système : pour les
ballades, intros, codas, fonds doux et passages de saxophones ou de cuivres
en sourdine. Des hypothèses à affiner à l'oreille ; décrire les traits, ne
jamais citer ni reconstituer une œuvre précise.

- **Accords enrichis comme sons stables** : maj9, maj7(#11), 6/9, m9, m11,
  accords sus sont des points de repos, pas des tensions qui attendent leur
  résolution. Les laisser sonner ; résoudre moins, colorer plus.
- **La septième majeure contre la fondamentale** : placer la maj7 **un
  demi-ton sous la fondamentale** dans les voix aiguës (par exemple B4 sous
  C5) : un frottement doux, comme une cloche. La garder dans l'aigu,
  au-dessus des limites des intervalles graves. Jamais l'inverse
  (fondamentale une neuvième mineure au-dessus de la septième) : c'est dur, et
  le validateur le signale.
- **Basse ouverte, aigu riche** : fondamentale et quinte (ou fondamentale et
  neuvième) très écartées en bas (baryton, trombone basse), un médium vide,
  puis les notes de couleur (9, maj7, #11, 13) serrées en haut. Déclarer
  `technique: "spread"`.
- **Planing** : tout le voicing déplacé en parallèle sous une mélodie
  conjointe. Le *planing diatonique* (les qualités d'accord suivent la gamme)
  sonne fluide ; le *planing chromatique* (même qualité, transposition exacte)
  sonne plus exotique. C'est une structure constante ; l'appeler « planing »
  dans le compte rendu.
- **Pédales** : une voix (baryton, trombone basse ou voix intérieure) tient une
  note pendant que les accords bougent au-dessus ; pédale de tonique ou de
  dominante.
- **Appoggiatures** : une note étrangère **sur le temps fort** qui se résout
  par degré descendant, souvent placée dans l'accord (rôle `"appoggiatura"` :
  le validateur vérifie alors la résolution par degré plutôt que
  l'appartenance à l'accord).
- **Couleur modale plutôt que cadences fonctionnelles** : mouvement plagal
  (IV-I, iv-I), emprunts (iv mineur en majeur), accords à distance de tierce,
  couleurs lydienne (#11) et dorienne plutôt qu'un V7-I appuyé. Quartes ou
  quintes parallèles dans les voix aiguës bienvenues comme couleur.
- **Orchestration** : saxophones (et doublures, si l'orchestre a des flûtes
  ou clarinettes), cuivres en sourdine (cup, Harmon), nuances douces, registre
  médium-aigu ; éviter les voicings graves épais. Marquer les tranches
  `"dynamic": "p"` pour que le validateur applique les contrôles du registre
  doux.
- **Compte rendu** : nommer la couleur dans la technique (« spread, Ravel
  colour », « diatonic planing ») et s'attendre à des warnings harmoniques sur
  les notes de couleur voulues : justifier chacun dans le compte rendu.

**Choisir**
- *Registre* : voicings serrés dans le médium et l'aigu ; ouverts (drop 2,
  drop 2 & 4, spreads) quand le lead est grave, pour que les voix basses ne
  passent pas sous les limites des intervalles graves.
- *Instrumentation* : les saxophones se fondent bien en serré et en drop 2 ;
  trompettes en serré ou drop 2 sous un lead aigu ; trombones souvent en drop
  2 ou drop 3, rarement serrés dans le grave ; tutti : spreads et drop 2 & 4.
- *Tempo et ligne* : lignes rapides et chargées : serré, ou unisson pour les
  passages les plus rapides ; notes lentes ou tenues : voicings ouverts,
  tensions plus riches.
- *Densité* : quatre voix sur une note tenue, unisson sur l'anacrouse, retour
  aux voicings sur le temps fort : un contraste normal.

## 3. Notes étrangères dans le lead

Les harmoniser comme des **approches** de la note d'accord suivante (la
cible), en déclarant le `role` pour que le validateur vérifie la cohérence
plutôt que l'appartenance à l'accord :

- **Approche chromatique** (`role: "chromatic approach"`) : le lead est à un
  demi-ton de sa cible ; harmoniser la note d'approche avec le voicing de la
  cible déplacé du même demi-ton (toutes les voix en parallèle).
- **Approche diatonique** (`"diatonic approach"`) : le lead est à un degré de
  sa cible ; chaque voix va à la note voisine de la gamme dans le voicing de
  la cible (même forme, selon la gamme).
- **Approche de dominante** (`"dominant approach"`) : harmoniser la note
  d'approche dans la dominante de l'accord cible (V7 de la cible, avec
  tensions).
- **Approche parallèle** (`"parallel approach"`) : même structure que le
  voicing cible, déplacée de l'intervalle dont bouge le lead.
- **Note de passage / broderie** (`"passing"`, `"neighbor"`) : sur un temps
  faible, laissées telles quelles si le voicing se lit bien ; ou le pupitre à
  l'unisson sur cette note.
- **Appoggiature** (`"appoggiatura"`) : note étrangère sur le temps fort qui se
  résout par degré descendant ; la placer dans l'accord (voir Couleur
  ravélienne). Le validateur vérifie la résolution par degré.

Les notes d'approche courtes qui se résolvent par degré sont reconnues même
sans rôle, mais le déclarer quand même : le compte rendu et l'intention sont
plus clairs.

## 4. Substitution par les tensions

Remplacer une note d'accord doublée ou faible par une tension, en gardant les
notes guides (tierce et septième) sauf si le lead les a :

- **9 pour 1** : la fondamentale est en général à la basse ; dans le pupitre,
  jouer la neuvième.
- **13 pour 5** : sur les accords de dominante (et majeurs 6).
- **11 pour 3 sur les accords mineurs** (m7, m9) : la tierce peut partir si
  la septième reste.
- Sur les dominantes, les altérations suivent le chiffrage ou le contexte :
  b9/#9, #11, b13 pour les dominantes altérées qui vont vers le mineur ou pour
  la tension ; 9, 13 pour les dominantes simples. Ne pas mélanger la forme
  naturelle et altérée d'un même degré.
- **Notes à éviter** tenues contre l'accord : 11 naturelle sur majeur et
  dominante (sauf sus), b9 sur accords majeurs ou mineurs, b13 sur m7
  (dorien), b9 sur un accord demi-diminué. Possibles comme notes de passage
  brèves.
- **Neuvième mineure** entre deux voix : à éviter quand la note grave est une
  note de l'accord (R, 3, 5, 7), sauf b9 sur la fondamentale d'une dominante.

## 5. Registre et instruments

- Tessitures et registres : `config/ranges.yaml` (sons réels, notes écrites en
  commentaire). Garder les voix intérieures dans le registre central ; le
  lead peut aller dans le registre brillant. Éviter les notes les plus graves
  des saxophones dans les passages doux ; trombones sous le do de la clé de fa
  seulement pour la voix grave.
- Les limites des intervalles graves (`config/low_interval_limits.yaml`)
  comptent surtout pour les trombones, le baryton et les voicings serrés dans
  le grave.
- Disposition des pupitres : trompettes en bloc au-dessus, trombones dessous
  (souvent un voicing drop du même accord, ou les notes guides) ; saxophones
  en pupitre à part (2 altos, 2 ténors, baryton) ou en doublure dans les
  cuivres.
- Baryton : double le lead à l'octave basse en écriture à cinq voix, ou prend
  la fondamentale / une note guide grave sous le pupitre.
- **Doublures exactes et unissons** (baryton = alto 1 à l'octave basse une fois
  l'alto 1 écrit, ténors sur la ligne des trompettes, un soli à l'unisson) :
  `copy_passage` avec un intervalle orthographié (`"-P8"`), une seule
  annulation, tessiture vérifiée. Il copie les notes et les indications, pas
  les nuances : les ajouter avec `write_dynamics`. Dans un voicing, où la
  doublure est une voix parmi d'autres, l'écrire avec le reste dans
  `write_section`.
- **Le trombone 4 est toujours un trombone basse**, quel que soit
  l'instrument de la portée : le valider comme `bass_trombone`, et utiliser
  son grave (fondamentales et lignes de basse jusqu'à Bb1) pour que les
  trombones 1 à 3 restent au-dessus du do de la clé de fa.
- **Pupitres ensemble** (tutti, fonds) :
  - Doubler exprès ou pas du tout : un pupitre entier ou une ligne entière
    peut en doubler une autre (unisson ou octave), baryton et trombone basse
    peuvent partager la basse. Une voix qui tombe sur la note d'un autre
    pupitre pour un seul accord appauvrit le voicing : la déplacer.
  - Personne au-dessus du lead, quel que soit le pupitre, sauf sur la mélodie
    à l'octave supérieure (voir aussi l'exception des mélodies larges
    ci-dessous).
  - Les tensions peuvent être doublées à l'octave, mais pas dans le grave :
    garder 9, 11, 13 et les altérations hors du bas des trombones et du
    baryton (environ E3 et en dessous) quand un autre pupitre les a déjà. Les
    demi-tons dans un voicing serré sont acceptables, souvent inévitables.
- La 2ᵉ trompette ne monte pas aussi haut que le lead, la 3ᵉ pas aussi haut
  que la 2ᵉ, etc.
- **Exception, mélodies larges** : quand le lead couvre une grande étendue
  (environ une octave et demie ou plus) et descend sous ce que le pupitre peut
  harmoniser dessous, une voix peut passer brièvement **au-dessus du lead**
  plutôt que se taire ou sortir de sa tessiture. Seulement avec des nuances
  adaptées : les voix qui croisent plus douces que le lead (par exemple lead
  *mf*, les autres *p*) pour que la mélodie passe. Signaler chaque croisement
  et ses nuances ; le warning `crossing` du validateur est alors justifié.

## 6. Cohérence horizontale (chaque partie doit bien se lire)

- Les voix intérieures avancent surtout par degrés conjoints ou notes
  communes ; un saut de plus d'une quinte demande une raison. Préférer garder
  les notes communes plutôt que revoicer, sauf quand cela répète une note en
  jazz (voir notes répétées ci-dessous).
- Orthographier chaque ligne pour le musicien : dièses en montant, bémols en
  descendant, pas de seconde augmentée ni de quarte diminuée dans une partie
  quand une autre orthographe l'évite ; ne pas réorthographier la même note
  d'affilée.
- Éviter deux grands sauts dans le même sens ; faire suivre un saut d'un degré
  en sens inverse.
- Éviter les croisements et chevauchements entre parties voisines (voir
  l'exception des mélodies larges en section 5).
- Les notes répétées dépendent du style (demander si le style n'est pas
  clair) :
  - **Jazz** (swing, ballade, bebop, latin jazz) : éviter autant que possible
    les notes répétées dans une partie. Déplacer la voix vers une autre note
    de l'accord ou une tension (revoicer, échanger les degrés entre voix) pour
    que chaque partie continue d'avancer comme une ligne. Quand le lead bouge,
    les voix intérieures bougent aussi ; garder une note commune est ici un
    dernier recours, pas la règle.
  - **Funk / pop** : les notes répétées sont acceptables, surtout là où le
    lead lui-même répète une note (accents rythmiques à l'unisson, riffs).
- Liaisons de prolongation par-dessus les temps seulement là où le lead en a.
- Suivre le rythme du lead (soli) sauf si la texture est volontairement
  différente (tapis, fonds).

## 7. Format du compte rendu

Après l'écriture, une ligne par tranche, puis une courte liste des endroits
incertains :

```
m.1 beat 1: Dm9 drop 2 — F5 / C5 / A4 / E4 (m3 / b7 / 5 / 9)
m.1 beat 2.5: chromatic approach to G13 — ...
```

- Temps à partir des positions : en x/4, temps = position × 4 + 1 (position
  « 3/8 » = temps 2,5).
- Nommer la technique et le rôle ; donner les degrés (le champ `degrees` du
  validateur) pour que les choix se vérifient d'un coup d'œil.
- Lister les warnings du validateur gardés exprès, et pourquoi.
- Finir par « à vérifier à l'oreille d'abord » : les 2 à 4 endroits où
  l'hypothèse est la plus incertaine (clusters denses, grave, tensions
  inhabituelles).
