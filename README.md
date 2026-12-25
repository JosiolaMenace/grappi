# Grappi

Petit outil de bureau pour récupérer des vidéos, de la musique et des PDF.

- **Vidéo** : YouTube et de nombreux autres sites ; playlists, extraits (de 1:00 à 2:30), sous-titres, miniature, audio seul.
- **Musique** : titres et albums (YouTube Music, SoundCloud, Internet Archive), liste des titres d'un album.
- **Page web** : PDF, images, documents, sons et vidéos présents sur une page, à l'unité, par sélection ou tous.
- **Historique** : retrouver et ouvrir ce qui a été téléchargé.
- **Réglages** (⚙) : dossier de rangement, nombre de téléchargements simultanés, notifications.

Chaque téléchargement s'annule, et on peut glisser un lien sur la fenêtre.
Les fichiers sont rangés par type (Vidéo, Audio, PDF, Images, Documents), dans `Téléchargements/Grappi` par défaut.

Grappi ne contourne ni les protections anticopie ni les accès réservés à un compte.

## Mac

Il faut `python3` et `ffmpeg` (Homebrew) ; Node.js est conseillé.

```bash
python3 -m venv .venv && .venv/bin/pip install "yt-dlp[default]"
./mac/construire.sh
```

Puis glisse `Grappi.app` dans Applications. Si les téléchargements cessent de marcher, lance `Mettre à jour.command`.

Tests (sans Internet) : `python3 -m unittest discover tests`

## Windows

1. Sur GitHub : onglet **Actions**, dernière exécution de « Grappi Windows », fichier **Grappi-Windows**.
2. Dézippe et double-clique sur `Grappi.exe` : tout est inclus.

Windows peut avertir que l'éditeur est inconnu (l'application n'est pas signée) : **Informations complémentaires**, puis **Exécuter quand même**.
Pour mettre à jour le moteur : **Actions**, « Grappi Windows », **Run workflow**, puis retélécharge.

## À savoir

- Le son de YouTube et SoundCloud est compressé ; le vrai FLAC ne vient que d'Internet Archive.
- Au-dessus de 1080p, les vidéos sont en VP9/AV1 : utilise VLC si ton lecteur refuse.
- Ne télécharge que ce que tu as le droit de conserver.
