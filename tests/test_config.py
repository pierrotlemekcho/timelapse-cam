"""Tests de la lecture de configuration (timelapse/config.py).

Une config fausse doit donner un message clair tout de suite, pas une erreur
obscure au milieu de la nuit.
"""
import datetime as dt
from pathlib import Path

import pytest

from timelapse.config import ConfigError, load

RACINE_DEPOT = Path(__file__).resolve().parent.parent


def test_le_fichier_exemple_du_depot_est_valide():
    cfg = load(RACINE_DEPOT / "config.example.ini")
    assert cfg.intervalle_s == 10
    assert cfg.encodeur == "h264_v4l2m2m"
    assert cfg.options_encodeur == ["-b:v", "6M"]
    assert cfg.annee_heures == [dt.time(12, 0), dt.time(23, 0)]
    assert cfg.noms["jour"] == "video_1.mp4"


def test_fichier_absent(tmp_path):
    with pytest.raises(ConfigError, match="introuvable"):
        load(tmp_path / "nexiste_pas.ini")


def test_chemins_derives(cfg, tmp_path):
    assert cfg.photos == tmp_path / "disque" / "photos"
    assert cfg.day_dir(dt.date(2026, 3, 7)) == tmp_path / "disque" / "photos" / "2026" / "03" / "07"


def test_point_montage_vide_veut_dire_pas_de_controle(cfg):
    assert cfg.point_montage is None


# Pour tester une mauvaise valeur, on ne peut pas simplement ajouter une 2e ligne
# (configparser refuse les doublons) : on réécrit la ligne concernée dans le fichier.

def _config_modifiee(write_config, section, cle, valeur):
    path = write_config()
    lignes = path.read_text(encoding="utf-8").splitlines()
    dans_section, sortie = False, []
    for ligne in lignes:
        if ligne.startswith("["):
            dans_section = ligne.strip() == f"[{section}]"
        if dans_section and ligne.split("=")[0].strip() == cle:
            ligne = f"{cle} = {valeur}"
        sortie.append(ligne)
    path.write_text("\n".join(sortie), encoding="utf-8")
    return path


def test_heure_invalide(write_config):
    path = _config_modifiee(write_config, "videos", "annee_heures", "12h00")
    with pytest.raises(ConfigError, match="HH:MM"):
        load(path)


def test_entier_invalide(write_config):
    path = _config_modifiee(write_config, "camera", "intervalle_s", "dix")
    with pytest.raises(ConfigError, match="entier"):
        load(path)


def test_mode_de_publication_inconnu(write_config):
    path = _config_modifiee(write_config, "publication", "mode", "ftp")
    with pytest.raises(ConfigError, match="scp, local ou aucun"):
        load(path)


def test_scp_sans_destination(write_config):
    path = _config_modifiee(write_config, "publication", "mode", "scp")
    path = _config_modifiee(lambda: path, "publication", "destination", "")
    with pytest.raises(ConfigError, match="destination"):
        load(path)


def test_parametre_obligatoire_manquant(tmp_path):
    path = tmp_path / "config.ini"
    path.write_text("[camera]\nintervalle_s = 10\n", encoding="utf-8")
    with pytest.raises(ConfigError, match=r"\[camera\] url"):
        load(path)
