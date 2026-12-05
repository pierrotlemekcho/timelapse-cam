"""Allègement et suppression des vieilles photos, pour que le disque ne se remplisse pas.

- photos de moins de `complet_jours` jours : toutes gardées (une toutes les 10 s) ;
- ensuite, jusqu'à `allege_jours` jours : une photo par `allege_intervalle_s` ;
- au-delà : le dossier du jour est supprimé.
Les photos retenues pour les vidéos de l'année (dossier selections/) ne sont jamais touchées.
"""
from __future__ import annotations

import datetime as dt
import shutil
import time

from .common import days_with_photos, list_day, log, one_per_bucket
from .config import Config

MARQUE_ALLEGE = ".allege"


def cleanup(cfg: Config, today: dt.date | None = None) -> None:
    today = today or dt.date.today()
    supprimes = alleges = photos_effacees = 0
    for day in days_with_photos(cfg):
        age = (today - day).days
        d = cfg.day_dir(day)
        if age > cfg.allege_jours:
            shutil.rmtree(d)
            supprimes += 1
        elif age > cfg.complet_jours and not (d / MARQUE_ALLEGE).exists():
            photos = list_day(cfg, day)
            garder = {p for _, p in one_per_bucket(photos, cfg.allege_intervalle_s)}
            for _, p in photos:
                if p not in garder:
                    p.unlink()
                    photos_effacees += 1
            (d / MARQUE_ALLEGE).touch()
            alleges += 1

    # vidéos du jour : 0 = on garde tout
    if cfg.videos_jour_jours > 0:
        limite = today - dt.timedelta(days=cfg.videos_jour_jours)
        for v in (cfg.videos / "jour").glob("*/*.mp4"):
            try:
                day = dt.datetime.strptime(v.stem, "%Y%m%d").date()
            except ValueError:
                continue
            if day < limite:
                v.unlink()
                log.info("vidéo supprimée : %s", v.name)

    # fichiers temporaires abandonnés (coupure pendant une écriture)
    seuil = time.time() - 3600
    for p in cfg.racine.rglob("*.part*"):
        if p.is_file() and p.stat().st_mtime < seuil:
            p.unlink()

    # dossiers mois / année vides
    if cfg.photos.is_dir():
        for d in sorted(cfg.photos.glob("*/*"), reverse=True) + sorted(cfg.photos.glob("*"), reverse=True):
            if d.is_dir() and not any(d.iterdir()):
                d.rmdir()

    log.info("nettoyage : %d jour(s) supprimé(s), %d jour(s) allégé(s), %d photo(s) effacée(s)",
             supprimes, alleges, photos_effacees)
