# Exemples de demandes

*[English](sample-prompts.md) · Français*

Ce que vous pouvez écrire à Claude, et ce qu'il faut y mettre pour que cela
marche du premier coup. Parlez naturellement : Claude traduit vos phrases en
appels d'outils. Les hauteurs sont toujours en sons réels, orthographiées
(`Bb4`, `F#3`). Chaque demande qui modifie la partition est une seule étape
d'annulation (Ctrl+Z dans MuseScore, ou « annule ça »).

Avant tout : ouvrez la partition dans MuseScore, lancez **Plugins →
MuseScore Bridge**, puis cliquez dans la partition.

## Mettre en place la forme

Mettez en place la forme **au début d'un arrangement, avant d'écrire des
notes**. En une seule étape, Claude :

- donne à la partition le bon nombre de mesures ;
- met une double barre après chaque section et une barre finale à la fin ;
- écrit les lettres de repère ;
- écrit les reprises, les fins et les renvois.

Ce qu'il faut dire :

- **Chaque section, dans l'ordre, avec son nombre de mesures.** Nommez une
  section pour que ce nom figure dans son repère (« Intro », « Solos ») ;
  sans nom, elle reçoit A, B, C...
  > *« Mets en place la forme : Intro 8, A 8, A 8, B 8, A 8, Solos 32,
  > Shout 16, Coda 4. »*

- **Comptez toutes les mesures écrites, fins comprises.** Un A de 8 mesures
  avec une 1ʳᵉ fin d'une mesure et une 2ᵉ fin d'une mesure s'écrit sur 9
  mesures.
  > *« Intro 4. Puis A, 8 mesures, avec reprise, 1ʳᵉ et 2ᵉ fins d'une mesure
  > (9 mesures écrites). Puis B 8 et A 8. »*

- **Une reprise jouée plusieurs fois** : dites combien de fois la section se
  joue.
  > *« Solos : 16 mesures, jouées 3 fois. »*

- **Des fins de plus d'une mesure**, ou plusieurs passages sur une même fin :
  > *« A : 8 mesures, une 1ʳᵉ fin de 2 mesures pour les passages 1 et 2, une
  > 3ᵉ fin de 2 mesures. »*

- **Signes et renvois** : dites où vont le segno, la coda, le « To Coda » et
  le renvoi. Le segno et la coda se placent sur la première mesure d'une
  section, le renvoi sur sa dernière mesure. Le « To Coda » va sur la
  dernière mesure, sauf si vous donnez une mesure dans la section. Un renvoi
  a besoin de ses signes, sinon Claude vous les demande.
  > *« Intro 4. A 8 avec le segno, le To Coda à sa 6ᵉ mesure. B 8, qui
  > finit par D.S. al Coda. Coda 4. »*
  >
  > *« A 16, Fine à la fin. B 8 avec D.C. al Fine. »*

- **Une partition existante** : Claude ajoute des mesures vides à la fin, ou
  retire des mesures vides de la fin. Il ne supprime jamais une mesure qui
  contient des notes ou du texte : il refuse et ne change rien. Les lettres
  de repère existantes sont remplacées par les nouvelles. Pour les garder,
  dites-le :
  > *« Adapte la partition à cette forme, mais garde mes lettres de repère :
  > ... »*

  Dès que la demande contient des reprises ou des signes, toutes les
  reprises, fins et renvois déjà présents sont remplacés. MuseScore 4.6
  refuse de remplacer des reprises existantes : retirez-les d'abord à la
  main, ou utilisez la 4.7.

- **Une anacrouse** (mesure 0) n'est pas touchée. La première section
  commence à la mesure 1.

Claude répond avec les mesures de chaque section (« A : 5-13, B : 14-21 »),
relues dans la partition. Servez-vous de ces numéros dans les demandes
suivantes. Quand les partitions seront préparées, les noms des sections
passeront à côté de lettres encadrées (A, B, C).

## Arranger

> *« Harmonise la trompette lead des mesures 17 à 24 pour les quatre
> trompettes, en position serrée à quatre voix, drop 2 sur les notes
> longues. »*
>
> *« Harmonise la mélodie de l'alto 1, mesures 33 à 40, pour les cinq saxes,
> le baryton doublant le lead à l'octave basse. »*
>
> *« Même passage, mais en voicings écartés pour tout l'orchestre, trompettes
> en haut. »*
>
> *« Harmonise la sélection. »* (sélectionnez d'abord le passage dans
> MuseScore)

Avant d'écrire, Claude :

1. lit les accords et les autres portées ;
2. propose les voicings ;
3. les vérifie : tessiture de chaque instrument, limites des intervalles
   graves, croisements de voix, conduite des lignes.

Il écrit ensuite toutes les portées en une seule étape d'annulation. Les
nuances, articulations et liaisons du lead sont recopiées sur chaque voix,
et vous recevez un compte rendu mesure par mesure. Nommez une technique
(« drop 2 », « en quartes », « So What », « structures constantes »,
« unisson ») ou laissez Claude choisir. Les
[règles d'arrangement](arranging-rules.fr.md) décrivent les techniques.

> *« Copie l'alto 1 au baryton une octave plus bas, mesures 33 à 40. »*
>
> *« Mets les mêmes nuances que le lead aux autres trompettes, mesures 17 à
> 24. »*
>
> *« Écris Cup mute aux trompettes mesure 25 et Open mesure 41. »*
>
> *« Écris les accords Dm9 | G13 | Cmaj9 | A7(b9) mesures 9 à 12 au piano. »*

## Vérifier

> *« Relis les saxes à la lettre B. »* Les erreurs probables apparaissent en
> commentaires rouges sous les notes.
>
> *« Enlève les commentaires. »* (à faire avant d'imprimer)
>
> *« Qui joue quoi dans le deuxième chorus ? »*
>
> *« Lis-moi la ligne de basse des mesures 49 à 56. »*

## Préparer les partitions

Ouvrez d'abord les partitions dans MuseScore (**Parties → Tout ouvrir**,
*Parts → Open all*) et cliquez sur l'onglet de la partition principale.

> *« Prépare l'export des partitions. »*

La première fois, Claude montre le style qu'il va appliquer, pour les partitions
comme pour le conducteur, et vous demande si vous voulez le changer :

- les polices ;
- l'écriture des accords chiffrés ;
- la fréquence des numéros de mesure ;
- les étapes facultatives (fills, sourdines annoncées sur les silences,
  textes sous la portée...) ;
- le papier du conducteur, le nombre de mesures par page et les portées qui
  affichent les accords.

Vos réponses sont enregistrées dans `~/.musescore-bridge/preferences.yaml` et
servent pour tous les arrangements suivants, sans nouvelle question. Tapez
`/setup` pour les changer.

Demandes plus ciblées :

> *« Est-ce que je peux exporter les partitions ? »* (vérifie seulement, ne
> change rien)
>
> *« Prépare le conducteur en A4. »*
>
> *« Refais la mise en page de la partition de trompette 2. »*
>
> *« Mets les textes sous la portée dans la partition de basse. »*

## Préférences

> *« /setup »* (polices, accords, numéros de mesure, étapes à sauter,
> conducteur, votre style)
>
> *« Utilise les accords standard (Cm7, Cmaj7). »*
>
> *« N'annonce plus les sourdines sur les silences. »*
>
> *« Je joue du latin jazz. »* (utilisé quand Claude écrit des voicings)
