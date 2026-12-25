#!/bin/zsh
# Double-clic pour ouvrir le téléchargeur. Le premier lancement installe yt-dlp.
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
cd "${0:A:h}" || exit 1

command -v ffmpeg >/dev/null || { echo "ffmpeg manque : brew install ffmpeg"; read; exit 1; }

if ! .venv/bin/python -c "import yt_dlp" 2>/dev/null; then
  echo "Première installation de yt-dlp…"
  python3 -m venv .venv && .venv/bin/pip install --quiet --upgrade pip && .venv/bin/pip install --quiet "yt-dlp[default]" \
    || { echo "L'installation a échoué."; read; exit 1; }
fi

exec .venv/bin/python app.py
