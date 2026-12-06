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
vcgencmd get_throttled    # doit afficher 0x0 : pas de chute de tension (disque USB : hub alimenté)
```

### 2. Disque USB monté au démarrage

Brancher le disque, repérer sa partition (`lsblk -f`). S'il est en NTFS et vide, le formater
en ext4 (**efface tout le disque**, vérifier le nom du périphérique avant) :

```bash
sudo umount /dev/sda1 2>/dev/null
sudo mkfs.ext4 -L disk2t -m 1 /dev/sda1      # -m 1 : 1 % réservé à root au lieu de 5 %
```

Montage automatique, identifié par l'UUID (qui ne change pas si l'ordre des disques change) :

```bash
sudo cp /etc/fstab /etc/fstab.avant-disk2t
UUID=$(sudo blkid -s UUID -o value /dev/sda1)
echo "UUID=$UUID  /media/disk2t  ext4  defaults,nofail,noatime,x-systemd.device-timeout=10s  0  2" | sudo tee -a /etc/fstab
sudo mkdir -p /media/disk2t
sudo systemctl daemon-reload && sudo mount -a
findmnt /media/disk2t
```

- `nofail` : le Pi démarre même si le disque est absent (la capture attendra qu'il revienne) ;
- `x-systemd.device-timeout=10s` : 10 s d'attente au démarrage au lieu de 90 ;
- `noatime` : pas d'écriture de l'heure de lecture à chaque accès.

### 3. Un utilisateur dédié

Le programme tourne sous un compte de service `timelapse`, sans mot de passe et sans connexion
possible : il ne peut toucher qu'à ses propres fichiers (principe du moindre privilège).

```bash
sudo adduser --system --group --home /var/lib/timelapse timelapse
sudo mkdir /media/disk2t/timelapse
sudo chown timelapse:timelapse /media/disk2t/timelapse
```

### 4. Le dépôt, le venv et la config

Le code va dans `/opt/timelapse-cam` (emplacement habituel des logiciels ajoutés à la main).
Il appartient à `pi`, qui peut le mettre à jour avec `git pull` ; `timelapse` peut seulement le lire.

```bash
sudo mkdir /opt/timelapse-cam && sudo chown pi:pi /opt/timelapse-cam
git clone https://github.com/pierrotlemekcho/timelapse-cam.git /opt/timelapse-cam
cd /opt/timelapse-cam
python3 -m venv .venv
.venv/bin/pip install --upgrade pip   # indispensable sous Debian 11 : pip 20.3 ne sait pas installer ce projet
.venv/bin/pip install -e .            # installe le projet et la commande .venv/bin/timelapse
cp config.example.ini config.ini
sudo chown pi:timelapse config.ini
chmod 640 config.ini                  # pi : lire/écrire ; timelapse : lire ; les autres : rien
nano config.ini
```

`config.ini` contient le mot de passe de la caméra : `pi` peut le modifier sans `sudo`,
le service `timelapse` peut le lire, personne d'autre.

Les commandes suivantes s'exécutent **sous l'utilisateur `timelapse`**, comme le fera le service.
Pour ne pas tout retaper, ajouter dans `~/.bashrc` de `pi` :

```bash
alias tl='sudo -u timelapse /opt/timelapse-cam/.venv/bin/timelapse'
```

### 5. Clé SSH vers le serveur web (pour `mode = scp`)

Une clé propre à l'utilisateur `timelapse`. Le mot de passe du serveur n'est demandé qu'une fois,
par `ssh-copy-id`.

```bash
sudo -u timelapse ssh-keygen -t ed25519 -N "" -f /var/lib/timelapse/.ssh/id_ed25519
sudo -u timelapse ssh-copy-id -i /var/lib/timelapse/.ssh/id_ed25519.pub utilisateur@serveur-web
sudo -u timelapse ssh utilisateur@serveur-web true   # doit répondre sans rien demander
```

### 6. Essais à la main

```bash
tl capture-test   # une photo : vérifier qu'elle est bonne
tl publier        # envoie la dernière photo sur le site
tl etat           # résumé : disque, dernière photo, vidéos
```

### 7. Services systemd

```bash
sudo cp systemd/timelapse-* /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now timelapse-capture.service timelapse-publier.timer timelapse-nuit.timer
```

## Au quotidien

```bash
tl etat                                         # tout va bien ?
journalctl -u timelapse-capture -f              # capture en direct
journalctl -u timelapse-nuit --since yesterday  # compte rendu de la nuit
systemctl list-timers 'timelapse*'              # prochains passages
tl video-jour 2026-12-03                        # refaire la vidéo d'un jour
sudo systemctl start timelapse-nuit             # lancer le traitement de nuit tout de suite
```

Mise à jour du programme :

```bash
cd /opt/timelapse-cam && git pull && sudo systemctl restart timelapse-capture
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

`web/exemple_page_webcam.php` est un exemple de page qui affiche la dernière photo et les
vidéos publiées (MP4, heure réelle de la dernière photo, vidéos de l'année). À recopier dans
une page de son site, en adaptant le chemin vers le dossier des fichiers publiés.

## Réglages utiles

- **Qualité / taille des vidéos** : `options_encodeur = -b:v 6M` (débit). 6 Mbit/s donne environ
  110 Mo pour une vidéo du jour de 2 min 30. Baisser si le site doit être léger.
- **Encodeur** : `h264_v4l2m2m` sur Pi 4 ; `libx264` partout ailleurs.
- **Images de nuit** : régler la caméra elle-même (mode nuit, LED infrarouges éteintes pour voir le ciel).

## Licence

MIT : libre d'utiliser, copier, modifier et redistribuer ce code, y compris dans un
autre projet, à condition de garder la mention du fichier `LICENSE`. Voir `LICENSE`.
