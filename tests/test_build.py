"""Tests de la fabrication des vidéos (timelapse/build.py).

Encoder de vraies vidéos est lent. Pour tester la LOGIQUE (quelles images, quels jours,
quels fichiers), on remplace temporairement encode_video par une fausse version qui
note ce qu'on lui demande : c'est le rôle de `monkeypatch` (fixture fournie par pytest,
tout est remis en place à la fin du test).
Un seul test, marqué ffmpeg, encode pour de vrai de bout en bout.
"""
import datetime as dt

import pytest

from timelapse import build

from .conftest import ajouter_photos, needs_ffmpeg

AUJOURDHUI = dt.date(2026, 12, 5)
HIER = AUJOURDHUI - dt.timedelta(days=1)


@pytest.fixture
def faux_encodeur(monkeypatch):
    """Remplace encode_video ; renvoie la liste des appels reçus."""
    appels = []

    def faux(cfg, frames, fps, out):
        appels.append({"nom": out.name, "images": list(frames), "ips": fps})
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"fausse video")
        return True

    monkeypatch.setattr(build, "encode_video", faux)
    return appels


# --- sélections annuelles -----------------------------------------------------

def test_selection_prend_la_photo_la_plus_proche(cfg):
    # Ici chaque photo doit avoir un contenu différent (son propre nom),
    # sinon on ne pourrait pas savoir laquelle a été choisie.
    d = cfg.day_dir(HIER)
    d.mkdir(parents=True)
    for minutes in range(0, 24 * 60, 7):              # une photo toutes les 7 min
        nom = f"{HIER:%Y%m%d}-{minutes // 60:02d}{minutes % 60:02d}00.jpg"
        (d / nom).write_text(nom)
    build.update_selections(cfg, AUJOURDHUI)
    midi = cfg.selections / "annee_12h00" / f"{HIER:%Y%m%d}.jpg"
    # 12:00 n'existe pas ; les voisines sont 11:54 (-6 min) et 12:01 (+1 min)
    assert midi.read_text() == f"{HIER:%Y%m%d}-120100.jpg"


def test_selection_refusee_hors_tolerance(cfg, jpg):
    # photos seulement le matin : rien à moins de 15 min de midi ni de 23 h
    ajouter_photos(cfg, HIER, 600, jpg, fin=dt.time(10, 0))
    build.update_selections(cfg, AUJOURDHUI)
    assert not list(cfg.selections.glob("*/*.jpg"))


def test_pas_de_selection_pour_aujourdhui(cfg, jpg):
    # la journée n'est pas finie : la photo de 23 h n'existe pas encore
    ajouter_photos(cfg, AUJOURDHUI, 600, jpg)
    build.update_selections(cfg, AUJOURDHUI)
    assert not list(cfg.selections.glob("*/*.jpg"))


# --- vidéos du jour et rattrapage ---------------------------------------------

def test_video_du_jour_avec_toutes_les_photos(cfg, jpg, faux_encodeur):
    ajouter_photos(cfg, HIER, 10, jpg)
    faits = build.build_days(cfg, AUJOURDHUI)
    assert faits == [HIER]
    assert faux_encodeur[0]["nom"] == f"{HIER:%Y%m%d}.mp4"
    assert len(faux_encodeur[0]["images"]) == 8640
    assert faux_encodeur[0]["ips"] == 60


def test_rattrapage_des_jours_manquants(cfg, jpg, faux_encodeur):
    for n in (1, 2, 3):
        ajouter_photos(cfg, AUJOURDHUI - dt.timedelta(days=n), 3600, jpg)
    # le jour J-2 a déjà sa vidéo : seuls J-1 et J-3 doivent être faits
    deja = build.day_video_path(cfg, AUJOURDHUI - dt.timedelta(days=2))
    deja.parent.mkdir(parents=True)
    deja.write_bytes(b"existe")
    faits = build.build_days(cfg, AUJOURDHUI)
    assert faits == [AUJOURDHUI - dt.timedelta(days=3), HIER]


def test_rattrapage_limite_dans_le_temps(cfg, jpg, faux_encodeur):
    ajouter_photos(cfg, AUJOURDHUI - dt.timedelta(days=31), 3600, jpg)
    assert build.build_days(cfg, AUJOURDHUI) == []


def test_pas_de_video_pour_la_journee_en_cours(cfg, jpg, faux_encodeur):
    ajouter_photos(cfg, AUJOURDHUI, 3600, jpg)
    assert build.build_days(cfg, AUJOURDHUI) == []


# --- semaine ------------------------------------------------------------------

def test_semaine_une_image_par_minute_sur_7_jours(cfg, jpg, faux_encodeur):
    for n in range(1, 9):   # 8 jours de photos ; seuls les 7 derniers comptent
        ajouter_photos(cfg, AUJOURDHUI - dt.timedelta(days=n), 30, jpg)
    ajouter_photos(cfg, AUJOURDHUI, 30, jpg, fin=dt.time(8, 0))  # aujourd'hui : ignoré
    build.build_week(cfg, AUJOURDHUI)
    images = faux_encodeur[0]["images"]
    assert len(images) == 7 * 1440
    assert images[0].name.startswith(f"{AUJOURDHUI - dt.timedelta(days=7):%Y%m%d}-000000")
    assert images[-1].name.startswith(f"{HIER:%Y%m%d}-235900")


# --- année --------------------------------------------------------------------

def test_annee_glissante_et_archive(cfg, jpg, faux_encodeur):
    for n in range(1, 401, 20):  # un jour tous les 20 jours sur 400 jours
        ajouter_photos(cfg, AUJOURDHUI - dt.timedelta(days=n), 3600, jpg)
    build.update_selections(cfg, AUJOURDHUI)
    publies = build.build_years(cfg, AUJOURDHUI)

    appels = {a["nom"]: a for a in faux_encodeur}
    # glissante : seulement les jours des 365 derniers jours
    jours_365 = [n for n in range(1, 401, 20) if n <= 365]
    assert len(appels["annee_12h00.mp4"]["images"]) == len(jours_365)
    # archive : seulement l'année civile d'hier (2026)
    jours_2026 = [n for n in range(1, 401, 20) if (AUJOURDHUI - dt.timedelta(days=n)).year == 2026]
    assert len(appels["2026_12h00.mp4"]["images"]) == len(jours_2026)
    assert sorted(nom for _, nom in publies) == ["annee_12h00.mp4", "annee_23h00.mp4"]


def test_le_1er_janvier_finalise_l_annee_ecoulee(cfg, jpg, faux_encodeur):
    nouvel_an = dt.date(2027, 1, 1)
    ajouter_photos(cfg, dt.date(2026, 12, 31), 3600, jpg)
    build.update_selections(cfg, nouvel_an)
    build.build_years(cfg, nouvel_an)
    assert "2026_12h00.mp4" in {a["nom"] for a in faux_encodeur}


# --- la nuit complète ---------------------------------------------------------

def test_nuit_publie_les_bons_noms(cfg, jpg, faux_encodeur):
    for n in range(1, 4):
        ajouter_photos(cfg, AUJOURDHUI - dt.timedelta(days=n), 600, jpg)
    assert build.nightly(cfg, today=AUJOURDHUI)
    publies = sorted(p.name for p in (cfg.racine.parent / "web").iterdir())
    assert publies == ["annee_12h00.mp4", "annee_23h00.mp4", "semaine.mp4", "video_1.mp4"]


@pytest.mark.ffmpeg
@needs_ffmpeg
def test_vraie_video(cfg, vrai_jpg):
    """De bout en bout avec le vrai ffmpeg : la vidéo existe et dure ce qu'on attend."""
    import subprocess
    ajouter_photos(cfg, HIER, 600, vrai_jpg)          # 144 images
    assert build.build_days(cfg, AUJOURDHUI) == [HIER]
    video = build.day_video_path(cfg, HIER)
    duree = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
        capture_output=True, text=True, check=True).stdout
    assert float(duree) == pytest.approx(144 / 60, abs=0.1)   # 144 images à 60 i/s
    assert not list(cfg.racine.glob("timelapse-*"))           # dossier temporaire effacé
