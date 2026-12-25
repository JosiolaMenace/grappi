"""Réglages, historique et petites intégrations avec le système."""

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

WINDOWS = sys.platform == "win32"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
DATA = Path(os.environ.get("GRAPPI_DATA") or (
    Path(os.environ.get("APPDATA", Path.home())) / "Grappi" if WINDOWS
    else Path.home() / "Library" / "Application Support" / "Grappi"))
DEFAULTS = {"folder": str(Path.home() / "Downloads" / "Grappi"), "notify": True, "parallel": 3}
# Seuls ces fichiers peuvent être ouverts depuis l'historique ; les autres sont montrés dans leur dossier.
OPENABLE = {".mp4", ".m4a", ".mp3", ".opus", ".flac", ".webm", ".mkv", ".mov", ".wav", ".ogg",
            ".pdf", ".epub", ".jpg", ".jpeg", ".png", ".gif", ".webp"}
lock = threading.Lock()


def read(name, default):
    try:
        return json.loads((DATA / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write(name, value):
    DATA.mkdir(parents=True, exist_ok=True)
    partial = DATA / (name + ".part")
    partial.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding="utf-8")
    partial.replace(DATA / name)


def settings():
    return {**DEFAULTS, **read("reglages.json", {})}


def save_settings(changes):
    with lock:
        current = settings()
        if "notify" in changes:
            current["notify"] = bool(changes["notify"])
        if "parallel" in changes:
            current["parallel"] = max(1, min(5, int(changes["parallel"])))
        if "folder" in changes:
            current["folder"] = str(changes["folder"])
        write("reglages.json", current)
    return current


def folder(kind):
    """Dossier de rangement : Vidéo, Audio, PDF, Images ou Documents."""
    return Path(settings()["folder"]) / kind


def history():
    return read("historique.json", [])


def remember(entry_id, label, path):
    with lock:
        entries = [{"id": entry_id, "label": label, "path": str(path), "time": time.time()}] + history()
        write("historique.json", entries[:300])


def forget_all():
    with lock:
        write("historique.json", [])


def reveal(path):
    if WINDOWS:
        subprocess.run(["explorer", "/select,", os.path.normpath(path)])
    else:
        subprocess.run(["open", "-R", path])


def open_file(path):
    if Path(path).suffix.lower() not in OPENABLE:
        return reveal(path)
    if WINDOWS:
        os.startfile(path)
    else:
        subprocess.run(["open", path])


def choose_folder():
    """Fenêtre de choix du système ; renvoie None si on annule."""
    if WINDOWS:
        script = ("Add-Type -AssemblyName System.Windows.Forms;"
                  "$d=New-Object System.Windows.Forms.FolderBrowserDialog;"
                  "if($d.ShowDialog() -eq 'OK'){[Console]::OutputEncoding=[Text.Encoding]::UTF8;$d.SelectedPath}")
        command = ["powershell", "-NoProfile", "-STA", "-Command", script]
    else:
        command = ["osascript", "-e", 'POSIX path of (choose folder with prompt "Où Grappi doit-il ranger ?")']
    result = subprocess.run(command, capture_output=True, encoding="utf-8", errors="replace",
                            creationflags=NO_WINDOW)
    return result.stdout.strip() or None


def notify(label):
    if WINDOWS or not settings()["notify"]:
        return
    # Le titre passe en argument : il n'est jamais interprété comme du code.
    subprocess.run(["osascript", "-e", "on run argv", "-e",
                    'display notification (item 1 of argv) with title "Grappi" subtitle "Remonté à bord"',
                    "-e", "end run", label[:200]], capture_output=True)
