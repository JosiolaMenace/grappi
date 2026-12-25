"""Téléchargements en cours : suivi, annulation et nettoyage."""

import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re

WINDOWS = sys.platform == "win32"
# Windows : pas de fenêtre noire à chaque appel, et de l'UTF-8 partout.
os.environ["PYTHONIOENCODING"] = "utf-8"
PIPES = {"stdin": subprocess.DEVNULL, "encoding": "utf-8", "errors": "replace",
         "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
PROGRESS = [
    "--newline", "--progress",
    "--progress-template", "download:@P|%(progress._percent_str)s|%(progress._speed_str)s|%(progress._eta_str)s",
    "--progress-template", "postprocess:@C",
    "--print", "after_move:@F|%(filepath)s", "--no-simulate",
]


from i18n import tr


class Cancelled(Exception):
    pass


def kill_tree(process):
    """Arrête yt-dlp et les programmes qu'il a lancés (ffmpeg, node)."""
    if process.poll() is not None:
        return
    if WINDOWS:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True,
                       creationflags=PIPES["creationflags"])
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


class Job(dict):
    """L'état envoyé à la page, plus de quoi interrompre le travail."""

    def __init__(self):
        super().__init__(state="starting", percent=0)
        self.cancelled = threading.Event()
        self.lock = threading.Lock()
        self.processes = set()
        self.temporary = set()  # dossiers de travail de yt-dlp
        self.partials = set()  # fichiers en cours d'écriture par Grappi

    def cancel(self):
        with self.lock:
            self.cancelled.set()
            for process in self.processes:
                kill_tree(process)

    def check(self):
        if self.cancelled.is_set():
            raise Cancelled

    def clean_up(self):
        for folder in list(self.temporary):
            shutil.rmtree(folder, ignore_errors=True)
            self.temporary.discard(folder)
        for partial in list(self.partials):
            try:
                partial.unlink(missing_ok=True)
                self.partials.discard(partial)
            except OSError:  # Windows : fichier encore ouvert
                pass


def run_ytdlp(job, command, url, folder, name, on_line, timeout=None):
    """Lance yt-dlp en travaillant dans un dossier temporaire, effacé quoi qu'il arrive.

    Seul le fichier terminé est déplacé dans « folder » : une annulation ne laisse rien.
    Renvoie (réussi, chemin du fichier, messages).
    """
    job.check()
    folder.mkdir(parents=True, exist_ok=True)
    temporary = tempfile.mkdtemp(prefix=".grappi-", dir=folder)
    job.temporary.add(temporary)
    full = command + PROGRESS + ["-P", f"home:{folder}", "-P", f"temp:{temporary}", "-o", name, "--", url]
    path, output, timer = None, [], None
    try:
        with job.lock:
            job.check()
            process = subprocess.Popen(full, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                       start_new_session=not WINDOWS, **PIPES)
            job.processes.add(process)
        if timeout:
            timer = threading.Timer(timeout, kill_tree, [process])
            timer.start()
        for line in process.stdout:
            line = line.rstrip("\n")
            if line.startswith("@F|"):
                path = Path(line[3:])
            elif line.startswith("@"):
                on_line(line)
            else:
                output.append(line)
        process.stdout.close()
        success = process.wait() == 0
        job.processes.discard(process)
        job.check()
        return success, path, "\n".join(output)
    finally:
        if timer:
            timer.cancel()
        shutil.rmtree(temporary, ignore_errors=True)
        job.temporary.discard(temporary)


def download_many(job, folder, entries, parallel=4):
    """Plusieurs fichiers yt-dlp à la fois. entries : liste de (commande, adresse, nom)."""
    total = len(entries)
    progress = [0.0] * total
    finished, failed = [], []

    def refresh():
        job.update(state="downloading", speed="", eta="", track=f"{len(finished) + len(failed)}/{total}",
                   percent=sum(progress) / total)

    def one(index, entry):
        def on_line(line):
            if line.startswith("@P|"):
                match = re.search(r"[\d.]+", line.split("|")[1])
                progress[index] = float(match[0]) if match else 0
                refresh()

        command, url, name = entry
        success, _, _ = run_ytdlp(job, command, url, folder, name, on_line)
        (finished if success else failed).append(index)
        progress[index] = 100
        refresh()

    if not total:
        raise ValueError(tr("La liste est vide."))
    refresh()
    with ThreadPoolExecutor(parallel) as pool:
        list(pool.map(one, range(total), entries))
    return len(finished), total


def finish_many(job, folder, done, total):
    job.check()
    if not done:
        raise ValueError(tr("Aucun fichier n'a pu être téléchargé."))
    job.update(state="done", percent=100, path=str(folder))
    if done < total:
        job["warning"] = tr("{done} sur {total} : les autres sont indisponibles.", done=done, total=total)
