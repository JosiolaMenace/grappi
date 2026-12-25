# Grappi

Petit outil de bureau pour récupérer des vidéos, de la musique et des PDF.

- **Vidéo** : colle un lien YouTube, choisis la résolution ou l'audio seul.
- **Musique** : recherche de titres et d'albums (YouTube Music, SoundCloud, Internet Archive).
- **PDF** : colle l'adresse d'une page, Grappi repère les PDF qu'elle contient.

Les fichiers sont rangés dans `Téléchargements/Grappi` : **Vidéo**, **Audio** (musique, albums, audio des vidéos) et **PDF**.

## Mac

Il faut `python3` et `ffmpeg` (Homebrew) ; Node.js est conseillé.

```bash
python3 -m venv .venv && .venv/bin/pip install "yt-dlp[default]"
./mac/construire.sh
```

Puis glisse `Grappi.app` dans Applications. Si les téléchargements cessent de marcher, lance `Mettre à jour.command`.

## Windows

1. Sur GitHub : onglet **Actions**, dernière exécution de « Grappi Windows », fichier **Grappi-Windows**.
2. Dézippe et double-clique sur `Grappi.exe` : tout est inclus.

Windows peut avertir que l'éditeur est inconnu (l'application n'est pas signée) : **Informations complémentaires**, puis **Exécuter quand même**.
Pour mettre à jour le moteur : **Actions**, « Grappi Windows », **Run workflow**, puis retélécharge.

## À savoir

- Le son de YouTube et SoundCloud est compressé ; le vrai FLAC ne vient que d'Internet Archive.
- Au-dessus de 1080p, les vidéos sont en VP9/AV1 : utilise VLC si ton lecteur refuse.
- Ne télécharge que ce que tu as le droit de conserver.
