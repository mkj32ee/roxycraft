# ⛏ RoxyCraft

> **English summary** — RoxyCraft is a small, personal, non-commercial Minecraft: Java Edition launcher
> (Python + Qt) used by me and a few friends on Linux. It installs modpacks from CurseForge and Modrinth,
> sets up Forge/NeoForge/Fabric/Quilt and Java automatically, and launches the game.
> Sign-in uses the Microsoft **device code flow** with our own Microsoft accounts (Azure app
> `ce77c816-0124-4fd0-b7d5-3c2dd13f5464`); the Minecraft services API is only used to get the game token
> and the player profile. Tokens are stored locally (file mode 600) and never sent anywhere else.
> Source: [`src/roxycraft/auth.py`](src/roxycraft/auth.py).

Launcher Minecraft fait maison : **un seul launcher pour tous les modpacks**.
Tu ajoutes un modpack (CurseForge, Modrinth ou fichier), tu cliques sur **JOUER**.
Forge, NeoForge, Fabric, Quilt, Minecraft et Java sont installés tout seuls.

## Lancer

Sur Linux : `./lancer.sh` (au premier lancement, installe uv et les dépendances automatiquement).
Il faut juste `curl` et une connexion internet ; Java et Minecraft sont téléchargés par RoxyCraft.

Commandes texte (facultatif) :

```
./lancer.sh list                      # liste tes jeux
./lancer.sh play deceasedcraft      # lance directement un jeu
./lancer.sh add <lien CurseForge>   # ajoute un modpack
./lancer.sh add ~/Téléchargements/pack.zip
```

## Ajouter un modpack

Bouton **＋ Ajouter un modpack** :

| Onglet | Comment |
|---|---|
| CurseForge | colle le lien de la page du modpack (ex. `https://www.curseforge.com/minecraft/modpacks/deceasedcraft`) puis choisis la version |
| Modrinth | recherche directement dans le launcher |
| Fichier | un `.zip` CurseForge ou un `.mrpack` Modrinth (ou glisse-le sur la fenêtre) |
| Version perso | Minecraft vanilla, ou avec le modloader de ton choix |

Chaque jeu a son propre dossier (mondes, configs, captures). Les bibliothèques, Java et les mods
identiques sont partagés entre les jeux (liens durs) : pas de doublons sur le disque.

**Mise à jour** : vérifie s'il existe une version plus récente du modpack **pour la même version de
Minecraft**. Tes mondes et réglages sont conservés. Si tu joues sur un serveur, il doit avoir la même version.

## Compte Microsoft (pour jouer en ligne)

En haut à droite : **Ajouter un compte Microsoft…** → un code s'affiche, ouvre la page indiquée et
connecte-toi avec ton compte Microsoft habituel. RoxyCraft ne voit jamais ton mot de passe.

Pas de compte Microsoft sous la main ? Un **compte hors-ligne** permet de jouer en solo
(pas sur les serveurs en `online-mode=true`).

<details><summary>Utiliser ta propre application Azure (pour les forks)</summary>

1. <https://entra.microsoft.com> → **Inscriptions d'applications** → **Nouvelle inscription**, comptes
   **personnels uniquement**, sans URI de redirection.
2. **Authentification** → **Autoriser les flux de clients publics** → **Oui**.
3. Demande l'accès à Minecraft : <https://aka.ms/mce-reviewappid> (validation par Mojang).
4. Dans RoxyCraft : **Paramètres** → **Client ID Azure**.
</details>

## Optimiser (plus de FPS)

Le bouton éclair propose, selon le jeu, Sodium/Embeddium, Iris/Oculus, Lithium, FerriteCore,
EntityCulling, ImmediatelyFast, ModernFix… et des shaders légers. Il saute ce qui est déjà là ou
incompatible, et tout peut être retiré en un clic.

## Optimisations

- Java Temurin automatique, la bonne version pour chaque Minecraft (8, 17, 21, 25…)
- Réglages mémoire G1 « Aikar » (moins de saccades sur les gros modpacks)
- RAM par défaut : 6 Go pour les modpacks, 3 Go pour vanilla (réglable par jeu)
- Téléchargements parallèles (16 à la fois), vérification SHA-1
- GameMode utilisé automatiquement s'il est installé (`sudo pacman -S gamemode`)

## Fichiers

- Données : `~/.local/share/roxycraft/` (`instances/`, `meta/`, `java/`, `accounts.json` en 600)
- Code : `src/roxycraft/` — `mojang.py` (versions), `loaders.py` (Forge/Fabric…), `modpacks.py`,
  `optimize.py`, `auth.py`, `launch.py`, `ui/` (interface Qt)
- Police : Nunito, licence SIL Open Font License (`src/roxycraft/ui/fonts/OFL.txt`)
