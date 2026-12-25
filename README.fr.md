<p align="center">
  <img src="docs/banniere.png" alt="Grappi, téléchargeur de vidéos, musiques, PDF et images pour Mac et Windows" width="100%">
</p>

# Grappi — télécharger des vidéos, de la musique, des PDF et des images sur Mac et Windows

**Colle un lien, choisis la qualité, c'est tout.** Grappi est une interface graphique simple pour [yt-dlp](https://github.com/yt-dlp/yt-dlp), qui récupère aussi les PDF, images et documents d'une page web. Tout se passe sur ton ordinateur : sans compte, sans publicité, sans pistage.

[Read in English](README.md)

## Ce que fait Grappi

- **Vidéo** : YouTube et de nombreux autres sites, jusqu'en 4K, en MP4. Playlists entières, extraits, sous-titres, miniatures.
- **Musique** : recherche de titres et d'albums (YouTube Music, SoundCloud, Internet Archive en FLAC), en M4A, Opus ou MP3.
- **Page web** : PDF (même affichés dans une liseuse), images, documents, sons et vidéos.
- **Rangement** : dossiers Vidéo, Audio, PDF, Images et Documents, historique, file d'attente et annulation.

<p align="center"><img src="docs/video.png" alt="Choix de la qualité d'une vidéo dans Grappi" width="70%"></p>

<sub>Les captures montrent des contenus de démonstration inventés.</sub>

## Installation

### Mac

Il faut [Homebrew](https://brew.sh) et les outils en ligne de commande d'Apple (`xcode-select --install`).

```bash
brew install python ffmpeg node
git clone https://github.com/JosiolaMenace/grappi.git
cd grappi
python3 -m venv .venv && .venv/bin/pip install "yt-dlp[default]"
./mac/construire.sh
```

Glisse ensuite `Grappi.app` dans Applications. Si les téléchargements cessent de marcher, lance `Mettre à jour.command`.

### Windows

1. Connecté à GitHub, ouvre [la dernière exécution de « Grappi Windows »](https://github.com/JosiolaMenace/grappi/actions/workflows/windows.yml).
2. Télécharge **Grappi-Windows**, dézippe et lance `Grappi.exe` : tout est inclus.

Ces fichiers expirent au bout de 90 jours. L'application n'est pas signée : si Windows avertit, « Informations complémentaires » puis « Exécuter quand même ».

## À savoir

- Grappi ne contourne ni les protections anticopie (DRM), ni les paywalls, ni les accès réservés à un compte.
- Ne télécharge que ce que tu as le droit de conserver, en respectant les conditions de chaque site.
- Grappi n'est affilié à aucun des services cités.
- Tests, sans Internet : `python3 -m unittest discover tests`

## Licence

[GPL-3.0](LICENSE) : tu peux utiliser, modifier et partager Grappi ; les versions modifiées que tu distribues doivent rester ouvertes, sous la même licence.
