<?php
// Exemple de page web (PHP) qui affiche la dernière photo et les vidéos publiées par timelapse-cam.
// À recopier dans la page de son site, en adaptant le chemin $dir vers le dossier des fichiers publiés.
// Fonctions : heure réelle de la photo affichée, "?v=" pour que le navigateur ne garde pas une vieille version en cache.
$dir = __DIR__ . '/../video/';
function v($f) { global $dir; return is_file($dir.$f) ? filemtime($dir.$f) : 0; }
function quand($f) { return v($f) ? date('d/m/Y à H:i', v($f)) : 'indisponible'; }
?>
<h3>Une image est prise toutes les 10 secondes</h3>
<p>Dernière photo : <?php echo quand('lastsnap.jpg'); ?></p>
<p><a href="../video/lastsnap.jpg?v=<?php echo v('lastsnap.jpg'); ?>">
   <img src="../video/lastsnap1.jpg?v=<?php echo v('lastsnap1.jpg'); ?>" alt="dernière photo de la webcam" class="image_cam"/></a></p>

<h2>Vidéo d'hier</h2>
<p>Toutes les images de la journée, une toutes les 10 secondes (mise à jour le <?php echo quand('video_1.mp4'); ?>)</p>
<video width="640" height="360" controls preload="none" poster="../video/lastsnap1.jpg">
    <source src="../video/video_1.mp4?v=<?php echo v('video_1.mp4'); ?>" type="video/mp4" />
</video>

<h2>Vidéo de la semaine passée</h2>
<p>Une image par minute sur 7 jours</p>
<video width="640" height="360" controls preload="none" poster="../video/lastsnap1.jpg">
    <source src="../video/semaine.mp4?v=<?php echo v('semaine.mp4'); ?>" type="video/mp4" />
</video>

<h2>L'année, à midi</h2>
<p>Une image par jour, à midi, sur les 365 derniers jours</p>
<video width="640" height="360" controls preload="none" poster="../video/lastsnap1.jpg">
    <source src="../video/annee_12h00.mp4?v=<?php echo v('annee_12h00.mp4'); ?>" type="video/mp4" />
</video>

<h2>L'année, à 23 heures</h2>
<p>Une image par jour, à 23 heures, sur les 365 derniers jours</p>
<video width="640" height="360" controls preload="none" poster="../video/lastsnap1.jpg">
    <source src="../video/annee_23h00.mp4?v=<?php echo v('annee_23h00.mp4'); ?>" type="video/mp4" />
</video>
