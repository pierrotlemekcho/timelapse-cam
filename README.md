# timelapse-cam

Timelapse d'une caméra IP : une photo toutes les 10 s, jour et nuit, rangée sur un disque USB ;
chaque nuit, une vidéo du jour, une vidéo de la semaine glissante et des vidéos de l'année ;
envoi de la dernière photo et des vidéos sur un site web.

Conçu pour un Raspberry Pi 4 (encodeur vidéo matériel), mais tourne sur n'importe quel Linux.
Aucune bibliothèque Python à installer : seulement Python 3.9+ et `ffmpeg`.

## Ce que ça fait

| Quoi | Quand | Commande |
|---|---|---|
| Capture d'une photo toutes les `intervalle_s` secondes | en continu (service) | `capture` |
| Envoi de la dernière photo (taille réelle + réduite) | toutes les 10 min (timer) | `publier` |
| Vidéos jour / semaine / année, envoi, nettoyage | chaque nuit à 0h30 (timer) | `nuit` |

Rangement sur le disque (`racine` dans la config) :

```
photos/2026/12/03/20261203-231510.jpg   photos brutes, par jour
selections/annee_12h00/20261203.jpg     une photo par jour pour les vidéos de l'année (gardées pour toujours)
videos/jour/2026/20261203.mp4           vidéo de chaque jour (gardées pour toujours par défaut)
videos/semaine.mp4                      7 derniers jours, une image par minute
videos/annee_12h00.mp4                  365 derniers jours, une image par jour à midi
videos/annee/2026_12h00.mp4             archive de chaque année civile
derniere.jpg                            dernière photo prise
```

Sécurités :
- si la caméra décroche, la capture réessaie à chaque intervalle, sans jamais s'arrêter ;
- si le disque USB n'est pas monté (ou presque plein), rien n'est écrit : la carte SD n'est pas remplie ;
- une dernière photo trop vieille n'est pas envoyée sur le site (on ne publie pas une image figée) ;
- les jours sans vidéo sont rattrapés automatiquement (Pi éteint, panne…) ;
- les vieilles photos sont allégées puis supprimées selon `[conservation]`.

Espace disque estimé (photos 1080p d'environ 700 Ko, réglages par défaut) : ~180 Go pour 30 jours complets,
~330 Go pour le reste de l'année allégé, ~50 Go par an de vidéos du jour.

## Installation sur le Raspberry Pi

### 1. Logiciels

```bash
sudo apt update
sudo apt install -y ffmpeg git python3-venv
```

### 2. Disque USB monté au démarrage

Brancher le disque, repérer sa partition et son UUID :

```bash
lsblk -f
```

Ajouter une ligne dans `/etc/fstab` (adapter l'UUID et le type, `ext4` conseillé) :

```
UUID=xxxx-xxxx  /media/disk2t  ext4  defaults,nofail,noatime  0  2
```

`nofail` : le Pi démarre même si le disque est absent (la capture attendra qu'il revienne).

```bash
sudo mkdir -p /media/disk2t
sudo mount -a
sudo mkdir -p /media/disk2t/timelapse && sudo chown pi:pi /media/disk2t/timelapse
```

### 3. Le dépôt et la config

```bash
cd ~
git clone https://github.com/pierrotlemekcho/timelapse-cam.git
cd timelapse-cam
python3 -m venv .venv                # environnement Python propre au projet
.venv/bin/pip install -e .           # installe le projet et la commande .venv/bin/timelapse
cp config.example.ini config.ini
chmod 600 config.ini                 # contient le mot de passe de la caméra
nano config.ini
```

Pour ne pas taper `.venv/bin/` à chaque fois : `source .venv/bin/activate`
(et `deactivate` pour en sortir). Les commandes ci-dessous supposent le venv activé.

### 4. Clé SSH vers le serveur web (pour `mode = scp`)

```bash
ssh-keygen -t ed25519            # si le Pi n'a pas encore de clé (Entrée partout)
ssh-copy-id pierre@192.168.1.99
ssh pierre@192.168.1.99 true     # doit répondre sans demander de mot de passe
```

### 5. Essais à la main

```bash
timelapse capture-test   # une photo : vérifier qu'elle est bonne
timelapse publier        # envoie la dernière photo sur le site
timelapse etat           # résumé : disque, dernière photo, vidéos
```

### 6. Services systemd

Les fichiers de `systemd/` supposent l'utilisateur `pi` et le dépôt dans `/home/pi/timelapse-cam` :
les adapter si besoin.

```bash
sudo cp systemd/timelapse-* /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now timelapse-capture.service timelapse-publier.timer timelapse-nuit.timer
```

## Au quotidien

```bash
timelapse etat                       # tout va bien ?
journalctl -u timelapse-capture -f              # capture en direct
journalctl -u timelapse-nuit --since yesterday  # compte rendu de la nuit
systemctl list-timers 'timelapse*'              # prochains passages
timelapse video-jour 2026-12-03      # refaire la vidéo d'un jour
sudo systemctl start timelapse-nuit             # lancer le traitement de nuit tout de suite
```

## Développement et tests

```bash
.venv/bin/pip install -e '.[dev]'    # ajoute pytest et ruff dans le venv
.venv/bin/pytest                     # tous les tests
.venv/bin/pytest -m "not ffmpeg"     # seulement les tests rapides, sans ffmpeg
.venv/bin/pytest -v tests/test_cleanup.py   # un fichier, en détail
.venv/bin/ruff check .               # relecture automatique du code
```

Le guide `docs/APPRENDRE.md` explique les choix techniques et l'organisation des tests.

## Page web

`web/extrait_webcam_caluire.php` est le bloc à reprendre dans la page `webcam_caluire.php`
du site : MP4 seulement, heure réelle de la dernière photo, vidéos de l'année.

## Réglages utiles

- **Qualité / taille des vidéos** : `options_encodeur = -b:v 6M` (débit). 6 Mbit/s donne environ
  110 Mo pour une vidéo du jour de 2 min 30. Baisser si le site doit être léger.
- **Encodeur** : `h264_v4l2m2m` sur Pi 4 ; `libx264` partout ailleurs.
- **Images de nuit** : régler la caméra elle-même (mode nuit, LED infrarouges éteintes pour voir le ciel).
