#!/bin/zsh
# À lancer si les téléchargements cessent de fonctionner (YouTube change souvent).
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
cd "${0:A:h}" || exit 1

[[ -x .venv/bin/pip ]] || { echo "Lance d'abord Lancer.command."; read; exit 1; }
.venv/bin/pip install --upgrade pip "yt-dlp[default]" && ./mac/construire.sh && echo "À jour. Quitte puis relance Grappi (recopie-la dans Applications si tu l'y avais mise)."
read
