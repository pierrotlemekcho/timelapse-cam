"""Point d'entrée : python3 -m timelapse <commande> [--config chemin]"""
from __future__ import annotations

import argparse
import datetime as dt
import logging
import shutil
import sys
import time

from . import build, capture, cleanup, publish
from .common import StorageError, days_with_photos, list_day, log
from .config import ConfigError, load


def cmd_etat(cfg) -> int:
    print(f"Racine          : {cfg.racine}")
    if cfg.point_montage is not None:
        import os
        print(f"Disque monté    : {'oui' if os.path.ismount(cfg.point_montage) else 'NON'} ({cfg.point_montage})")
    if cfg.racine.exists():
        u = shutil.disk_usage(cfg.racine)
        print(f"Espace libre    : {u.free / 1e9:.0f} Go sur {u.total / 1e9:.0f} Go")
    if cfg.derniere.exists():
        age = (time.time() - cfg.derniere.stat().st_mtime) / 60
        print(f"Dernière photo  : il y a {age:.1f} min")
    else:
        print("Dernière photo  : aucune")
    today = dt.date.today()
    print(f"Photos du jour  : {len(list_day(cfg, today))}")
    jours = days_with_photos(cfg)
    if jours:
        print(f"Jours stockés   : {len(jours)} (du {jours[0]} au {jours[-1]})")
    last = build.latest_day_video(cfg)
    print(f"Dernière vidéo  : {last.name if last else 'aucune'}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="timelapse", description="Timelapse webcam : capture, vidéos, publication.")
    ap.add_argument("--config", help="fichier de configuration (défaut : config.ini à la racine du dépôt)")
    ap.add_argument("-v", "--verbose", action="store_true", help="journal détaillé")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("capture", help="capture en continu (service systemd)")
    sub.add_parser("capture-test", help="prend une seule photo, pour tester la caméra")
    sub.add_parser("publier", help="envoie la dernière photo sur le site")
    sub.add_parser("nuit", help="vidéos jour/semaine/année + envoi + nettoyage")
    sub.add_parser("nettoyer", help="allège et supprime les vieilles photos")
    p = sub.add_parser("video-jour", help="refait la vidéo d'un jour donné")
    p.add_argument("jour", help="date AAAA-MM-JJ")
    sub.add_parser("etat", help="affiche l'état du système")
    args = ap.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(message)s" if not sys.stdout.isatty() else "%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )
    try:
        cfg = load(args.config)
    except ConfigError as exc:
        log.error("%s", exc)
        return 2

    try:
        if args.cmd == "capture":
            capture.loop(cfg)
        elif args.cmd == "capture-test":
            p = capture.capture_once(cfg)
            print(p if p else "échec de la capture")
            return 0 if p else 1
        elif args.cmd == "publier":
            return 0 if publish.publish_latest(cfg) else 1
        elif args.cmd == "nuit":
            ok = build.nightly(cfg)
            cleanup.cleanup(cfg)
            return 0 if ok else 1
        elif args.cmd == "nettoyer":
            cleanup.cleanup(cfg)
        elif args.cmd == "video-jour":
            day = dt.date.fromisoformat(args.jour)
            frames = [p for _, p in list_day(cfg, day)]
            from .common import encode_video
            return 0 if encode_video(cfg, frames, cfg.jour_ips, build.day_video_path(cfg, day)) else 1
        elif args.cmd == "etat":
            return cmd_etat(cfg)
    except StorageError as exc:
        log.error("stockage : %s", exc)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
