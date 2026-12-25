"""Langue de Grappi : le français est la langue du code, l'anglais celle par défaut."""

import config

EN = {
    # Qualités
    "lisible partout": "plays everywhere",
    "bon compromis": "good balance",
    "fichier léger": "small file",
    "piste d'origine, idéal Apple": "original track, best for Apple",
    "piste d'origine": "original track",
    "{fps} i/s": "{fps} fps",
    "MP4 compatible partout": "MP4, plays everywhere",
    "MP4 récent : utiliser VLC si QuickTime refuse": "Recent MP4 codec: use VLC if QuickTime refuses",
    "Meilleure qualité": "Best quality",
    "MP4 jusqu'à {h}p": "MP4 up to {h}p",
    "toute la liste": "whole playlist",
    # Noms de fichiers et de dossiers
    "vidéo": "video",
    "Vidéo": "Video",
    "extrait {start}-{end} s": "clip {start}-{end} s",
    "fin": "end",
    "Sans titre": "Untitled",
    "fichier": "file",
    # Messages
    "Colle une adresse qui commence par http ou https.": "Paste an address starting with http or https.",
    "Erreur inconnue.": "Unknown error.",
    "Ce site demande d'être connecté à un compte pour cette vidéo : Grappi ne le fait pas.":
        "This site requires signing in to an account for this video: Grappi does not do that.",
    "Pas de vidéo repérée ici. Essaie l'onglet « Page web ».": "No video found here. Try the “Web page” tab.",
    "Cette liste est vide ou privée.": "This playlist is empty or private.",
    "{n} privées ou supprimées, ignorées": "{n} private or deleted, skipped",
    "limité aux {n} premières": "limited to the first {n}",
    "C'est un direct en cours : réessaie une fois terminé.": "This is a live stream: try again once it has ended.",
    "Écris les temps comme 1:30 ou 1:02:03.": "Write times like 1:30 or 1:02:03.",
    "La fin de l'extrait doit venir après le début.": "The clip must end after it starts.",
    "Vidéo remontée, mais sans sous-titres français ou anglais.":
        "Video saved, but without French or English subtitles.",
    "Vidéo remontée, sous-titres annulés.": "Video saved, subtitles cancelled.",
    "Page web": "Web page",
    "Aucun fichier n'a pu être téléchargé.": "No file could be downloaded.",
    "{done} sur {total} : les autres sont indisponibles.": "{done} of {total}: the others are unavailable.",
    "La connexion a été coupée : réessaie.": "The connection was cut: try again.",
    "Téléchargement introuvable.": "Download not found.",
    "Accès refusé.": "Access denied.",
    "Page périmée : recharge-la.": "This page is out of date: reload it.",
    "Requête trop grande.": "Request too large.",
    "miniature": "thumbnail",
    "Ce fichier n'est plus à cet endroit.": "This file is no longer there.",
    "Inconnu.": "Unknown.",
    "Recharge la page et recommence.": "Reload the page and try again.",
    "YouTube met trop de temps à répondre.": "YouTube is taking too long to answer.",
    "Impossible de joindre le site. Vérifie ta connexion.": "Cannot reach the site. Check your connection.",
    "Téléchargeur ouvert sur {address}\nFerme cette fenêtre pour quitter.":
        "Grappi is running at {address}\nClose this window to quit.",
    "La liste est vide.": "The list is empty.",
    # Musique
    "La recherche a échoué. Réessaie, ou lance la mise à jour.": "The search failed. Try again, or run the update.",
    "1 titre": "1 track",
    "{n} titres": "{n} tracks",
    "FLAC sans perte": "Lossless FLAC",
    "Tape un titre, un album ou un artiste.": "Type a song, an album or an artist.",
    "Source inconnue.": "Unknown source.",
    "Format inconnu.": "Unknown format.",
    "La liste des titres n'est pas disponible ici.": "The track list is not available here.",
    "Aucun fichier FLAC en accès libre sur cette fiche.": "No freely accessible FLAC file on this item.",
    "Le téléchargement a été coupé : réessaie.": "The download was cut off: try again.",
    # Pages web
    "Le site renvoie vers une adresse non autorisée.": "The site redirects to an address that is not allowed.",
    "Le site refuse l'accès (erreur {code}).": "The site refuses access (error {code}).",
    "Ce type de fichier n'est pas pris en charge.": "This file type is not supported.",
    "Ce lien ne donne pas un fichier reconnu.": "This link does not lead to a recognised file.",
    "Ce lien ne donne pas un PDF (il faut peut-être être connecté au site).":
        "This link does not lead to a PDF (you may need to be signed in to the site).",
    "Le site renvoie une page au lieu du fichier.": "The site sends a page instead of the file.",
    # Système
    "Où Grappi doit-il ranger ?": "Where should Grappi save files?",
    "Remonté à bord": "Download complete",
}


def tr(text, **values):
    if config.settings()["language"] == "en":
        text = EN.get(text, text)
    return text.format(**values) if values else text
