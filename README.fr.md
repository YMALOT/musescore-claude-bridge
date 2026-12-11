# MuseScore Bridge pour Claude

*[English](README.md) · Français*

Travaillez vos partitions avec Claude, directement dans MuseScore Studio.

MuseScore Bridge relie Claude (dans Claude Code ou Claude Desktop) à la partition
ouverte dans MuseScore Studio 4.6 ou 4.7. Claude peut lire ce qui est écrit,
écrire des notes, des grilles d'accords et des textes, vérifier vos parties, et
mettre en page les parties séparées et le conducteur pour l'impression. L'outil
a été conçu pour les **partitions de big band** (arrangement, copie des parties,
préparation d'une partition pour la répétition), et une grande partie sert pour
n'importe quelle formation.

Chaque modification faite par Claude est une seule étape, annulable dans
MuseScore. Rien n'est enregistré, exporté ou imprimé sans que vous le fassiez
vous-même.

> Sans lien avec MuseScore ni avec Anthropic. Tout tourne sur votre ordinateur :
> MuseScore et le pont communiquent uniquement en local.

## Ce que vous pouvez demander

**Arranger**
- *« Harmonise la trompette lead des mesures 17 à 24 pour les quatre trompettes,
  en position serrée à quatre voix, drop 2 sur les notes longues. »* Claude propose
  des voicings, les vérifie (tessiture de chaque instrument, limites des intervalles
  graves, croisements de voix, conduite des lignes), puis les écrit d'un seul coup.
- *« Copie la ligne de l'alto au ténor, une octave plus bas, des mesures 33 à 40. »*
- *« Mets en place la forme : intro de 8, AABA de 32, solos, chorus final, coda. »*
  Lettres de repère, doubles barres, reprises et fins.

**Écrire et corriger**
- Des notes avec articulations, liaisons et n-olets ; des accords chiffrés, des
  nuances et des soufflets ; des textes comme « Solo », « Sourdine cup »,
  « Swing », sur une ou plusieurs portées.
- *« Relis les saxophones. »* Les erreurs probables (une fausse note contre
  l'accord, des indications qui diffèrent dans un pupitre, un changement de
  sourdine oublié, une note hors tessiture) apparaissent en commentaires rouges
  sous les notes, prêtes à vérifier.

**Préparer les parties pour l'impression**
- *« Prépare l'export des parties. »* Une seule demande déroule toute une liste
  de vérifications :
  - les accords chiffrés seulement là où ils sont lus ;
  - les silences regroupés par temps ;
  - les lettres de repère et les titres des sections ;
  - les sourdines annoncées sur les silences qui les précèdent (« To cup ») ;
  - des tonalités lisibles pour les instruments transpositeurs ;
  - les numéros de mesure ;
  - les textes hors des lignes de la portée ;
  - les sauts de ligne et de page, avec des tournes bien placées ;
  - un conducteur à l'italienne, chaque mesure numérotée.

  À la fin, Claude vous dit si les parties sont prêtes et ce qui reste à corriger
  à la main.

**Se renseigner**
- *« Qui joue quoi dans le deuxième chorus ? »* ou *« Lis-moi la ligne de basse
  des mesures 49 à 56. »* Les hauteurs sont toujours données en sons réels,
  orthographiées (Bb4, F#3).

D'autres exemples, avec ce qu'il faut dire exactement (comment décrire une
forme avec reprises, fins et D.S. al Coda, par exemple) :
**[Exemples de demandes](docs/sample-prompts.fr.md)**.

## Comment ça marche

```
Claude ──MCP──▶ serveur MuseScore Bridge (Python) ──localhost──▶ plugin dans MuseScore
```

Un petit plugin tourne dans MuseScore et reçoit les demandes. Le serveur est un
serveur [MCP](https://modelcontextprotocol.io) qui donne à Claude une quarantaine
d'outils (listés dans la [référence](docs/reference.md), en anglais). Un jeton
secret stocké sur votre ordinateur garantit que seul votre serveur peut parler
au plugin.

## Prérequis

- MuseScore Studio **4.6** ou **4.7**
- Python **3.13** ou plus récent
- Claude Code (recommandé : c'est lui qui exécute les procédures guidées) ou Claude Desktop
- Windows 11 ou Linux (macOS non testé)

## Installation

### 1. Récupérer le code et installer le serveur

```bash
git clone https://github.com/YMALOT/musescore-claude-bridge.git
cd musescore-claude-bridge
python3 -m venv server/.venv
server/.venv/bin/python -m pip install -e "server[dev]"
```

Sous Windows (PowerShell), utilisez `python` et `server\.venv\Scripts\python`.
La commande `musescore-bridge` est installée dans `server/.venv/bin/` (Windows :
`server\.venv\Scripts\musescore-bridge.exe`).

### 2. Installer le plugin MuseScore

1. Copiez `plugin/musescore-bridge.qml` dans un nouveau dossier `musescore-bridge`,
   à l'intérieur du dossier des plugins de MuseScore : `Documents/MuseScore4/Plugins/`
   (voir **Édition → Préférences → Dossiers**, *Edit → Preferences → Folders*, si vous l'avez changé).
2. Redémarrez MuseScore, ouvrez **Plugins → Gérer les plugins** (*Manage plugins*) et activez
   **MuseScore Bridge**.

### 3. Windows seulement : garder MuseScore hors du réseau

La première fois que le plugin démarre, Windows demande si MuseScore peut
accéder au réseau. **Décochez les deux cases et cliquez sur Annuler.** Le pont
continue de fonctionner sur votre ordinateur, et personne d'autre ne peut s'y
connecter. (Détails dans la [référence](docs/reference.md#3-windows-firewall-important).)

### 4. Déclarer le serveur à Claude

Dans Claude Code, avec le chemin complet de la commande de l'étape 1 :

```bash
claude mcp add --scope user musescore-bridge -- /chemin/vers/musescore-claude-bridge/server/.venv/bin/musescore-bridge
```

Dans Claude Desktop : **Settings → Developer → Edit Config**, ajoutez la même
commande sous `mcpServers` (exemple dans la
[référence](docs/reference.md#4-register-the-mcp-server)), puis redémarrez Claude Desktop.

## Première utilisation

1. Ouvrez une partition dans MuseScore, **puis** lancez le pont : **Plugins →
   MuseScore Bridge**. Une petite fenêtre affiche un voyant vert. Laissez-la
   ouverte pendant que vous travaillez.
2. Dans Claude Code, ouvrez une session dans le dossier du pont et tapez
   **`/setup`**. Claude vérifie la connexion et vous demande vos préférences :
   - **les polices** : manuscrites jazz (Petaluma ou MuseJazz) ou gravées (Leland) ;
   - **les accords chiffrés** : jazz (C-7, C^, C07) ou standard (Cm7, Cmaj7, Cm7(b5)) ;
   - **les numéros de mesure** dans les parties : toutes les 2, 4 ou 8 mesures ;
   - **les étapes à sauter** en préparant les parties (fills, sourdines
     annoncées sur les silences...) ;
   - **le conducteur** : A3 ou A4, mesures par page, et quelles portées
     affichent les accords ;
   - **votre style** (« big band swing », « latin jazz »...), utilisé quand Claude
     écrit des voicings.

   Elles sont enregistrées dans `~/.musescore-bridge/preferences.yaml`, hors du
   code : les mises à jour les conservent. Relancez `/setup` quand vous voulez
   les changer. Sans `/setup`, la première « préparation de l'export » montre le
   style qu'elle va appliquer aux parties et au conducteur, et demande s'il faut
   le changer ; votre réponse est enregistrée de la même façon.
3. Demandez à Claude de « ping MuseScore » : il répond avec la version de
   MuseScore et le titre de votre partition. Tout est prêt.

## Conseils au quotidien

- **Ouvrez la partition avant de lancer le pont.** Lancé sans partition ouverte,
  le plugin fait refuser certaines commandes à MuseScore jusqu'au redémarrage.
- **Cliquez dans la partition avant d'utiliser un raccourci clavier** : la fenêtre
  du pont prend le focus.
- **Vous avez changé d'avis ?** Ctrl+Z (Cmd+Z) dans MuseScore, ou demandez à
  Claude d'annuler. Chaque demande est une seule étape d'annulation (la mise en
  page des parties en compte une par partie).
- **Avant de préparer les parties**, créez-les dans MuseScore (**Parties → Tout
  ouvrir**, *Parts → Open all*) et cliquez sur l'onglet de la partition principale.
- Les deux procédures guidées, `/setup` et « prépare l'export des parties », sont
  des skills de Claude Code. Claude Code les trouve quand il tourne dans ce
  dossier. Pour les utiliser partout, copiez les dossiers de `.claude/skills/`
  dans `~/.claude/skills/`. Dans Claude Desktop, demandez directement les outils.

## Polices

Avec le choix Petaluma (par défaut), installez deux polices gratuites sur chaque
ordinateur où vous ouvrez la partition. Les PDF exportés les contiennent : les
musiciens n'en ont pas besoin.

- **Petaluma Script**, de Steinberg : `PetalumaScript.otf` dans
  <https://github.com/steinbergmedia/petaluma> (dossier `redist/otf`).
- **Bandstand Text**, dans ce dépôt : [fonts/BandstandText.otf](fonts/BandstandText.otf).
  C'est la Petaluma Text de Steinberg avec des bémols, dièses et cercles plus
  grands pour les accords chiffrés, sous la même licence SIL Open Font License.

Windows : clic droit sur chaque fichier, **Installer**. Linux : copiez-les dans
`~/.local/share/fonts` et lancez `fc-cache`. Redémarrez ensuite MuseScore.
MuseJazz et Leland sont fournies avec MuseScore.

## Bon à savoir

- Les voicings de Claude sont des **propositions à juger à l'oreille**, pas la
  reconstitution d'un arrangement publié. Chaque choix est expliqué pour que vous
  puissiez le vérifier.
- Les tessitures, les limites des intervalles graves et les règles de mise en page
  sont dans [`config/`](config/) : à vous de les ajuster, elles sont relues à
  chaque demande.
- Les instruments transpositeurs sont gérés pour vous : vous et Claude parlez
  toujours en sons réels.
- Seuls MuseScore Studio 4.6 et 4.7 sont pris en charge : le système de plugins
  a changé d'une version à l'autre.

## En savoir plus

- [Exemples de demandes](docs/sample-prompts.fr.md) : quoi demander, et comment.
- [Règles d'arrangement](docs/arranging-rules.fr.md) : la méthode de voicing suivie
  par Claude.

En anglais :

- [Référence](docs/reference.md) : tous les outils, l'installation complète, la configuration, le dépannage.
- [SPECS.md](SPECS.md) : ce que fait chaque outil et chacune de ses règles.
- [TESTING.md](TESTING.md) : les tests à faire à la main dans MuseScore.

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
