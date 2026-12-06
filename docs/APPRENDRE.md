# Apprendre avec ce dépôt

Ce guide explique **pourquoi** le code est écrit comme il l'est. Il sert à relire le projet
en comprenant chaque choix, et à reprendre les mêmes réflexes dans d'autres projets.

## 1. Par où commencer

**Lire l'historique git comme un cours.** Chaque commit fait une seule chose, et son message
explique pourquoi :

```bash
git log --reverse                 # les étapes dans l'ordre
git show 7151318                  # le détail d'une étape (remplacer par le numéro voulu)
git log -p --reverse -- tests/    # l'arrivée des tests, fichier par fichier
```

**Ordre de lecture du code conseillé** (du plus simple au plus délicat) :

1. `timelapse/config.py` : lire un fichier de configuration ;
2. `timelapse/common.py` : petites fonctions partagées ;
3. `timelapse/capture.py` : la boucle de prise de vue ;
4. `timelapse/publish.py` : l'envoi sur le site ;
5. `timelapse/build.py` : les vidéos ;
6. `timelapse/cleanup.py` : l'effacement des vieilles photos ;
7. `timelapse/__main__.py` : la ligne de commande qui relie le tout.

Pour chaque fichier, lire ensuite le test correspondant dans `tests/` : les tests montrent
comment la fonction s'utilise et ce qu'elle doit garantir.

## 2. venv et pyproject.toml

**Le problème.** Si on installe les paquets Python avec `sudo pip install`, ils se mélangent à
ceux du système (Debian, WeeWX…). Une mise à jour pour un projet peut casser un autre projet.

**La solution : un venv** (environnement virtuel). C'est un dossier `.venv/` dans le projet,
avec son propre `python` et son propre `pip` :

```bash
python3 -m venv .venv             # crée le venv
source .venv/bin/activate         # « entre » dedans : python et pip sont ceux du venv
deactivate                        # en ressort
```

On peut aussi s'en servir sans l'activer : `.venv/bin/python`, `.venv/bin/pytest`.
C'est ce que font les services systemd (`ExecStart=/opt/timelapse-cam/.venv/bin/timelapse`).
Le dossier `.venv/` n'est pas versionné (`.gitignore`) : on le recrée sur chaque machine.

**`pyproject.toml`** décrit le projet : son nom, la version de Python demandée, ses dépendances,
et la commande à créer. Avec ce fichier :

- `pip install -e .` installe le projet dans le venv. Le `-e` (« éditable ») installe un lien
  vers le code plutôt qu'une copie, si bien qu'une modification du code est prise en compte sans
  réinstaller.
- `[project.scripts]` crée la commande `timelapse`, qui appelle `main()`.
- `pip install -e '.[dev]'` ajoute les outils de développement (pytest), qui ne servent pas
  à faire tourner le programme.

**Piège sous Debian 11 (Bullseye)** : un venv tout neuf contient pip 20.3, qui refuse
`pip install -e .` pour un projet décrit seulement par `pyproject.toml` (il réclame un `setup.py`).
Il suffit de commencer par `.venv/bin/pip install --upgrade pip`. Les tests ont été lancés
sous Python 3.9, la version de Bullseye.

Ce projet n'a **aucune dépendance Python** : tout vient de la bibliothèque standard, plus le
programme `ffmpeg`. Sur un Raspberry Pi, c'est appréciable : rien à compiler, rien qui casse
à la prochaine mise à jour.

## 3. Comment les morceaux s'enchaînent

```
 caméra ──RTSP──▶ capture (service, toutes les 10 s)
                     │
                     ▼
        photos/AAAA/MM/JJ/AAAAMMJJ-HHMMSS.jpg      derniere.jpg (lien)
                     │                                  │
     ┌───────────────┤                                  ▼
     │               │                     publier (timer, 10 min) ──scp──▶ site web
     ▼               ▼
 selections/   nuit (timer, 0h30) : vidéos jour, semaine, année ──scp──▶ site web
 (1/jour)            │
                     ▼
               nettoyer : allège après 30 j, supprime après 365 j
```

Chaque module a **un seul rôle**. Avantages : on peut le lire, le tester et le corriger seul, et
on peut lancer chaque étape à la main (`timelapse capture-test`, `timelapse nuit`…).

## 4. Les choix techniques, un par un

### ffmpeg plutôt qu'OpenCV pour la capture

L'ancien `bac.py` gardait le flux RTSP ouvert avec OpenCV et lisait une image toutes les 10 s.
Ça posait deux problèmes :

- OpenCV met les images reçues dans une file d'attente. En lisant une image toutes les 10 s,
  on récupérait **une vieille image** de la file, pas l'image actuelle.
- Quand la caméra décrochait, `cam.read()` échouait, et le `break` **arrêtait le programme**.
  Rien ne le relançait. C'est pour ça que la vidéo du 16 juillet 2024 ne contenait que
  158 images au lieu de 8 640.

Maintenant, chaque prise lance `ffmpeg`, qui ouvre le flux, prend **une** image fraîche et se
ferme. Si ça échoue, on note l'échec et on réessaie à l'intervalle suivant. Et en plus,
on n'a plus besoin d'OpenCV, un paquet lourd sur un Pi.

Python appelle ffmpeg avec `subprocess.run([...], timeout=...)`. La commande est une
**liste** de mots, pas une chaîne de caractères : il n'y a donc pas de shell au milieu, et
un espace ou un caractère spécial dans un chemin ne pose pas de problème.

### Écrire dans un fichier temporaire, puis renommer

On retrouve ce motif partout dans le code :

```python
tmp = cible.with_name(cible.name + ".part")
... écrire dans tmp ...
os.replace(tmp, cible)
```

Sous Linux, `os.replace` (un renommage dans le même système de fichiers) est **atomique** :
celui qui lit `cible` voit soit l'ancien fichier entier, soit le nouveau entier, jamais un
fichier à moitié écrit. C'est important ici pour trois raisons :

- le site web peut servir `lastsnap.jpg` pendant qu'on le remplace ;
- une coupure de courant en pleine écriture laisse au pire un `.part`, que le nettoyage efface ;
- `build.py` considère qu'une vidéo est faite si son fichier existe. Sans cette précaution, une
  vidéo à moitié encodée passerait pour terminée et ne serait jamais refaite.

### Les liens physiques (hard links)

Un fichier sous Linux, c'est un contenu sur le disque (un **inode**), plus un ou plusieurs
**noms** qui pointent dessus. `os.link(a, b)` ajoute un deuxième nom au même contenu :

- **aucune place en plus** sur le disque ;
- le contenu ne disparaît que quand **son dernier nom** est effacé.

On s'en sert à trois endroits :

- `derniere.jpg` est un deuxième nom de la dernière photo : pas de copie toutes les 10 s.
- `selections/annee_12h00/20261204.jpg` est un deuxième nom de la photo de midi. Quand le
  nettoyage efface le dossier du jour, la photo de midi survit grâce à ce nom.
- Dans les tests, des milliers de « photos » sont des noms du même petit fichier.

(À ne pas confondre avec un lien symbolique, `ln -s`, qui pointe vers un **chemin** et casse
si on efface la cible. `encode_video` utilise des liens symboliques, mais seulement dans un
dossier temporaire, pour numéroter les images.)

### Refuser d'écrire si le disque USB n'est pas monté

Si le disque est débranché, `/media/disk2t` redevient un dossier vide **sur la carte SD**.
Le programme y écrirait sans s'en rendre compte, et remplirait la carte en quelques heures.
`check_storage` vérifie donc avec `os.path.ismount` que le disque est bien monté, et que
l'espace libre suffit.

### Ranger les photos par date dès la prise de vue

Avant, toutes les photos arrivaient dans un même dossier. Chaque nuit, il fallait les renommer
(`rename`) puis les déplacer (`find … mv`). Maintenant, chaque photo est écrite tout de suite à
sa place définitive, `photos/2026/12/04/`. Il n'y a plus de déplacement, et un dossier ne
contient jamais plus de 8 640 fichiers.

Le nom `AAAAMMJJ-HHMMSS.jpg` se trie dans l'ordre chronologique, et la fonction `photo_time`
le relit en `datetime`.

### Choisir les images par l'heure, pas par le nom

L'ancien script prenait une photo par tranche de 10 min avec un masque `$date???0*.jpg`.
Le masque dépendait de la forme des noms, et dès que la cadence est passée à 10 s, il a pris
6 fois trop d'images. Maintenant, `one_per_bucket` découpe le temps en tranches (60 s par
exemple) et garde la première photo de chaque tranche, quelle que soit la cadence de capture.

### Pouvoir tout relancer sans risque (idempotence)

`timelapse nuit` peut tourner une fois, deux fois ou dix fois de suite : le résultat est le
même. On dit qu'il est **idempotent**. Il ne fabrique que ce qui manque :

- une vidéo de jour qui existe déjà n'est pas refaite ;
- une sélection déjà faite n'est pas refaite ;
- un jour déjà allégé est marqué par un fichier `.allege`.

Conséquence pratique : le rattrapage vient tout seul. Si le Pi était éteint 3 nuits, le
passage suivant fait les 3 vidéos manquantes. Et pour refaire une vidéo, il suffit de
l'effacer.

### systemd plutôt que cron

| Besoin | cron | systemd |
|---|---|---|
| Relancer la capture si elle plante | non | `Restart=always` |
| Voir les messages | à rediriger soi-même | `journalctl -u timelapse-capture` |
| Rattraper un passage manqué (Pi éteint à 0h30) | non | `Persistent=true` |
| Ne pas gêner WeeWX | `nice` à la main | `Nice=19`, `IOSchedulingClass=idle` |
| Savoir si le dernier passage a échoué | non | `systemctl status timelapse-nuit` |

Un `.service` décrit **quoi** lancer, et un `.timer` dit **quand**. La capture est un service
seul, qui tourne en permanence ; la publication et la nuit sont des paires service + timer.

### Un utilisateur dédié et des droits au plus juste

Le service ne tourne ni sous `pi` (qui peut tout faire avec `sudo`), ni sous `weewx` (qui
possède les données de la station). Il tourne sous `timelapse`, un **compte de service** créé avec
`adduser --system` : il n'a pas de mot de passe et on ne peut pas s'y connecter. C'est le
**principe du moindre privilège** : chaque programme n'a que les droits dont il a besoin.
Si le timelapse a un défaut, il ne peut abîmer que ses propres fichiers.

| Quoi | Propriétaire | Droits | Pourquoi |
|---|---|---|---|
| `/opt/timelapse-cam/` (le code) | `pi` | lecture pour tous | `pi` fait `git pull` ; le service lit sans pouvoir modifier son propre code |
| `config.ini` | `pi:timelapse` | `640` | `pi` modifie sans `sudo`, le service lit, personne d'autre ne voit le mot de passe |
| `/media/disk2t/timelapse/` | `timelapse` | `755` | seul le service écrit les photos et les vidéos |
| `/var/lib/timelapse/.ssh/` | `timelapse` | `700` | sa clé SSH vers le serveur web, à lui seul |

Lire `640` : chaque chiffre vaut lecture (4) + écriture (2) + exécution (1), pour le
propriétaire, puis le groupe, puis les autres. `6 = 4+2` (lire, écrire), `4` (lire), `0` (rien).

### logging plutôt que print

Le code utilise `log.info(...)`, `log.warning(...)` et `log.error(...)` :

- sous systemd, les messages vont dans le journal, avec leur niveau. `journalctl -p err`
  n'affiche que les erreurs ;
- `-v` affiche aussi les messages de débogage (les commandes ffmpeg lancées) ;
- l'URL de la caméra n'est **jamais** écrite dans les logs, parce qu'elle contient le mot de
  passe. Un test le vérifie.

### Config en INI, lue dans une dataclass

`configparser` fait partie de la bibliothèque standard, et le format INI est facile à éditer
avec nvim. `load()` lit tout, **vérifie tout** et renvoie un objet `Config`, une `dataclass`.
Une erreur de saisie est donc signalée tout de suite au démarrage, avec un message clair, et non
à 0h30 au milieu de l'encodage. Ensuite, le reste du code écrit `cfg.intervalle_s` au lieu de
manipuler des chaînes de caractères.

## 5. Les tests

### Lancer les tests

```bash
source .venv/bin/activate
pytest                          # tout (≈ 2 s)
pytest -m "not ffmpeg"          # sans les tests qui appellent ffmpeg
pytest -v tests/test_cleanup.py # un fichier, un test par ligne
pytest -k allegement            # seulement les tests dont le nom contient « allegement »
pytest -x                       # s'arrête au premier échec
pytest --lf                     # relance seulement ceux qui ont échoué la dernière fois
```

### Anatomie d'un test

```python
def test_allegement_apres_complet_jours(cfg, jpg):
    ajouter_photos(cfg, jours_avant(31), 10, jpg)    # 1. PRÉPARER
    cleanup(cfg, today=AUJOURDHUI)                   # 2. AGIR
    assert len(list_day(cfg, jours_avant(31))) == 1440   # 3. VÉRIFIER
```

- Un test est une fonction dont le nom commence par `test_`, dans un fichier `test_*.py`.
- `assert` vérifie une condition. Si elle est fausse, pytest affiche les deux valeurs comparées.
- Le **nom du test** dit ce qu'on garantit : quand un test échoue, son nom suffit à
  comprendre ce qui est cassé.

### Les outils de pytest utilisés ici

- **Fixtures** (`tests/conftest.py`). Un test qui a un paramètre `cfg` reçoit une configuration
  toute prête. Ça évite de recopier la même préparation dans 50 tests.
- **`tmp_path`**. Chaque test reçoit son propre dossier temporaire, et ne touche jamais à tes
  vrais fichiers. Les tests sont aussi indépendants les uns des autres.
- **`@pytest.fixture(params=[...])`** (dans `test_common.py`). Le même test est lancé une fois
  par valeur de la liste : 5 noms de fichiers invalides, 5 tests.
- **`monkeypatch`** (dans `test_build.py`). Il remplace temporairement une fonction. Ici,
  `encode_video` est remplacée par une fausse version qui **note** les images demandées au lieu
  d'encoder : on teste la logique (quels jours, quelles images) en une fraction de seconde.
- **`caplog`** lit les messages de log (« le mot de passe n'apparaît pas »), et **`capsys`** ce
  qui est affiché à l'écran (commande `etat`).
- **Les marqueurs** (`@pytest.mark.ffmpeg`). Ils étiquettent les tests lents ou qui ont besoin
  d'un programme extérieur, pour pouvoir les sauter (`-m "not ffmpeg"`).
- **`skipif`** (`needs_ffmpeg`). Le test est sauté proprement si ffmpeg n'est pas installé, au
  lieu d'échouer.

### Fausse caméra, fausses photos

On n'a pas besoin de la vraie caméra pour tester la capture. Une petite vidéo de 2 s fabriquée
par ffmpeg (la mire `testsrc`) joue la caméra, et ffmpeg la lit exactement comme un flux RTSP.
Pour la caméra injoignable, on vise un port où rien n'écoute (`127.0.0.1:9`).

Les journées de photos sont des **liens physiques** vers un même petit fichier : 8 640 photos
prennent quelques millisecondes et pas de place.

### Une date du jour fixe

Le nettoyage et les vidéos dépendent de « aujourd'hui ». Les fonctions acceptent donc un
paramètre `today=`, et les tests leur passent toujours le 5 décembre 2026. Sans ça, un test
pourrait passer aujourd'hui et échouer demain, ou un 1er janvier.

C'est un principe général : **ce qui vient de l'extérieur (l'heure, le réseau, le disque) se
passe en paramètre**, pour pouvoir le remplacer dans les tests. C'est aussi pour ça que
`capture_once` accepte `now=`.

### Un test peut aussi se tromper

En écrivant `test_selection_prend_la_photo_la_plus_proche`, j'ai d'abord affirmé que la photo
la plus proche de midi était celle de 12h02. Avec une photo toutes les 7 min depuis minuit, les
voisines sont en réalité 11h54 et 12h01. Le test échouait, alors que le code était juste.

Quand un test échoue, il faut donc se demander lequel des deux a tort, le code ou le test. Un
test qui échoue « pour une bonne raison » vaut de l'or. Un test qui passe toujours, même quand
le code est faux, ne sert à rien. C'est pour ça qu'on vérifie aussi que le bon message d'erreur
apparaît, et pas seulement qu'aucun mot de passe n'apparaît.

### Un vrai défaut trouvé : rouge, puis vert

Voir le commit `beee7ec`. En relisant une remarque de `ruff` sur la fonction `run()`, on
s'aperçoit qu'en mode `-v`, la commande ffmpeg est écrite **en entier** dans les logs, avec
l'URL `rtsp://root:motdepasse@…`. La démarche a été :

1. **Rouge** : écrire d'abord un test qui reproduit le problème
   (`test_mot_de_passe_masque_meme_en_mode_detaille`) et vérifier **qu'il échoue**. S'il
   passait tout de suite, le test serait mal écrit.
2. **Vert** : écrire le minimum de code pour le faire passer, ici la fonction `masquer()`.
3. Le petit test de `masquer()` a aussitôt révélé un **deuxième cas** auquel on n'avait pas
   pensé : un mot de passe qui contient un `@`.
4. Relancer **tous** les tests, pour vérifier qu'on n'a rien cassé ailleurs.

Le test reste dans le dépôt pour toujours : si un jour une modification réintroduit le défaut,
il le signalera. C'est un **test de non-régression**.

## 6. Pour aller plus loin : exercices

Ce sont de bons exercices à faire toi-même dans nvim, en écrivant **le test d'abord** :

1. **Compter les photos manquantes.** `timelapse etat` pourrait afficher le pourcentage de
   photos réellement prises hier : 8 640 attendues, combien trouvées ? Commence par le test :
   une journée avec un trou de 2 h doit donner environ 92 %.
2. **Tester la boucle de capture.** `capture.loop` n'est pas testée, parce qu'elle tourne sans
   fin et utilise `time.sleep`. Piste : avec `monkeypatch`, remplace `time.sleep` par une
   fonction qui lève une exception au 3e appel, et `capture_once` par une fausse version qui
   échoue une fois sur deux. Vérifie alors les messages de log.
3. **Mettre l'heure sur l'image réduite.** Le filtre ffmpeg `drawtext` peut écrire la date et
   l'heure sur `lastsnap1.jpg`. Ajoute une option `horodatage = oui` dans la config, avec son
   test dans `test_config.py`.

## 7. Dans nvim

- `:!pytest %` lance les tests du fichier ouvert. `:terminal`, puis `pytest -x`, garde un
  terminal à côté du code.
- Un serveur de langage (LSP) Python comme **pyright** ou **ruff** souligne les erreurs pendant
  la frappe : variable inconnue, mauvais nombre d'arguments… Installe-les dans le venv
  (`pip install ruff`) pour qu'ils voient les mêmes paquets que ton code.
- `ruff check .` signale les imports inutiles et les petites erreurs ; `ruff format .` met le
  code en forme.
