"""Tests des fonctions de base (timelapse/common.py).

Ce sont des « tests unitaires » : chacun vérifie une petite chose, vite, sans caméra.
Lecture d'un test : on PRÉPARE des données, on APPELLE la fonction, on VÉRIFIE avec `assert`.
"""
import datetime as dt
from pathlib import Path

import pytest

from timelapse.common import (
    StorageError,
    check_storage,
    days_with_photos,
    link_or_copy,
    one_per_bucket,
    photo_time,
)

from .conftest import ajouter_photos

# --- photo_time : lire l'heure dans le nom du fichier -------------------------

def test_photo_time_nom_normal():
    assert photo_time(Path("20261203-231510.jpg")) == dt.datetime(2026, 12, 3, 23, 15, 10)


def test_photo_time_suffixe_doublon():
    # au passage à l'heure d'hiver, la même heure revient : le 2e fichier prend « -b »
    assert photo_time(Path("20261025-023000-b.jpg")) == dt.datetime(2026, 10, 25, 2, 30, 0)


# parametrize : le même test, lancé une fois pour chaque valeur de la liste
@pytest.fixture(params=[
    "lastsnap.jpg",              # pas un nom de photo
    "20261203-231510.jpeg",      # mauvaise extension
    "20261203-231510.jpg.part",  # fichier en cours d'écriture
    "20261332-231510.jpg",       # 13e mois : date impossible
    "20260230-120000.jpg",       # 30 février
])
def nom_invalide(request):
    return request.param


def test_photo_time_refuse_les_noms_invalides(nom_invalide):
    assert photo_time(Path(nom_invalide)) is None


# --- one_per_bucket : une photo par tranche de temps --------------------------

def _photos(debut, pas_s, n):
    return [(debut + dt.timedelta(seconds=i * pas_s), Path(f"p{i}.jpg")) for i in range(n)]


def test_une_par_minute_a_partir_de_photos_toutes_les_10s():
    photos = _photos(dt.datetime(2026, 1, 1, 12, 0, 0), 10, 18)  # 3 minutes
    gardees = one_per_bucket(photos, 60)
    assert [p.name for _, p in gardees] == ["p0.jpg", "p6.jpg", "p12.jpg"]


def test_one_per_bucket_liste_vide():
    assert one_per_bucket([], 60) == []


def test_one_per_bucket_garde_tout_si_tranche_plus_petite_que_le_pas():
    photos = _photos(dt.datetime(2026, 1, 1), 60, 5)
    assert one_per_bucket(photos, 10) == photos


# --- days_with_photos : retrouver les jours stockés ---------------------------

def test_days_with_photos_ignore_les_dossiers_parasites(cfg, jpg):
    ajouter_photos(cfg, dt.date(2026, 12, 1), 3600, jpg)
    ajouter_photos(cfg, dt.date(2026, 11, 30), 3600, jpg)
    (cfg.photos / "2026" / "02" / "30").mkdir(parents=True)   # date impossible
    (cfg.photos / "2026" / "12" / "notes").mkdir()             # pas un numéro
    (cfg.photos / "lisez-moi.txt").write_text("x")
    assert days_with_photos(cfg) == [dt.date(2026, 11, 30), dt.date(2026, 12, 1)]


def test_days_with_photos_sans_dossier(cfg):
    assert days_with_photos(cfg) == []


# --- check_storage : ne jamais écrire sur la carte SD par erreur --------------

def test_check_storage_refuse_un_disque_non_monte(cfg, tmp_path):
    cfg.point_montage = tmp_path  # un simple dossier, pas un point de montage
    with pytest.raises(StorageError, match="pas monté"):
        check_storage(cfg)


def test_check_storage_refuse_un_disque_plein(cfg):
    cfg.espace_libre_min_go = 10**9  # un milliard de Go : impossible à satisfaire
    with pytest.raises(StorageError, match="espace libre"):
        check_storage(cfg)


def test_check_storage_accepte_et_cree_la_racine(cfg):
    check_storage(cfg)
    assert cfg.racine.is_dir()


# --- link_or_copy : lien physique atomique ------------------------------------

def test_link_or_copy_cree_un_lien_physique(tmp_path, jpg):
    dst = tmp_path / "sous" / "dossier" / "copie.jpg"
    link_or_copy(jpg, dst)
    assert dst.read_bytes() == jpg.read_bytes()
    # même « inode » = même fichier sur le disque, deux noms : aucune place en plus
    assert dst.stat().st_ino == jpg.stat().st_ino


def test_link_or_copy_remplace_un_fichier_existant(tmp_path, jpg):
    dst = tmp_path / "derniere.jpg"
    dst.write_bytes(b"ancienne")
    link_or_copy(jpg, dst)
    assert dst.read_bytes() == jpg.read_bytes()
    assert not list(tmp_path.glob("*.part"))  # pas de fichier temporaire oublié


# --- masquer : pas de mot de passe dans les logs -------------------------------

def test_masquer_les_identifiants():
    from timelapse.common import masquer
    assert masquer("-i rtsp://root:p@ss:w0rd@192.168.1.212:554/profile1 -y") == \
        "-i rtsp://***@192.168.1.212:554/profile1 -y"
    assert masquer("rtsp://192.168.1.212/profile1") == "rtsp://192.168.1.212/profile1"
