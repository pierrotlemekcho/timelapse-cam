"""Fonctions partagées : liste des photos, contrôle du disque, appels à ffmpeg."""
from __future__ import annotations

import datetime as dt
import logging
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from .config import Config

log = logging.getLogger("timelapse")

# 20261203-231510.jpg (suffixe facultatif -b en cas de doublon, ex. changement d'heure)
PHOTO_RE = re.compile(r"^(\d{8})-(\d{6})(?:-[a-z])?\.jpg$")


class StorageError(Exception):
    pass


def photo_time(path: Path) -> dt.datetime | None:
    m = PHOTO_RE.match(path.name)
    if not m:
        return None
    try:
        return dt.datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S")
    except ValueError:
        return None


def list_day(cfg: Config, day: dt.date) -> list[tuple[dt.datetime, Path]]:
    """Photos d'une journée, triées par heure de prise de vue."""
    d = cfg.day_dir(day)
    if not d.is_dir():
        return []
    out = []
    for p in d.iterdir():
        t = photo_time(p)
        if t is not None:
            out.append((t, p))
    out.sort()
    return out


def days_with_photos(cfg: Config) -> list[dt.date]:
    """Jours pour lesquels un dossier photos/AAAA/MM/JJ existe."""
    days = []
    if not cfg.photos.is_dir():
        return days
    for y in cfg.photos.iterdir():
        if not (y.is_dir() and y.name.isdigit()):
            continue
        for m in y.iterdir():
            if not (m.is_dir() and m.name.isdigit()):
                continue
            for d in m.iterdir():
                if d.is_dir() and d.name.isdigit():
                    try:
                        days.append(dt.date(int(y.name), int(m.name), int(d.name)))
                    except ValueError:
                        pass
    days.sort()
    return days


def one_per_bucket(photos: list[tuple[dt.datetime, Path]], seconds: int) -> list[tuple[dt.datetime, Path]]:
    """Garde la première photo de chaque tranche de `seconds` secondes."""
    out, last_bucket = [], None
    for t, p in photos:
        bucket = int(t.timestamp()) // seconds
        if bucket != last_bucket:
            out.append((t, p))
            last_bucket = bucket
    return out


def check_storage(cfg: Config) -> None:
    """Refuse d'écrire si le disque USB n'est pas monté ou s'il est presque plein.

    Sans ce contrôle, un disque débranché ferait écrire les photos sur la carte SD.
    """
    if cfg.point_montage is not None and not os.path.ismount(cfg.point_montage):
        raise StorageError(f"{cfg.point_montage} n'est pas monté (disque USB absent ?)")
    cfg.racine.mkdir(parents=True, exist_ok=True)
    libre_go = shutil.disk_usage(cfg.racine).free / 1e9
    if libre_go < cfg.espace_libre_min_go:
        raise StorageError(
            f"espace libre insuffisant sur {cfg.racine} : {libre_go:.1f} Go "
            f"(minimum {cfg.espace_libre_min_go} Go)"
        )


def link_or_copy(src: Path, dst: Path) -> None:
    """Pose dst comme lien physique vers src (pas de place en plus), sinon copie. Atomique."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".part")
    if tmp.exists():
        tmp.unlink()
    try:
        os.link(src, tmp)
    except OSError:
        shutil.copy2(src, tmp)
    os.replace(tmp, dst)


# rtsp://utilisateur:motdepasse@machine  ->  rtsp://***@machine
# Va jusqu'au dernier @ avant le premier / : un mot de passe peut contenir un @.
_IDENTIFIANTS_RE = re.compile(r"(\w+://)[^/\s]+@")


def masquer(texte: str) -> str:
    """Retire l'utilisateur et le mot de passe des URL avant de les écrire dans les logs."""
    return _IDENTIFIANTS_RE.sub(r"\1***@", texte)


def run(cmd: list[str], timeout: int | None = None) -> subprocess.CompletedProcess:
    log.debug("exécution : %s", masquer(" ".join(cmd)))
    # check=False : un code de retour non nul n'est pas une exception, l'appelant le teste
    return subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=timeout)


def encode_video(cfg: Config, frames: list[Path], fps: int, out: Path) -> bool:
    """Assemble les images en vidéo MP4 H.264. Écrit dans un fichier temporaire puis renomme."""
    if not frames:
        log.warning("aucune image pour %s, vidéo non créée", out.name)
        return False
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp_out = out.with_name(out.stem + ".part.mp4")
    with tempfile.TemporaryDirectory(prefix="timelapse-", dir=cfg.racine) as tmpdir:
        # liens numérotés 000001.jpg, 000002.jpg… pour l'entrée image2 de ffmpeg
        for i, f in enumerate(frames, 1):
            os.symlink(f.resolve(), Path(tmpdir) / f"{i:06d}.jpg")
        cmd = [
            "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
            "-framerate", str(fps), "-i", str(Path(tmpdir) / "%06d.jpg"),
            # dimensions paires + format compatible avec tous les navigateurs
            "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2,format=yuv420p",
            "-c:v", cfg.encodeur, *cfg.options_encodeur,
            "-movflags", "+faststart", "-an",
            str(tmp_out),
        ]
        log.info("encodage %s : %d images à %d i/s (%s)", out.name, len(frames), fps, cfg.encodeur)
        res = run(cmd)
    if res.returncode != 0:
        log.error("échec ffmpeg pour %s :\n%s", out.name, res.stderr.strip()[-2000:])
        tmp_out.unlink(missing_ok=True)
        return False
    os.replace(tmp_out, out)
    log.info("vidéo prête : %s (%.1f Mo)", out, out.stat().st_size / 1e6)
    return True
