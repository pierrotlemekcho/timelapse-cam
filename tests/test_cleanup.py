"""Tests du nettoyage (timelapse/cleanup.py).

Le nettoyage efface des fichiers : c'est le code le plus dangereux du projet,
donc celui qui mérite le plus de tests. On travaille avec une « date du jour »
fixe (paramètre today) pour que les tests donnent le même résultat tous les jours.
"""
import datetime as dt
import os
import time

from timelapse.cleanup import MARQUE_ALLEGE, cleanup
from timelapse.common import link_or_copy, list_day

from .conftest import ajouter_photos

AUJOURDHUI = dt.date(2026, 12, 5)


def jours_avant(n):
    return AUJOURDHUI - dt.timedelta(days=n)


def test_photos_recentes_intactes(cfg, jpg):
    ajouter_photos(cfg, jours_avant(30), 10, jpg)   # pile à la limite : encore complet
    cleanup(cfg, today=AUJOURDHUI)
    assert len(list_day(cfg, jours_avant(30))) == 8640


def test_allegement_apres_complet_jours(cfg, jpg):
    ajouter_photos(cfg, jours_avant(31), 10, jpg)
    cleanup(cfg, today=AUJOURDHUI)
    photos = list_day(cfg, jours_avant(31))
    assert len(photos) == 1440                      # une par minute
    assert all(t.second == 0 for t, _ in photos)    # la première de chaque minute
    assert (cfg.day_dir(jours_avant(31)) / MARQUE_ALLEGE).exists()


def test_allegement_fait_une_seule_fois(cfg, jpg):
    ajouter_photos(cfg, jours_avant(40), 10, jpg)
    cleanup(cfg, today=AUJOURDHUI)
    # si quelqu'un remet des photos dans un jour déjà allégé, on n'y retouche pas
    # (la marque .allege évite de relire des milliers de fichiers chaque nuit)
    ajouter_photos(cfg, jours_avant(40), 10, jpg, debut=dt.time(12, 0, 5), fin=dt.time(12, 0, 6))
    cleanup(cfg, today=AUJOURDHUI)
    assert len(list_day(cfg, jours_avant(40))) == 1441


def test_suppression_apres_allege_jours(cfg, jpg):
    ajouter_photos(cfg, jours_avant(366), 3600, jpg)
    ajouter_photos(cfg, jours_avant(365), 3600, jpg)
    cleanup(cfg, today=AUJOURDHUI)
    assert not cfg.day_dir(jours_avant(366)).exists()
    assert cfg.day_dir(jours_avant(365)).exists()


def test_dossiers_mois_et_annee_vides_supprimes(cfg, jpg):
    vieux = jours_avant(400)
    ajouter_photos(cfg, vieux, 3600, jpg)
    cleanup(cfg, today=AUJOURDHUI)
    assert not (cfg.photos / f"{vieux:%Y}").exists()


def test_les_selections_annuelles_survivent(cfg, jpg):
    photos = ajouter_photos(cfg, jours_avant(400), 3600, jpg)
    selection = cfg.selections / "annee_12h00" / f"{jours_avant(400):%Y%m%d}.jpg"
    link_or_copy(photos[12], selection)
    cleanup(cfg, today=AUJOURDHUI)
    # le dossier du jour a disparu, mais le lien physique garde le contenu
    assert selection.read_bytes() == jpg.read_bytes()


def test_videos_du_jour_gardees_par_defaut(cfg):
    v = cfg.videos / "jour" / "2020" / "20200101.mp4"
    v.parent.mkdir(parents=True)
    v.write_bytes(b"video")
    cleanup(cfg, today=AUJOURDHUI)
    assert v.exists()


def test_videos_du_jour_supprimees_si_duree_limitee(cfg):
    cfg.videos_jour_jours = 100
    vieille = cfg.videos / "jour" / "2026" / f"{jours_avant(101):%Y%m%d}.mp4"
    recente = cfg.videos / "jour" / "2026" / f"{jours_avant(99):%Y%m%d}.mp4"
    for v in (vieille, recente):
        v.parent.mkdir(parents=True, exist_ok=True)
        v.write_bytes(b"video")
    cleanup(cfg, today=AUJOURDHUI)
    assert not vieille.exists()
    assert recente.exists()


def test_fichiers_temporaires_abandonnes(cfg):
    cfg.racine.mkdir(parents=True)
    vieux = cfg.racine / "derniere.jpg.part"
    recent = cfg.racine / "en_cours.jpg.part"
    vieux.write_bytes(b"x")
    recent.write_bytes(b"x")
    il_y_a_2h = time.time() - 7200
    os.utime(vieux, (il_y_a_2h, il_y_a_2h))
    cleanup(cfg, today=AUJOURDHUI)
    assert not vieux.exists()
    assert recent.exists()  # peut-être en cours d'écriture : on n'y touche pas


def test_racine_inexistante_ne_plante_pas(cfg):
    cleanup(cfg, today=AUJOURDHUI)
