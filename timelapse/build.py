"""Fabrication des vidéos : jour (avec rattrapage), semaine glissante, année glissante + archives annuelles."""
from __future__ import annotations

import datetime as dt
from pathlib import Path

from . import publish
from .common import (
    check_storage,
    days_with_photos,
    encode_video,
    link_or_copy,
    list_day,
    log,
    one_per_bucket,
)
from .config import Config


def heure_tag(t: dt.time) -> str:
    return f"{t:%H}h{t:%M}"


# --- sélection d'une photo par jour pour les vidéos de l'année ---------------

def update_selections(cfg: Config, today: dt.date) -> int:
    """Pour chaque jour passé et chaque heure de annee_heures, garde la photo la plus proche.

    La photo est conservée par lien physique dans selections/annee_HHhMM/AAAAMMJJ.jpg :
    elle survit à l'allègement et à la suppression des photos d'origine.
    """
    n = 0
    tol = dt.timedelta(minutes=cfg.annee_tolerance_min)
    for day in days_with_photos(cfg):
        if day >= today:
            continue
        photos = None
        for h in cfg.annee_heures:
            dst = cfg.selections / f"annee_{heure_tag(h)}" / f"{day:%Y%m%d}.jpg"
            if dst.exists():
                continue
            if photos is None:
                photos = list_day(cfg, day)
            if not photos:
                break
            cible = dt.datetime.combine(day, h)
            t, p = min(photos, key=lambda tp: abs(tp[0] - cible))
            if abs(t - cible) <= tol:
                link_or_copy(p, dst)
                n += 1
    if n:
        log.info("%d photo(s) ajoutée(s) aux sélections annuelles", n)
    return n


def selection_frames(cfg: Config, h: dt.time, debut: dt.date, fin: dt.date) -> list[Path]:
    d = cfg.selections / f"annee_{heure_tag(h)}"
    if not d.is_dir():
        return []
    frames = []
    for p in sorted(d.glob("*.jpg")):
        try:
            day = dt.datetime.strptime(p.stem, "%Y%m%d").date()
        except ValueError:
            continue
        if debut <= day <= fin:
            frames.append(p)
    return frames


# --- vidéos ---------------------------------------------------------------

def day_video_path(cfg: Config, day: dt.date) -> Path:
    return cfg.videos / "jour" / f"{day:%Y}" / f"{day:%Y%m%d}.mp4"


def build_days(cfg: Config, today: dt.date) -> list[dt.date]:
    """Fabrique les vidéos des jours passés qui n'en ont pas encore (rattrapage automatique)."""
    faits = []
    limite = today - dt.timedelta(days=cfg.rattrapage_jours)
    for day in days_with_photos(cfg):
        if not (limite <= day < today):
            continue
        out = day_video_path(cfg, day)
        if out.exists():
            continue
        frames = [p for _, p in list_day(cfg, day)]
        if encode_video(cfg, frames, cfg.jour_ips, out):
            faits.append(day)
    return faits


def latest_day_video(cfg: Config) -> Path | None:
    vids = sorted((cfg.videos / "jour").glob("*/*.mp4"))
    vids = [v for v in vids if ".part" not in v.name]
    return vids[-1] if vids else None


def build_week(cfg: Config, today: dt.date) -> Path | None:
    photos = []
    for k in range(cfg.semaine_jours, 0, -1):
        photos += list_day(cfg, today - dt.timedelta(days=k))
    frames = [p for _, p in one_per_bucket(photos, cfg.semaine_intervalle_s)]
    out = cfg.videos / "semaine.mp4"
    return out if encode_video(cfg, frames, cfg.semaine_ips, out) else None


def build_years(cfg: Config, today: dt.date) -> list[tuple[Path, str]]:
    """Vidéo glissante sur 365 jours (pour le site) + vidéo de l'année civile en cours (archive)."""
    a_publier = []
    hier = today - dt.timedelta(days=1)
    for h in cfg.annee_heures:
        tag = heure_tag(h)
        # glissante : les 365 derniers jours
        frames = selection_frames(cfg, h, today - dt.timedelta(days=365), hier)
        out = cfg.videos / f"annee_{tag}.mp4"
        if encode_video(cfg, frames, cfg.annee_ips, out):
            a_publier.append((out, cfg.noms["annee"].format(heure=tag)))
        # archive : année civile d'hier (le 1er janvier, cela finalise l'année écoulée)
        an = hier.year
        frames = selection_frames(cfg, h, dt.date(an, 1, 1), dt.date(an, 12, 31))
        encode_video(cfg, frames, cfg.annee_ips, cfg.videos / "annee" / f"{an}_{tag}.mp4")
    return a_publier


def nightly(cfg: Config, today: dt.date | None = None) -> bool:
    today = today or dt.date.today()
    check_storage(cfg)
    ok = True
    update_selections(cfg, today)

    build_days(cfg, today)
    last = latest_day_video(cfg)
    if last is not None:
        ok = publish.send(cfg, last, cfg.noms["jour"]) and ok

    week = build_week(cfg, today)
    if week is not None:
        ok = publish.send(cfg, week, cfg.noms["semaine"]) and ok

    for path, name in build_years(cfg, today):
        ok = publish.send(cfg, path, name) and ok
    return ok
