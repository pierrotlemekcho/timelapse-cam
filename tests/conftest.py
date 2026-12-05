"""Outils partagés par tous les tests.

pytest lit ce fichier automatiquement. Les fonctions marquées @pytest.fixture sont des
« fixtures » : un test qui a un paramètre du même nom les reçoit toutes prêtes.
Exemple : `def test_x(cfg): ...` reçoit une configuration fraîche, dans un dossier
temporaire qui lui est propre (`tmp_path`, fourni par pytest et effacé ensuite).
"""
from __future__ import annotations

import datetime as dt
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from timelapse.config import load

# Test « marqué ffmpeg » : sauté automatiquement si ffmpeg n'est pas installé.
needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg absent")

CONFIG_MODELE = """
[camera]
url = {url}
intervalle_s = 10
delai_max_s = 10

[stockage]
racine = {racine}
point_montage =
espace_libre_min_go = 0

[conservation]
complet_jours = 30
allege_intervalle_s = 60
allege_jours = 365
videos_jour_jours = 0

[videos]
encodeur = libx264
options_encodeur = -crf 35 -preset ultrafast
jour_ips = 60
semaine_jours = 7
semaine_intervalle_s = 60
semaine_ips = 60
annee_heures = 12:00, 23:00
annee_tolerance_min = 15
annee_ips = 20
rattrapage_jours = 30

[publication]
mode = local
destination = {web}
largeur_reduite = 160
age_max_image_min = 5
"""


@pytest.fixture
def write_config(tmp_path):
    """Renvoie une fonction qui écrit un config.ini (avec des modifications éventuelles)."""
    def _write(url="rtsp://exemple/profile1", extra: str = "") -> Path:
        texte = CONFIG_MODELE.format(url=url, racine=tmp_path / "disque", web=tmp_path / "web")
        path = tmp_path / "config.ini"
        path.write_text(texte + extra, encoding="utf-8")
        return path
    return _write


@pytest.fixture
def cfg(write_config):
    """Configuration de test prête à l'emploi."""
    return load(write_config())


@pytest.fixture
def jpg(tmp_path) -> Path:
    """Un faux fichier photo : suffisant quand seul le nom compte (pas de ffmpeg)."""
    p = tmp_path / "faux.jpg"
    p.write_bytes(b"pas vraiment un jpeg")
    return p


@pytest.fixture
def vrai_jpg(tmp_path) -> Path:
    """Une vraie petite image JPEG, fabriquée par ffmpeg (mire de test 320x180)."""
    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg absent")
    p = tmp_path / "vrai.jpg"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x180",
                    "-frames:v", "1", str(p)], check=True)
    return p


@pytest.fixture
def fausse_camera(tmp_path) -> Path:
    """Une petite vidéo locale qui joue le rôle de la caméra : ffmpeg la lit comme un flux."""
    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg absent")
    p = tmp_path / "camera.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x180:rate=5",
                    "-t", "2", str(p)], check=True)
    return p


def ajouter_photos(cfg, day: dt.date, pas_s: int, source: Path,
                   debut=dt.time(0, 0), fin: dt.time | None = None) -> list[Path]:
    """Remplit le dossier d'un jour avec des photos toutes les `pas_s` secondes.

    Les photos sont des liens physiques vers `source` : des milliers de « photos »
    ne coûtent presque rien en place ni en temps.
    """
    d = cfg.day_dir(day)
    d.mkdir(parents=True, exist_ok=True)
    t = dt.datetime.combine(day, debut)
    stop = dt.datetime.combine(day, fin) if fin else dt.datetime.combine(day + dt.timedelta(days=1), dt.time())
    faites = []
    while t < stop:
        p = d / f"{t:%Y%m%d-%H%M%S}.jpg"
        os.link(source, p)
        faites.append(p)
        t += dt.timedelta(seconds=pas_s)
    return faites
