"""Tests de la capture, de la publication et de la ligne de commande.

La « caméra » est une petite vidéo locale (fixture fausse_camera) : ffmpeg la lit
exactement comme il lirait le flux RTSP. Ces tests ont besoin de ffmpeg.
"""
import datetime as dt
import os
import time

import pytest

from timelapse import capture, publish
from timelapse.__main__ import main
from timelapse.config import load

from .conftest import needs_ffmpeg

# --- capture ------------------------------------------------------------------

@pytest.mark.ffmpeg
@needs_ffmpeg
def test_capture_une_photo(write_config, fausse_camera):
    cfg = load(write_config(url=str(fausse_camera)))
    maintenant = dt.datetime(2026, 12, 5, 21, 30, 10)
    photo = capture.capture_once(cfg, now=maintenant)
    assert photo == cfg.day_dir(maintenant.date()) / "20261205-213010.jpg"
    assert photo.read_bytes()[:2] == b"\xff\xd8"           # signature d'un fichier JPEG
    assert cfg.derniere.stat().st_ino == photo.stat().st_ino  # derniere.jpg = lien vers elle


@pytest.mark.ffmpeg
@needs_ffmpeg
def test_capture_meme_seconde_deux_fois(write_config, fausse_camera):
    # passage à l'heure d'hiver : 2h30 arrive deux fois dans la nuit
    cfg = load(write_config(url=str(fausse_camera)))
    t = dt.datetime(2026, 10, 25, 2, 30, 0)
    p1 = capture.capture_once(cfg, now=t)
    p2 = capture.capture_once(cfg, now=t)
    assert p1.name == "20261025-023000.jpg"
    assert p2.name == "20261025-023000-b.jpg"


@pytest.mark.ffmpeg
@needs_ffmpeg
def test_camera_injoignable(write_config, caplog):
    # port 9 sur la machine locale : personne n'écoute, connexion refusée tout de suite
    cfg = load(write_config(url="rtsp://pierre:secret@127.0.0.1:9/profile1"))
    assert capture.capture_once(cfg) is None
    assert not list(cfg.photos.rglob("*.part"))   # pas de fichier à moitié écrit
    assert "échec de capture" in caplog.text        # le problème est bien signalé…
    assert "secret" not in caplog.text              # …sans jamais journaliser le mot de passe


def test_disque_absent_rien_n_est_ecrit(cfg, tmp_path):
    from timelapse.common import StorageError
    cfg.point_montage = tmp_path / "disque"         # existe mais n'est pas monté
    with pytest.raises(StorageError):
        capture.capture_once(cfg)
    assert not cfg.photos.exists()


# --- publication --------------------------------------------------------------

def test_envoi_local(cfg, jpg, tmp_path):
    assert publish.send(cfg, jpg, "lastsnap.jpg")
    assert (tmp_path / "web" / "lastsnap.jpg").read_bytes() == jpg.read_bytes()


def test_mode_aucun_ne_fait_rien(cfg, jpg, tmp_path):
    cfg.mode = "aucun"
    assert publish.send(cfg, jpg, "lastsnap.jpg")
    assert not (tmp_path / "web").exists()


def test_photo_trop_vieille_pas_publiee(cfg, jpg, tmp_path):
    cfg.racine.mkdir(parents=True)
    os.link(jpg, cfg.derniere)
    il_y_a_20min = time.time() - 20 * 60
    os.utime(cfg.derniere, (il_y_a_20min, il_y_a_20min))
    assert publish.publish_latest(cfg) is False
    assert not (tmp_path / "web").exists()


def test_pas_encore_de_photo(cfg):
    assert publish.publish_latest(cfg) is False


@pytest.mark.ffmpeg
@needs_ffmpeg
def test_publication_photo_et_version_reduite(cfg, vrai_jpg, tmp_path):
    import subprocess
    cfg.racine.mkdir(parents=True)
    os.link(vrai_jpg, cfg.derniere)
    assert publish.publish_latest(cfg)
    reduite = tmp_path / "web" / "lastsnap1.jpg"
    largeur = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=width", "-of", "csv=p=0", str(reduite)],
        capture_output=True, text=True, check=True).stdout
    assert int(largeur) == 160          # largeur_reduite de la config de test
    assert (tmp_path / "web" / "lastsnap.jpg").exists()


# --- ligne de commande --------------------------------------------------------

def test_commande_etat(write_config, capsys):
    assert main(["--config", str(write_config()), "etat"]) == 0
    assert "Dernière photo  : aucune" in capsys.readouterr().out


def test_commande_config_absente(tmp_path):
    assert main(["--config", str(tmp_path / "absent.ini"), "etat"]) == 2


def test_mot_de_passe_masque_meme_en_mode_detaille(write_config, caplog):
    # En mode -v (DEBUG), chaque commande ffmpeg est écrite dans les logs.
    # L'URL de la caméra ne doit jamais y apparaître avec son mot de passe.
    import logging
    caplog.set_level(logging.DEBUG, logger="timelapse")
    cfg = load(write_config(url="rtsp://pierre:secret@127.0.0.1:9/profile1"))
    capture.capture_once(cfg)
    assert "rtsp://***@127.0.0.1:9/profile1" in caplog.text
    assert "secret" not in caplog.text
