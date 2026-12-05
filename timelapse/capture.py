"""Prise de vue en continu depuis la caméra IP (flux RTSP), via ffmpeg.

À chaque prise, ffmpeg ouvre le flux, récupère une seule image fraîche et se ferme :
pas d'image en retard dans un tampon, et une caméra qui décroche n'arrête pas la boucle.
"""
from __future__ import annotations

import datetime as dt
import os
import subprocess
import time
from pathlib import Path

from .common import StorageError, check_storage, link_or_copy, log, masquer, run
from .config import Config


def grab(cfg: Config, target: Path) -> bool:
    tmp = target.with_name(target.name + ".part")
    cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y"]
    if cfg.url.startswith("rtsp://"):
        cmd += ["-rtsp_transport", "tcp"]
    cmd += ["-i", cfg.url, "-frames:v", "1", "-q:v", "2", "-f", "mjpeg", str(tmp)]
    try:
        res = run(cmd, timeout=cfg.delai_max_s)
    except subprocess.TimeoutExpired:
        log.warning("caméra : pas d'image en %d s", cfg.delai_max_s)
        tmp.unlink(missing_ok=True)
        return False
    if res.returncode != 0 or not tmp.exists() or tmp.stat().st_size == 0:
        # ffmpeg peut recopier l'URL dans son message : on masque le mot de passe
        lignes = res.stderr.strip().splitlines()
        log.warning("caméra : échec de capture (%s)", masquer(lignes[-1]) if lignes else "raison inconnue")
        tmp.unlink(missing_ok=True)
        return False
    os.replace(tmp, target)
    return True


def capture_once(cfg: Config, now: dt.datetime | None = None) -> Path | None:
    now = now or dt.datetime.now()
    check_storage(cfg)
    day_dir = cfg.day_dir(now.date())
    day_dir.mkdir(parents=True, exist_ok=True)
    base = f"{now:%Y%m%d-%H%M%S}"
    target = day_dir / f"{base}.jpg"
    if target.exists():  # ex. heure répétée au passage à l'heure d'hiver
        target = day_dir / f"{base}-b.jpg"
    if not grab(cfg, target):
        return None
    link_or_copy(target, cfg.derniere)
    return target


def loop(cfg: Config) -> None:
    log.info("capture démarrée : une image toutes les %d s dans %s", cfg.intervalle_s, cfg.photos)
    echecs = 0
    while True:
        # cadence calée sur l'horloge (…:00, :10, :20…) pour des intervalles réguliers
        attente = cfg.intervalle_s - (time.time() % cfg.intervalle_s)
        time.sleep(attente)
        try:
            ok = capture_once(cfg) is not None
        except StorageError as exc:
            log.error("stockage : %s", exc)
            ok = False
            time.sleep(60)
        except OSError as exc:
            log.error("erreur d'écriture : %s", exc)
            ok = False
        if ok:
            if echecs:
                log.info("capture rétablie après %d échec(s)", echecs)
            echecs = 0
        else:
            echecs += 1
            if echecs in (6, 60, 360) or echecs % 1000 == 0:
                log.error("%d échecs de capture consécutifs", echecs)
