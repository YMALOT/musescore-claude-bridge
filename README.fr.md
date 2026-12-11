# MuseScore Bridge pour Claude

*[English](README.md) · Français*

### Des partitions de qualité professionnelle, plus vite.

**Construisez** la forme, **arrangez** les lignes, **harmonisez** les pupitres, **livrez** les parties.

Demandez à Claude, avec vos mots, de mettre en place une forme, d'harmoniser
un pupitre, de relire les parties ou de les préparer pour l'impression, et
regardez la partition ouverte dans MuseScore Studio se mettre à jour. Les
décisions musicales restent les vôtres ; Claude fait les clics.

<!-- Démo : un GIF animé d'une demande et de la partition qui se met à jour
     (docs/media/demo.gif). -->

**[Bien démarrer](docs/getting-started.fr.md)** · [Exemples de demandes](docs/sample-prompts.fr.md) · [Référence](docs/reference.md) (en anglais)

Conçu pour les **partitions de big band** : arrangement, copie des parties,
préparation d'une partition pour la répétition. Une grande partie sert pour
n'importe quelle formation. Libre et gratuit, tourne sur votre ordinateur,
pour MuseScore Studio 4.6 et 4.7.

## Ce qu'il vous évite

**« Mettre en place la forme, c'est cent clics. »**
*« Intro de 8, AABA de 32, solos, chorus final, coda »* vous donne les mesures,
les doubles barres, les lettres de repère, les reprises, les fins et le D.S. al
Coda en une seule étape.

**« Harmoniser quatre trompettes sur seize mesures me prend la soirée. »**
Donnez à Claude la ligne lead et la technique (position serrée à quatre voix,
drop 2, voicings écartés...). Il propose des voicings, vérifie chaque note
(tessiture de l'instrument, limites des intervalles graves, croisements de voix,
conduite des lignes), explique ses choix et écrit toutes les parties d'un coup.

**« Je découvre les fausses notes en répétition. »**
*« Relis les saxophones »* signale les erreurs probables en commentaires rouges
sous les notes : une note qui frotte contre l'accord, des indications qui
diffèrent dans un pupitre, un changement de sourdine oublié, une note hors
tessiture.

**« La copie des parties, ce sont des heures de nettoyage une fois la musique
finie. »**
Une seule demande, *« prépare l'export des parties »*, déroule toute la liste du
copiste : accords chiffrés seulement là où ils sont lus, silences regroupés par
temps, sourdines annoncées sur les silences qui les précèdent (« To cup »),
tonalités lisibles pour les instruments transpositeurs, numéros de mesure, sauts
de ligne et de page avec des tournes bien placées, et un conducteur à
l'italienne. À la fin, Claude dit ce qui reste à corriger à la main.

**« Je transpose sans arrêt dans ma tête. »**
Vous et Claude parlez toujours en sons réels. Le pont s'occupe des instruments
transpositeurs.

## Exemples d'usage

- **Arranger un shout chorus.** Écrivez la ligne lead, demandez les voicings des
  cuivres en dessous, écoutez, demandez du drop 2 sur les notes longues, gardez
  ce qui marche.
- **Répétition demain.** La partition est finie à 23 h. Demandez la préparation
  des parties, lisez la courte liste de ce qui reste, exportez.
- **Relever un enregistrement.** Mettez d'abord la forme en place, entrez les
  lignes, puis demandez *« qui joue quoi dans le deuxième chorus ? »* ou
  *« lis-moi la ligne de basse des mesures 49 à 56 »* pour vérifier.
- **Vérifier les parties d'un copiste ou d'un élève.** Faites relire toute la
  partition et passez les commentaires rouges un par un.
- **Uniformiser le répertoire d'un orchestre.** Mêmes polices, même style
  d'accords chiffrés et même numérotation des mesures dans chaque partition,
  réglés une fois dans vos préférences.

D'autres exemples, avec la formulation exacte qui marche :
**[Exemples de demandes](docs/sample-prompts.fr.md)**.

## Vous gardez la main

- **Chaque modification est une seule étape d'annulation.** Ctrl+Z dans
  MuseScore, ou demandez à Claude d'annuler.
- **Rien n'est enregistré, exporté ou imprimé** sans que vous le fassiez.
- **Les voicings sont des propositions à juger à l'oreille**, pas la copie d'un
  arrangement publié. Chaque choix est expliqué pour que vous puissiez le vérifier.
- **Vos règles, pas les nôtres.** Tessitures, limites des intervalles graves et
  règles de mise en page sont dans [`config/`](config/) : à vous de les ajuster.
- **Tout tourne sur votre ordinateur.** MuseScore et le pont communiquent
  uniquement en local, protégés par un jeton secret.

## Comment ça marche

```
Claude ──MCP──▶ serveur MuseScore Bridge (Python) ──localhost──▶ plugin dans MuseScore
```

Un petit plugin dans MuseScore reçoit les demandes. Le serveur est un serveur
[MCP](https://modelcontextprotocol.io) qui donne à Claude une quarantaine
d'outils. Utilisez-le depuis Claude Code (recommandé : c'est lui qui exécute les
procédures guidées) ou Claude Desktop, sous Windows 11 ou Linux.

## Documentation

- **[Bien démarrer](docs/getting-started.fr.md)** : prérequis, installation,
  première utilisation, polices, conseils au quotidien.
- **[Exemples de demandes](docs/sample-prompts.fr.md)** : quoi demander, et comment.
- **[Règles d'arrangement](docs/arranging-rules.fr.md)** : la méthode de voicing
  suivie par Claude.

En anglais :

- **[Référence](docs/reference.md)** : tous les outils, la configuration, le dépannage.
- [SPECS.md](SPECS.md) : ce que fait chaque outil et chacune de ses règles.
- [TESTING.md](TESTING.md) : les tests à faire à la main dans MuseScore.

> Sans lien avec MuseScore ni avec Anthropic.

## Crédits

L'initialisation WebSocket du plugin est adaptée de
[tskovlund/mcp-score](https://github.com/tskovlund/mcp-score),
licence MIT, Copyright (c) 2026 Thomas Skovlund Hansen. Le banc de test
automatique (`tests/live/harness.py`) suit l'approche de son
`scripts/musescore_harness.py`, même licence.

L'ajout des fins de reprise, repères et sauts depuis le plugin suit
[ghchen99/mcp-musescore](https://github.com/ghchen99/mcp-musescore),
licence MIT, Copyright (c) 2025 George Chen.

Les techniques de voicing des [règles d'arrangement](docs/arranging-rules.fr.md)
(position serrée, drop 2, drop 3, drop 2 & 4, cinq voix avec lead doublé,
voicings écartés, clusters, voicings en quartes et « So What »), les approches
chromatique, diatonique, de dominante et parallèle, la substitution des notes
de l'accord et les notes à éviter s'appuient sur la série d'Evan Rogers sur
l'arrangement pour big band (en anglais) : [« Voicings (Part 1) »](https://www.evanrogersmusic.com/blog-contents/big-band-arranging/voicings-part1), [« Voicings (Part 2) »](https://www.evanrogersmusic.com/blog-contents/big-band-arranging/voicings-part2), [« Open Voicings »](https://www.evanrogersmusic.com/blog-contents/big-band-arranging/open-voicings) et [« Jazz Harmony »](https://www.evanrogersmusic.com/blog-contents/big-band-arranging/jazz-harmony). Les tessitures et
registres des instruments (`config/ranges.yaml`) viennent de son article
[« Instrumentation »](https://www.evanrogersmusic.com/blog-contents/big-band-arranging/instrumentation). Le planing, les structures constantes, la couleur
ravélienne et la méthode avec les outils du pont ont été ajoutés ici ; le reste
résume la pratique courante de l'arrangement pour big band.

## Licence

MIT : voir [LICENSE](LICENSE).
