# Bien démarrer

*[English](getting-started.md) · Français*

Installer MuseScore Bridge, le relier à Claude et régler vos préférences.

Retour à la [présentation](../README.fr.md).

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
connecter. (Détails dans la [référence](reference.md#3-windows-firewall-important).)

### 4. Déclarer le serveur à Claude

Dans Claude Code, avec le chemin complet de la commande de l'étape 1 :

```bash
claude mcp add --scope user musescore-bridge -- /chemin/vers/musescore-claude-bridge/server/.venv/bin/musescore-bridge
```

Dans Claude Desktop : **Settings → Developer → Edit Config**, ajoutez la même
commande sous `mcpServers` (exemple dans la
[référence](reference.md#4-register-the-mcp-server)), puis redémarrez Claude Desktop.

## Première utilisation

1. Ouvrez une partition dans MuseScore, **puis** lancez le pont : **Plugins →
   MuseScore Bridge**. Une petite fenêtre affiche un voyant vert. Laissez-la
   ouverte pendant que vous travaillez.
2. Dans Claude Code, ouvrez une session dans le dossier du pont et tapez
   **`/setup`**. Claude vérifie la connexion et vous demande vos préférences :
   - **les polices** : manuscrites jazz (Petaluma ou MuseJazz) ou gravées (Leland) ;
   - **les accords chiffrés** : jazz (C-7, C^, C07) ou standard (Cm7, Cmaj7, Cm7(b5)) ;
   - **les numéros de mesure** dans les partitions : toutes les 2, 4 ou 8 mesures ;
   - **les étapes à sauter** en préparant les partitions (fills, sourdines
     annoncées sur les silences...) ;
   - **le conducteur** : A3 ou A4, mesures par page, et quelles portées
     affichent les accords ;
   - **votre style** (« big band swing », « latin jazz »...), utilisé quand Claude
     écrit des voicings.

   Elles sont enregistrées dans `~/.musescore-bridge/preferences.yaml`, hors du
   code : les mises à jour les conservent. Relancez `/setup` quand vous voulez
   les changer. Sans `/setup`, la première « préparation de l'export » montre le
   style qu'elle va appliquer aux partitions et au conducteur, et demande s'il faut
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
  page des partitions en compte une par partition).
- **Avant de préparer les partitions**, créez-les dans MuseScore (**Parties → Tout
  ouvrir**, *Parts → Open all*) et cliquez sur l'onglet de la partition principale.
- Les deux procédures guidées, `/setup` et « prépare l'export des partitions », sont
  des skills de Claude Code. Claude Code les trouve quand il tourne dans ce
  dossier. Pour les utiliser partout, copiez les dossiers de `.claude/skills/`
  dans `~/.claude/skills/`. Dans Claude Desktop, demandez directement les outils.

## Polices

Avec le choix Petaluma (par défaut), installez deux polices gratuites sur chaque
ordinateur où vous ouvrez la partition. Les PDF exportés les contiennent : les
musiciens n'en ont pas besoin.

- **Petaluma Script**, de Steinberg : `PetalumaScript.otf` dans
  <https://github.com/steinbergmedia/petaluma> (dossier `redist/otf`).
- **Bandstand Text**, dans ce dépôt : [fonts/BandstandText.otf](../fonts/BandstandText.otf).
  C'est la Petaluma Text de Steinberg avec des bémols, dièses et cercles plus
  grands pour les accords chiffrés, sous la même licence SIL Open Font License.

Windows : clic droit sur chaque fichier, **Installer**. Linux : copiez-les dans
`~/.local/share/fonts` et lancez `fc-cache`. Redémarrez ensuite MuseScore.
MuseJazz et Leland sont fournies avec MuseScore.

## Ensuite

- [Exemples de demandes](sample-prompts.fr.md) : quoi demander, et comment.
- [Référence](reference.md) (en anglais) : tous les outils, la configuration, le dépannage.
