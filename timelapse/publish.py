"""Envoi des fichiers vers le site web (scp), ou copie dans un dossier local."""
from __future__ import annotations

import os
import shutil
import time
from pathlib import Path

from .common import log, run
from .config import Config


def send(cfg: Config, src: Path, name: str) -> bool:
    if cfg.mode == "aucun":
        return True
    if cfg.mode == "local":
        dest_dir = Path(cfg.destination)
        dest_dir.mkdir(parents=True, exist_ok=True)
        tmp = dest_dir / (name + ".part")
        shutil.copy2(src, tmp)
        os.replace(tmp, dest_dir / name)
        log.info("copié : %s -> %s", src.name, dest_dir / name)
        return True
    dest = cfg.destination.rstrip("/") + "/" + name
    cmd = ["scp", "-q", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", str(src), dest]
    res = run(cmd, timeout=1800)
    if res.returncode != 0:
        log.error("échec de l'envoi de %s vers %s : %s", src.name, dest, res.stderr.strip())
        return False
    log.info("envoyé : %s -> %s", src.name, dest)
    return True


def publish_latest(cfg: Config) -> bool:
    """Envoie la dernière photo (taille réelle + réduite). Refuse une photo trop vieille."""
    src = cfg.derniere
    if not src.exists():
        log.error("pas encore de dernière photo (%s)", src)
        return False
    age_min = (time.time() - src.stat().st_mtime) / 60
    if age_min > cfg.age_max_image_min:
        # On n'écrase pas le site avec une image figée : on signale le problème.
        log.error("la dernière photo date de %.0f min : capture arrêtée ? Rien n'est envoyé.", age_min)
        return False
    small = cfg.racine / "derniere_reduite.jpg"
    tmp = cfg.racine / "derniere_reduite.part.jpg"
    res = run([
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src),
        "-vf", f"scale='min({cfg.largeur_reduite},iw)':-2", "-q:v", "3", str(tmp),
    ], timeout=60)
    if res.returncode != 0:
        log.error("échec de la réduction de l'image : %s", res.stderr.strip())
        return False
    os.replace(tmp, small)
    ok = send(cfg, src, cfg.noms["derniere"])
    ok = send(cfg, small, cfg.noms["derniere_reduite"]) and ok
    return ok
