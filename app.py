#!/usr/bin/env python3
"""Téléchargeur YouTube : petit serveur local + interface dans le navigateur."""

import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import music
import pdf

ROOT = Path(__file__).resolve().parent
DOWNLOADS = Path.home() / "Downloads"
TOKEN = secrets.token_urlsafe(24)
PORT = int(os.environ.get("YTDL_PORT", "8917"))

YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com",
                 "music.youtube.com", "youtu.be", "www.youtube-nocookie.com"}

AUDIO_CHOICES = [
    {"key": "mp3-320", "label": "MP3 320 kbit/s", "note": "lisible partout", "kbps": 320},
    {"key": "mp3-192", "label": "MP3 192 kbit/s", "note": "bon compromis", "kbps": 192},
    {"key": "mp3-128", "label": "MP3 128 kbit/s", "note": "fichier léger", "kbps": 128},
    {"key": "m4a", "label": "M4A (AAC)", "note": "piste d'origine, idéal Apple", "kbps": None},
    {"key": "opus", "label": "Opus", "note": "piste d'origine", "kbps": None},
]

# Windows : pas de fenêtre noire à chaque appel, et de l'UTF-8 partout.
os.environ["PYTHONIOENCODING"] = "utf-8"
PIPES = {"stdin": subprocess.DEVNULL, "encoding": "utf-8", "errors": "replace",
         "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}

videos = {}  # id d'analyse -> {url, title, choices}
jobs = {}    # id de téléchargement -> état


def ytdlp_base():
    if getattr(sys, "frozen", False):
        # Version Windows : Grappi.exe contient yt-dlp, ffmpeg et node.
        bundle = Path(sys._MEIPASS)
        cmd = [sys.executable, "--yt-dlp", "--ffmpeg-location", str(bundle),
               "--js-runtimes", f"node:{bundle / 'node.exe'}"]
    else:
        cmd = [sys.executable, "-m", "yt_dlp"]
        if shutil.which("node"):
            cmd += ["--js-runtimes", "node"]
    cmd += ["--no-playlist", "--no-warnings"]
    return cmd


def check_url(url):
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or parsed.hostname not in YOUTUBE_HOSTS:
        raise ValueError("Ce lien n'est pas un lien YouTube.")


def error_message(stderr):
    lines = [l for l in stderr.splitlines() if l.startswith("ERROR:")]
    return (lines[-1][6:].strip() if lines else stderr.strip()[-300:]) or "Erreur inconnue."


def size_of(fmt, duration):
    if not fmt:
        return 0
    size = fmt.get("filesize") or fmt.get("filesize_approx")
    if not size and fmt.get("tbr") and duration:
        size = fmt["tbr"] * 1000 / 8 * duration
    return int(size or 0)


def build_choices(info):
    """Renvoie (choix vidéo, choix audio) à partir de la sortie JSON de yt-dlp."""
    # Les variantes « -drc » ont un volume compressé : on garde l'original.
    formats = [f for f in info.get("formats") or [] if not str(f.get("format_id")).endswith("-drc")]
    duration = info.get("duration")

    audio_only = [f for f in formats
                  if f.get("vcodec") == "none" and f.get("acodec") not in (None, "none")]

    def best_audio(candidates):
        # La piste d'origine passe avant les doublages automatiques.
        return max(candidates, default=None,
                   key=lambda f: (f.get("language_preference") or 0, f.get("abr") or f.get("tbr") or 0))

    m4a = best_audio([f for f in audio_only if f.get("ext") == "m4a"])
    opus = best_audio([f for f in audio_only if f.get("acodec") == "opus"])
    any_audio = m4a or best_audio(audio_only)

    best_by_height = {}
    for f in formats:
        if f.get("vcodec") in (None, "none") or not f.get("height"):
            continue
        # Petit côté : une vidéo verticale 1080x1920 est bien du « 1080p ».
        quality = min(f["height"], f.get("width") or f["height"])
        h264 = str(f.get("vcodec")).startswith("avc1")
        direct = f.get("protocol") == "https"  # plus fiable que les flux HLS
        rank = (h264, f.get("fps") or 0, direct, f.get("tbr") or 0)
        if quality not in best_by_height or rank > best_by_height[quality][0]:
            best_by_height[quality] = (rank, f)

    video = []
    for quality in sorted(best_by_height, reverse=True):
        (h264, fps, *_), f = best_by_height[quality]
        has_audio = f.get("acodec") not in (None, "none")
        selector = f["format_id"]
        size = size_of(f, duration)
        if not has_audio and any_audio:
            selector += "+" + any_audio["format_id"]
            size += size_of(any_audio, duration)
        video.append({
            "key": f"v{quality}",
            "label": f"{quality}p" + (f" {round(fps)} i/s" if fps > 30 else ""),
            "note": "MP4 compatible partout" if h264 else "MP4 récent : utiliser VLC si QuickTime refuse",
            "size": size,
            "selector": selector,
        })

    audio = []
    if audio_only or any(f.get("acodec") not in (None, "none") for f in formats):
        source = {"m4a": m4a, "opus": opus}
        for choice in AUDIO_CHOICES:
            key, kbps = choice["key"], choice["kbps"]
            if kbps:
                size = int(kbps * 1000 / 8 * duration) if duration else 0
                selector = any_audio["format_id"] if any_audio else "bestaudio/best"
            elif source[key]:
                size = size_of(source[key], duration)
                selector = source[key]["format_id"]
            else:
                continue
            audio.append({**choice, "size": size, "selector": selector})

    return video, audio


def analyze(url):
    check_url(url)
    result = subprocess.run(ytdlp_base() + ["--dump-single-json", "--", url],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90, **PIPES)
    if result.returncode != 0:
        raise ValueError(error_message(result.stderr))
    info = json.loads(result.stdout)
    if info.get("_type") == "playlist":
        raise ValueError("C'est une playlist : colle le lien d'une seule vidéo.")
    if info.get("is_live"):
        raise ValueError("C'est un direct en cours : réessaie une fois terminé.")
    video, audio = build_choices(info)
    video_id = secrets.token_hex(8)
    videos[video_id] = {"url": url, "choices": {c["key"]: c for c in video + audio}}
    return {
        "id": video_id,
        "title": info.get("title"),
        "channel": info.get("channel") or info.get("uploader"),
        "duration": info.get("duration"),
        "thumbnail": info.get("thumbnail"),
        "video": video,
        "audio": audio,
    }


def download_command(url, choice):
    key = choice["key"]
    cmd = ytdlp_base() + ["-f", choice["selector"]]
    if key.startswith("v"):
        suffix = key[1:] + "p"
        cmd += ["--merge-output-format", "mp4", "--remux-video", "mp4"]
    else:
        codec, _, kbps = key.partition("-")
        suffix = f"{codec.upper()} {kbps}".strip()
        cmd += ["-x", "--audio-format", codec]
        if kbps:
            cmd += ["--audio-quality", kbps + "K"]
    cmd += [
        "--embed-metadata",
        "--newline", "--progress",
        "--progress-template", "download:@P|%(progress._percent_str)s|%(progress._speed_str)s|%(progress._eta_str)s",
        "--progress-template", "postprocess:@C",
        "--print", "after_move:@F|%(filepath)s", "--no-simulate",
        "-P", str(DOWNLOADS),
        "-o", f"%(title).150B ({suffix}) [%(id)s].%(ext)s",
        "--", url,
    ]
    return cmd


def run_job(job, cmd):
    try:
        process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **PIPES)
        output = []
        for line in process.stdout:
            line = line.rstrip("\n")
            if line.startswith("@P|"):
                _, percent, speed, eta = (p.strip() for p in line.split("|", 3))
                match = re.search(r"[\d.]+", percent)
                job.update(state="downloading", percent=float(match[0]) if match else 0,
                           speed=speed, eta=eta)
            elif line.startswith("@C"):
                job.update(state="converting")
            elif line.startswith("@I|"):
                _, index, total = line.split("|")
                job.update(state="downloading", percent=0, speed="", eta="", track=f"{index}/{total}")
            elif line.startswith("@F|"):
                path = Path(line[3:])
                job["count"] = job.get("count", 0) + 1
                # Pour un album, on montre le dossier plutôt que le dernier titre.
                job["path"] = str(path.parent if job.get("track") else path)
            else:
                output.append(line)
        if process.wait() == 0:
            job.update(state="done", percent=100)
        elif job.get("track") and job.get("count"):
            total = job["track"].split("/")[1]
            job.update(state="done", percent=100,
                       warning=f"{job['count']} titres sur {total} : les autres sont indisponibles.")
        else:
            job.update(state="error", error=error_message("\n".join(output)))
    except Exception as exc:
        job.update(state="error", error=str(exc))


def reveal(path):
    if sys.platform == "win32":
        subprocess.run(["explorer", "/select,", os.path.normpath(path)])
    else:
        subprocess.run(["open", "-R", path])


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, status, body, content_type="application/json"):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def local_host(self):
        # Empêche un site web de joindre ce serveur via un nom de domaine détourné.
        port = self.server.server_port
        return self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")

    def authorized(self):
        return self.local_host() and self.headers.get("X-Token") == TOKEN

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/" and self.local_host():
            page = (ROOT / "index.html").read_text(encoding="utf-8").replace("__TOKEN__", TOKEN)
            self.send(200, page.encode(), "text/html; charset=utf-8")
        elif parsed.path == "/api/job" and self.authorized():
            job = jobs.get(parse_qs(parsed.query).get("id", [""])[0])
            self.send(200 if job else 404, job or {"error": "Téléchargement introuvable."})
        else:
            self.send(403, {"error": "Accès refusé."})

    def do_POST(self):
        if not self.authorized():
            self.send(403, {"error": "Page périmée : recharge-la."})
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            if length > 10_000:
                raise ValueError("Requête trop grande.")
            data = json.loads(self.rfile.read(length))
            if self.path == "/api/analyze":
                self.send(200, analyze(str(data["url"]).strip()))
            elif self.path == "/api/download":
                video = videos[data["id"]]
                choice = video["choices"][data["key"]]
                job_id = secrets.token_hex(8)
                jobs[job_id] = {"state": "starting", "percent": 0}
                threading.Thread(target=run_job, daemon=True,
                                 args=(jobs[job_id], download_command(video["url"], choice))).start()
                self.send(200, {"job": job_id})
            elif self.path == "/api/music/search":
                results = music.search(ytdlp_base, str(data["query"]), data["source"], data["kind"])
                self.send(200, {"results": results})
            elif self.path == "/api/music/download":
                item = music.items[data["id"]]
                job_id = secrets.token_hex(8)
                job = {"state": "starting", "percent": 0}
                if item["source"] == "archive":
                    target, args = music.download_archive, (job, item)
                else:
                    target, args = run_job, (job, music.command(ytdlp_base, item, data["format"]))
                    if item["kind"] == "album":
                        music.save_cover(music.album_folder(item), item["image"])
                jobs[job_id] = job
                threading.Thread(target=target, args=args, daemon=True).start()
                self.send(200, {"job": job_id})
            elif self.path == "/api/pdf/scan":
                self.send(200, {"results": pdf.scan(str(data["url"]))})
            elif self.path == "/api/pdf/download":
                if data["id"] not in pdf.found:
                    raise KeyError(data["id"])
                job_id = secrets.token_hex(8)
                jobs[job_id] = {"state": "starting", "percent": 0}
                threading.Thread(target=pdf.download, daemon=True, args=(jobs[job_id], data["id"])).start()
                self.send(200, {"job": job_id})
            elif self.path == "/api/reveal":
                path = jobs[data["job"]].get("path")
                if path and Path(path).exists():
                    reveal(path)
                self.send(200, {})
            else:
                self.send(404, {"error": "Inconnu."})
        except KeyError:
            self.send(400, {"error": "Recharge la page et recommence."})
        except subprocess.TimeoutExpired:
            self.send(400, {"error": "YouTube met trop de temps à répondre."})
        except ValueError as exc:
            self.send(400, {"error": str(exc)})
        except OSError:
            self.send(400, {"error": "Impossible de joindre le site. Vérifie ta connexion."})


def main():
    try:
        server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    except OSError:
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    address = f"http://127.0.0.1:{server.server_port}/"
    if os.environ.get("GRAPPI_APP"):
        # Lancé par Grappi.app : on lui donne l'adresse, et on s'arrête avec lui.
        print(address, flush=True)
        threading.Thread(target=lambda: (sys.stdin.read(), os._exit(0)), daemon=True).start()
        server.serve_forever()
    print(f"Téléchargeur ouvert sur {address}\nFerme cette fenêtre pour quitter.")
    if not os.environ.get("YTDL_NO_BROWSER"):
        webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
