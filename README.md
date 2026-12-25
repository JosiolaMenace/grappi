<p align="center">
  <img src="docs/banniere.png" alt="Grappi, a video, music, PDF and image downloader for macOS and Windows" width="100%">
</p>

<h1 align="center">Grappi — video, music, PDF &amp; image downloader for macOS and Windows</h1>

<p align="center">
  <a href="https://github.com/JosiolaMenace/grappi/actions/workflows/windows.yml"><img src="https://github.com/JosiolaMenace/grappi/actions/workflows/windows.yml/badge.svg" alt="Windows build status"></a>
  <img src="https://img.shields.io/badge/platform-macOS%20%7C%20Windows-2448a8" alt="Platforms: macOS and Windows">
  <img src="https://img.shields.io/badge/engine-yt--dlp-f0883e" alt="Powered by yt-dlp">
</p>

<p align="center"><b>Paste a link, pick a quality, done.</b> Grappi is a simple desktop GUI for <a href="https://github.com/yt-dlp/yt-dlp">yt-dlp</a> that also grabs PDFs, images and documents from any web page. Everything runs on your own computer: no account, no ads, no tracking.</p>

<p align="center"><a href="README.fr.md">Lire en français</a> · The interface is in French.</p>

## Features

| | |
|---|---|
| 🎬 **Video downloader** | YouTube and many other sites, up to 4K, as MP4. Whole playlists, clips (from 1:00 to 2:30), subtitles, thumbnails. |
| 🎵 **Music downloader** | Search songs and albums on YouTube Music, SoundCloud and Internet Archive (lossless FLAC). M4A, Opus or MP3. |
| 📄 **PDF, image & file grabber** | Paste a page address: Grappi lists its PDFs (including ones shown in a flipbook viewer), images, documents, audio and video. |
| 🗂️ **Tidy by default** | Files are sorted into Video, Audio, PDF, Images and Documents folders, with a history. |
| ⏸️ **In control** | Download queue, progress bars, cancel at any time without leftover partial files. |

## Screenshots

<p align="center"><img src="docs/video.png" alt="Grappi video downloader: choose 4K, 1080p, 720p, MP3 or M4A" width="70%"></p>

| Music and album search | Grab images and PDFs from a web page |
|---|---|
| <img src="docs/musique.png" alt="Searching albums to download in Grappi"> | <img src="docs/page-web.png" alt="Selecting images to download from a web page"> |

<sub>Screenshots use made-up demo content.</sub>

## Install

### macOS

Requires [Homebrew](https://brew.sh) and Apple's command line tools (`xcode-select --install`).

```bash
brew install python ffmpeg node
git clone https://github.com/JosiolaMenace/grappi.git
cd grappi
python3 -m venv .venv && .venv/bin/pip install "yt-dlp[default]"
./mac/construire.sh
```

Then drag `Grappi.app` into your Applications folder.

### Windows

`Grappi.exe` is built by GitHub Actions and includes everything it needs.

1. Sign in to GitHub and open [the latest “Grappi Windows” run](https://github.com/JosiolaMenace/grappi/actions/workflows/windows.yml).
2. Download the **Grappi-Windows** artifact, unzip it and run `Grappi.exe`.

Artifacts expire after 90 days: if none is available, fork the repository and run the workflow yourself. The app is not code-signed, so SmartScreen may warn you (“More info” → “Run anyway”).

## FAQ

**Is it a YouTube to MP3 converter?** Yes, among other things: any video can be saved as MP3, M4A or Opus. YouTube audio tops out around 160 kbit/s, so MP3 320 is not better than the original.

**Downloads stopped working?** Websites change often. On macOS, run `Mettre à jour.command`; on Windows, re-run the workflow and download the new build.

**Can it download from Spotify, Deezer or paywalled content?** No. Grappi does not bypass DRM, paywalls or logins.

## For developers

Python standard library for the local server, one HTML file for the interface, a small Swift window on macOS and pywebview on Windows.

```bash
python3 -m unittest discover tests
```

## License

[GPL-3.0](LICENSE): you may use, modify and share Grappi; modified versions you distribute must stay open source under the same license.

## Legal

Only download content you have the right to keep, and follow each website's terms of service. Grappi is not affiliated with or endorsed by YouTube, Google, SoundCloud or any other service named here.
