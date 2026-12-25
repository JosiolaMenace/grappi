#!/usr/bin/env python3
"""Grappi : petit serveur local et son interface."""

import glob
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

import config
import music
import tasks
import web
from i18n import tr
from tasks import PIPES, Job

ROOT = Path(__file__).resolve().parent
TOKEN = secrets.token_urlsafe(24)
PORT = int(os.environ.get("YTDL_PORT", "8917"))

AUDIO_CHOICES = [
    {"key": "mp3-320", "label": "MP3 320 kbit/s", "note": "lisible partout", "kbps": 320},
    {"key": "mp3-192", "label": "MP3 192 kbit/s", "note": "bon compromis", "kbps": 192},
    {"key": "mp3-128", "label": "MP3 128 kbit/s", "note": "fichier léger", "kbps": 128},
    {"key": "m4a", "label": "M4A (AAC)", "note": "piste d'origine, idéal Apple", "kbps": None},
    {"key": "opus", "label": "Opus", "note": "piste d'origine", "kbps": None},
]

videos = {}  # id d'analyse -> {url, title, choices}
jobs = {}    # id de téléchargement -> état
running = threading.Condition()
active = 0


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
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError(tr("Colle une adresse qui commence par http ou https."))


def error_message(stderr):
    lines = [l for l in stderr.splitlines() if l.startswith("ERROR:")]
    return (lines[-1][6:].strip() if lines else stderr.strip()[-300:]) or tr("Erreur inconnue.")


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
        if f.get("vcodec") == "none" or not f.get("height"):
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
        has_audio = f.get("acodec") != "none"
        selector = f["format_id"]
        size = size_of(f, duration)
        if not has_audio and any_audio:
            selector += "+" + any_audio["format_id"]
            size += size_of(any_audio, duration)
        video.append({
            "key": f"v{quality}",
            "label": f"{quality}p" + (" " + tr("{fps} i/s", fps=round(fps)) if fps > 30 else ""),
            "note": tr("MP4 compatible partout") if h264 else tr("MP4 récent : utiliser VLC si QuickTime refuse"),
            "quality": quality,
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
            audio.append({**choice, "note": tr(choice["note"]), "size": size, "selector": selector})

    only_audio = formats and all(f.get("vcodec") == "none" for f in formats)
    if not video and not only_audio:  # le site n'annonce aucune résolution
        video.append({"key": "vbest", "label": tr("Meilleure qualité"), "note": "MP4", "size": 0,
                      "selector": "bv*+ba/b"})
    if not audio:
        audio = [{**c, "note": tr(c["note"]), "size": 0, "selector": "ba/b"} for c in AUDIO_CHOICES if c["kbps"]]

    return video, audio


def playlist_choices():
    note = tr("toute la liste")
    video = [{"key": f"v{h}", "label": tr("MP4 jusqu'à {h}p", h=h), "note": note, "size": 0,
              "selector": f"bv*[height<={h}][vcodec^=avc1]+ba[ext=m4a]/bv*[height<={h}]+ba/b"}
             for h in (1080, 720, 480)]
    audio = [{"key": k, "label": label, "note": note, "size": 0, "selector": selector}
             for k, label, selector in (("mp3-192", "MP3 192 kbit/s", "ba/b"),
                                        ("m4a", "M4A (AAC)", "ba[ext=m4a]/ba/b"))]
    return video, audio


def unavailable(entry):
    """Vidéo privée ou supprimée dans une playlist YouTube."""
    title = entry.get("title")
    return title in ("[Private video]", "[Deleted video]") or (not title and "youtube.com" in entry["url"])


def playlist_of(url):
    """Un lien « vidéo dans une playlist » : l'adresse de la playlist entière, sinon rien."""
    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    ident = query.get("list", [""])[0]
    # Les « Mix » (RD…) sont sans fin : on ne les propose pas.
    if not (parsed.hostname or "").endswith(("youtube.com", "youtu.be")) or not ident or ident.startswith("RD"):
        return None
    return "https://www.youtube.com/playlist?" + urlencode({"list": ident})


def analyze(url):
    check_url(url)
    result = subprocess.run(ytdlp_base() + ["--flat-playlist", "--dump-single-json", "--", url],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120, **PIPES)
    if result.returncode != 0:
        message = error_message(result.stderr)
        if re.search(r"logged.in|log in|sign in|--cookies|private video", message, re.I):
            message = tr("Ce site demande d'être connecté à un compte pour cette vidéo : Grappi ne le fait pas.")
        if "Unsupported URL" in message:
            message = tr("Pas de vidéo repérée ici. Essaie l'onglet « Page web ».")
        raise ValueError(message)
    info = json.loads(result.stdout)
    video_id = secrets.token_hex(8)
    common = {"id": video_id, "title": info.get("title") or tr("Sans titre"),
              "channel": info.get("channel") or info.get("uploader"),
              "thumbnail": info.get("thumbnail") or ((info.get("thumbnails") or [{}])[-1].get("url"))}
    if info.get("_type") == "playlist":
        listed = [e for e in info.get("entries") or [] if e and e.get("url")]
        available = [(position, e["url"]) for position, e in enumerate(listed, 1) if not unavailable(e)]
        entries = available[:200]
        if not entries:
            raise ValueError(tr("Cette liste est vide ou privée."))
        video, audio = playlist_choices()
        videos[video_id] = {"url": url, "title": common["title"], "entries": entries,
                            "choices": {c["key"]: c for c in video + audio}}
        notes = []
        if len(listed) > len(available):
            notes.append(tr("{n} privées ou supprimées, ignorées", n=len(listed) - len(available)))
        if len(available) > len(entries):
            notes.append(tr("limité aux {n} premières", n=len(entries)))
        return {**common, "count": len(entries), "note": " · ".join(notes), "video": video, "audio": audio}
    if info.get("is_live"):
        raise ValueError(tr("C'est un direct en cours : réessaie une fois terminé."))
    video, audio = build_choices(info)
    thumbnail = None
    if common["thumbnail"] and (web.is_local(url) or not web.is_local(common["thumbnail"])):
        thumbnail = web.register(common["thumbnail"], url, "image", common["title"])["id"]
        web.found[thumbnail]["name"] = common["title"]
    videos[video_id] = {"url": url, "title": common["title"], "thumbnail": thumbnail,
                        "choices": {c["key"]: c for c in video + audio}}
    return {**common, "duration": info.get("duration"), "video": video, "audio": audio,
            "playlist": playlist_of(url),
            "has_thumbnail": bool(thumbnail)}


def seconds(text):
    """« 90 », « 1:30 » ou « 1:02:03 » en secondes ; None si vide."""
    text = str(text or "").strip()
    if not text:
        return None
    if not re.fullmatch(r"(\d+:){0,2}\d+", text):
        raise ValueError(tr("Écris les temps comme 1:30 ou 1:02:03."))
    total = 0
    for part in text.split(":"):
        total = total * 60 + int(part)
    return total


def suffix_of(key):
    """La qualité, telle qu'elle apparaît dans le nom du fichier."""
    if key.startswith("v"):
        return tr("vidéo") if key == "vbest" else key[1:] + "p"
    codec, _, kbps = key.partition("-")
    return f"{codec.upper()} {kbps}".strip()


def download_command(url, choice, clip=(None, None)):
    key = choice["key"]
    cmd = ytdlp_base() + ["-f", choice["selector"]]
    is_video = key.startswith("v")
    suffix = suffix_of(key)
    if is_video:
        cmd += ["--merge-output-format", "mp4", "--remux-video", "mp4"]
    else:
        codec, _, kbps = key.partition("-")
        cmd += ["-x", "--audio-format", codec]
        if kbps:
            cmd += ["--audio-quality", kbps + "K"]
    start_at, end_at = clip
    if start_at is not None or end_at is not None:
        if end_at is not None and end_at <= (start_at or 0):
            raise ValueError(tr("La fin de l'extrait doit venir après le début."))
        cmd += ["--download-sections", f"*{start_at or 0}-{'inf' if end_at is None else end_at}",
                "--force-keyframes-at-cuts"]
        suffix += ", " + tr("extrait {start}-{end} s", start=start_at or 0, end=tr("fin") if end_at is None else end_at)
    cmd += ["--embed-metadata"]
    folder = config.folder("Vidéo" if is_video else "Audio")
    return cmd, url, folder, f"%(title).150B ({suffix}) [%(id).40B].%(ext)s"


def run_job(job, command, url, folder, name, subtitles=False):
    """Un seul fichier avec yt-dlp."""
    def on_line(line):
        if line.startswith("@P|"):
            _, percent, speed, eta = (p.strip() for p in line.split("|", 3))
            match = re.search(r"[\d.]+", percent)
            job.update(state="downloading", percent=float(match[0]) if match else 0, speed=speed, eta=eta)
        elif line.startswith("@C"):
            job.update(state="converting")

    job.update(state="converting")
    success, path, output = tasks.run_ytdlp(job, command, url, folder, name, on_line)
    if not success:
        raise ValueError(error_message(output))
    if subtitles and path:
        # La vidéo est déjà là : rien de ce qui suit ne doit la faire passer pour perdue.
        try:
            if not fetch_subtitles(job, url, path):
                job["warning"] = tr("Vidéo remontée, mais sans sous-titres français ou anglais.")
        except tasks.Cancelled:
            job["warning"] = tr("Vidéo remontée, sous-titres annulés.")
        except OSError:
            job["warning"] = tr("Vidéo remontée, mais sans sous-titres français ou anglais.")
    job.update(state="done", percent=100, path=str(path or folder))


def fetch_subtitles(job, url, video):
    """Sous-titres à côté de la vidéo, au même nom : les lecteurs les chargent tout seuls."""
    command = ytdlp_base() + ["--skip-download", "--write-subs", "--write-auto-subs", "--ignore-errors",
                              "--sub-langs", "fr,en,fr-orig,en-orig", "--convert-subs", "srt"]
    name = video.stem.replace("%", "%%") + ".%(ext)s"
    # Comme la vidéo : annulable, et les fichiers inachevés sont effacés.
    tasks.run_ytdlp(job, command, url, video.parent, name, lambda line: None, timeout=120)
    # Ceux d'un téléchargement précédent comptent aussi.
    return any(video.parent.glob(glob.escape(video.stem) + ".*.srt"))


def download_playlist(job, video, choice):
    is_video = choice["key"].startswith("v")
    folder = config.folder("Vidéo" if is_video else "Audio") / music.clean(video["title"])
    entries = []
    for number, url in video["entries"]:
        command = download_command(url, choice)[0]
        entries.append((command, url, f"{number:03d} - %(title).110B ({suffix_of(choice['key'])}) [%(id).40B].%(ext)s"))
    tasks.finish_many(job, folder, *tasks.download_many(job, folder, entries, 3))


def download_web(job, ids, title):
    """Un ou plusieurs fichiers d'une page web."""
    if len(ids) == 1:
        return web.download(job, ids[0])
    done, failed, paths = 0, 0, []
    for index, item_id in enumerate(ids, 1):
        job.check()
        single = Job()
        single.cancelled = job.cancelled
        single.partials = job.partials
        try:
            web.download(single, item_id, title or tr("Page web"))
            done += 1
            paths.append(single["path"])
        except (ValueError, OSError, HTTPException):
            failed += 1
        job.update(state="downloading", speed="", eta="", track=f"{index}/{len(ids)}",
                   percent=index * 100 / len(ids))
    if not done:
        raise ValueError(tr("Aucun fichier n'a pu être téléchargé."))
    job.update(state="done", percent=100, path=paths[0])
    if failed:
        job["warning"] = tr("{done} sur {total} : les autres sont indisponibles.", done=done, total=len(ids))


def start(label, target, *args):
    """Lance target(job, *args) en arrière-plan et renvoie l'identifiant du téléchargement."""
    job_id = secrets.token_hex(8)
    job = jobs[job_id] = Job()

    def work():
        global active
        slot = False
        try:
            # File d'attente : pas plus de N téléchargements à la fois.
            with running:
                while active >= config.settings()["parallel"]:
                    job.check()
                    job.update(state="queued")
                    running.wait(0.3)
                job.check()
                active += 1
                slot = True
            job.update(state="starting")
            target(job, *args)
        except tasks.Cancelled:
            job.update(state="cancelled")
        except HTTPException:
            job.update(state="error", error=tr("La connexion a été coupée : réessaie."))
        except Exception as exc:
            job.update(state="error", error=str(exc))
        finally:
            # Un travail terminé le reste : son fichier est bien là.
            if job.cancelled.is_set() and job.get("state") != "done":
                job.update(state="cancelled")
            job.clean_up()
            if slot:
                with running:
                    active -= 1
                    running.notify_all()
            if job.get("state") == "done":
                config.remember(job_id, label, job.get("path", ""))
                config.notify(label)

    threading.Thread(target=work, daemon=True).start()
    return job_id


def shutdown():
    """À la fermeture : arrête les téléchargements et efface leurs fichiers partiels."""
    for job in list(jobs.values()):
        if job.get("state") not in ("done", "error", "cancelled"):
            job.cancel()
    deadline = time.time() + 3
    while time.time() < deadline and any(job.temporary or job.partials for job in list(jobs.values())):
        time.sleep(0.05)
    for job in list(jobs.values()):
        job.clean_up()


class Handler(BaseHTTPRequestHandler):
    timeout = 30  # une requête restée en suspens ne bloque pas un fil pour toujours

    def log_message(self, *args):
        pass

    def send(self, status, body, content_type="application/json", headers={}):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def local_host(self):
        # Empêche un site web de joindre ce serveur via un nom de domaine détourné.
        port = self.server.server_port
        return self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")

    def authorized(self):
        given = self.headers.get("X-Token") or ""
        return self.local_host() and secrets.compare_digest(given.encode(), TOKEN.encode())

    def do_GET(self):
        parsed = urlparse(self.path)
        # La page contient le jeton : seul qui connaît l'adresse complète la reçoit.
        key = parse_qs(parsed.query).get("k", [""])[0]
        if parsed.path == "/" and self.local_host() and secrets.compare_digest(key.encode(), TOKEN.encode()):
            nonce = secrets.token_urlsafe(16)
            page = (ROOT / "index.html").read_text(encoding="utf-8")
            page = page.replace("__LANG__", config.settings()["language"]).replace("__TOKEN__", TOKEN).replace("<script>", f'<script nonce="{nonce}">')
            self.send(200, page.encode(), "text/html; charset=utf-8", {
                "Content-Security-Policy": "default-src 'none'; "
                f"script-src 'nonce-{nonce}'; style-src 'unsafe-inline'; img-src http: https: data:; "
                "connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'",
                "Referrer-Policy": "no-referrer"})
        elif parsed.path == "/api/job" and self.authorized():
            job = jobs.get(parse_qs(parsed.query).get("id", [""])[0])
            self.send(200 if job else 404, job or {"error": tr("Téléchargement introuvable.")})
        elif parsed.path == "/api/state" and self.authorized():
            entries = [{**e, "exists": Path(e["path"]).exists()} for e in config.history()[:100]]
            self.send(200, {"settings": config.settings(), "history": entries})
        else:
            self.send(403, {"error": tr("Accès refusé.")})

    def do_POST(self):
        if not self.authorized():
            self.send(403, {"error": tr("Page périmée : recharge-la.")})
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 <= length <= 100_000:
                raise ValueError(tr("Requête trop grande."))
            data = json.loads(self.rfile.read(length))
            if self.path == "/api/analyze":
                self.send(200, analyze(str(data["url"]).strip()))
            elif self.path == "/api/download":
                video = videos[data["id"]]
                choice = video["choices"][data["key"]]
                label = f"{video['title']} — {choice['label']}"
                if "entries" in video:
                    job_id = start(label, download_playlist, video, choice)
                else:
                    clip = (seconds(data.get("start")), seconds(data.get("end")))
                    plan = download_command(video["url"], choice, clip)
                    subtitles = bool(data.get("subtitles")) and choice["key"].startswith("v") and clip == (None, None)
                    job_id = start(label, run_job, *plan, subtitles)
                self.send(200, {"job": job_id})
            elif self.path == "/api/thumbnail":
                video = videos[data["id"]]
                self.send(200, {"job": start(video["title"] + " — " + tr("miniature"), web.download, video["thumbnail"])})
            elif self.path == "/api/music/search":
                results = music.search(ytdlp_base, str(data["query"]), data["source"], data["kind"])
                self.send(200, {"results": results})
            elif self.path == "/api/music/tracks":
                self.send(200, {"results": music.tracks(ytdlp_base, data["id"])})
            elif self.path == "/api/music/download":
                item = music.items[data["id"]]
                label = " — ".join(x for x in (item["artist"], item["title"]) if x)
                if item["source"] == "archive":
                    job_id = start(label, music.download_archive, item)
                else:
                    plan = music.command(ytdlp_base, item, data["format"])  # valide le format
                    if item["kind"] == "album":
                        job_id = start(label, music.download_album, ytdlp_base, item, data["format"])
                    else:
                        job_id = start(label, run_job, *plan)
                self.send(200, {"job": job_id})
            elif self.path == "/api/web/scan":
                self.send(200, web.scan(str(data["url"])))
            elif self.path == "/api/web/download":
                ids = [i for i in data["ids"] if i in web.found][:200]
                if not ids:
                    raise KeyError("ids")
                title = str(data.get("title") or "")[:150]
                label = str(data.get("label") or title or tr("Page web"))[:200]
                self.send(200, {"job": start(label, download_web, ids, title)})
            elif self.path == "/api/cancel":
                jobs[data["job"]].cancel()
                self.send(200, {})
            elif self.path == "/api/reveal":
                path = jobs[data["job"]].get("path")
                if path and Path(path).exists():
                    config.reveal(path)
                self.send(200, {})
            elif self.path in ("/api/history/open", "/api/history/reveal"):
                entry = next((e for e in config.history() if e["id"] == data["id"]), None)
                if not entry or not Path(entry["path"]).exists():
                    raise ValueError(tr("Ce fichier n'est plus à cet endroit."))
                (config.open_file if self.path.endswith("open") else config.reveal)(entry["path"])
                self.send(200, {})
            elif self.path == "/api/history/clear":
                config.forget_all()
                self.send(200, {})
            elif self.path == "/api/settings":
                changes = {k: data[k] for k in ("notify", "parallel", "language") if k in data}
                self.send(200, config.save_settings(changes))
            elif self.path == "/api/settings/folder":
                chosen = config.choose_folder()  # le dossier vient de la fenêtre du système, pas de la page
                self.send(200, config.save_settings({"folder": chosen}) if chosen else config.settings())
            else:
                self.send(404, {"error": tr("Inconnu.")})
        except (KeyError, TypeError):
            self.send(400, {"error": tr("Recharge la page et recommence.")})
        except subprocess.TimeoutExpired:
            self.send(400, {"error": tr("YouTube met trop de temps à répondre.")})
        except ValueError as exc:
            self.send(400, {"error": str(exc)})
        except (OSError, HTTPException):
            self.send(400, {"error": tr("Impossible de joindre le site. Vérifie ta connexion.")})


def address_of(server):
    return f"http://127.0.0.1:{server.server_port}/?k={TOKEN}"


def main():
    try:
        server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    except OSError:
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    address = address_of(server)
    if os.environ.get("GRAPPI_APP"):
        # Lancé par Grappi.app : on lui donne l'adresse, et on s'arrête avec lui.
        print(address, flush=True)
        threading.Thread(target=lambda: (sys.stdin.read(), shutdown(), os._exit(0)), daemon=True).start()
        server.serve_forever()
    print(tr("Téléchargeur ouvert sur {address}\nFerme cette fenêtre pour quitter.", address=address))
    if not os.environ.get("YTDL_NO_BROWSER"):
        webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        shutdown()


if __name__ == "__main__":
    main()
