"""Lecture du fichier de configuration (format INI, module standard configparser)."""
from __future__ import annotations

import configparser
import datetime as dt
import shlex
from dataclasses import dataclass, field
from pathlib import Path

# Chemin par défaut : config.ini à la racine du dépôt (à côté de config.example.ini)
DEFAULT_CONFIG = Path(__file__).resolve().parent.parent / "config.ini"


class ConfigError(Exception):
    pass


@dataclass
class Config:
    # [camera]
    url: str
    intervalle_s: int
    delai_max_s: int
    # [stockage]
    racine: Path
    point_montage: Path | None
    espace_libre_min_go: float
    # [conservation]
    complet_jours: int
    allege_intervalle_s: int
    allege_jours: int
    videos_jour_jours: int
    # [videos]
    encodeur: str
    options_encodeur: list[str]
    jour_ips: int
    semaine_jours: int
    semaine_intervalle_s: int
    semaine_ips: int
    annee_heures: list[dt.time]
    annee_tolerance_min: int
    annee_ips: int
    rattrapage_jours: int
    # [publication]
    mode: str
    destination: str
    largeur_reduite: int
    age_max_image_min: int
    noms: dict[str, str] = field(default_factory=dict)

    # --- chemins dérivés -------------------------------------------------
    @property
    def photos(self) -> Path:
        return self.racine / "photos"

    @property
    def videos(self) -> Path:
        return self.racine / "videos"

    @property
    def selections(self) -> Path:
        return self.racine / "selections"

    @property
    def derniere(self) -> Path:
        return self.racine / "derniere.jpg"

    def day_dir(self, day: dt.date) -> Path:
        return self.photos / f"{day:%Y}" / f"{day:%m}" / f"{day:%d}"


def _parse_heures(texte: str) -> list[dt.time]:
    heures = []
    for morceau in texte.split(","):
        morceau = morceau.strip()
        if not morceau:
            continue
        try:
            h, m = morceau.split(":")
            heures.append(dt.time(int(h), int(m)))
        except ValueError as exc:
            raise ConfigError(f"heure invalide dans annee_heures : {morceau!r} (format HH:MM)") from exc
    return heures


def load(path: Path | str | None = None) -> Config:
    path = Path(path) if path else DEFAULT_CONFIG
    if not path.is_file():
        raise ConfigError(
            f"fichier de configuration introuvable : {path}\n"
            f"Copie config.example.ini en config.ini et adapte-le."
        )
    cp = configparser.ConfigParser(interpolation=None)
    cp.read(path, encoding="utf-8")

    def get(section, key, fallback=None):
        try:
            return cp.get(section, key)
        except (configparser.NoSectionError, configparser.NoOptionError):
            if fallback is None:
                raise ConfigError(f"paramètre manquant : [{section}] {key}")
            return fallback

    def getint(section, key, fallback=None):
        val = get(section, key, None if fallback is None else str(fallback))
        try:
            return int(val)
        except ValueError as exc:
            raise ConfigError(f"[{section}] {key} doit être un entier : {val!r}") from exc

    montage = get("stockage", "point_montage", "").strip()
    mode = get("publication", "mode", "aucun").strip().lower()
    if mode not in ("scp", "local", "aucun"):
        raise ConfigError("[publication] mode doit valoir scp, local ou aucun")

    noms = {
        "derniere": get("publication", "nom_derniere", "lastsnap.jpg"),
        "derniere_reduite": get("publication", "nom_derniere_reduite", "lastsnap1.jpg"),
        "jour": get("publication", "nom_jour", "video_1.mp4"),
        "semaine": get("publication", "nom_semaine", "semaine.mp4"),
        "annee": get("publication", "nom_annee", "annee_{heure}.mp4"),
    }

    cfg = Config(
        url=get("camera", "url"),
        intervalle_s=getint("camera", "intervalle_s", 10),
        delai_max_s=getint("camera", "delai_max_s", 20),
        racine=Path(get("stockage", "racine")),
        point_montage=Path(montage) if montage else None,
        espace_libre_min_go=float(get("stockage", "espace_libre_min_go", "20")),
        complet_jours=getint("conservation", "complet_jours", 30),
        allege_intervalle_s=getint("conservation", "allege_intervalle_s", 60),
        allege_jours=getint("conservation", "allege_jours", 365),
        videos_jour_jours=getint("conservation", "videos_jour_jours", 0),
        encodeur=get("videos", "encodeur", "h264_v4l2m2m"),
        options_encodeur=shlex.split(get("videos", "options_encodeur", "-b:v 6M")),
        jour_ips=getint("videos", "jour_ips", 60),
        semaine_jours=getint("videos", "semaine_jours", 7),
        semaine_intervalle_s=getint("videos", "semaine_intervalle_s", 60),
        semaine_ips=getint("videos", "semaine_ips", 60),
        annee_heures=_parse_heures(get("videos", "annee_heures", "12:00, 23:00")),
        annee_tolerance_min=getint("videos", "annee_tolerance_min", 15),
        annee_ips=getint("videos", "annee_ips", 20),
        rattrapage_jours=getint("videos", "rattrapage_jours", 30),
        mode=mode,
        destination=get("publication", "destination", ""),
        largeur_reduite=getint("publication", "largeur_reduite", 950),
        age_max_image_min=getint("publication", "age_max_image_min", 5),
        noms=noms,
    )
    if cfg.intervalle_s < 1:
        raise ConfigError("[camera] intervalle_s doit être >= 1")
    if cfg.mode != "aucun" and not cfg.destination:
        raise ConfigError("[publication] destination est obligatoire si mode n'est pas 'aucun'")
    return cfg
