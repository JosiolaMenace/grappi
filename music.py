"""Recherche et téléchargement de musique : YouTube Music, SoundCloud, Internet Archive."""

import html
import json
import re
import secrets
import subprocess
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPException
from pathlib import Path
from urllib.parse import quote, quote_plus, urlencode

import config
import tasks
from i18n import tr

PARALLEL = 4  # titres d'un album téléchargés en même temps
FORMATS = {"m4a", "opus", "mp3"}

items = {}  # id de résultat -> ce qu'il faut pour le télécharger


def fetch_json(url):
    request = urllib.request.Request(url, headers={"User-Agent": "Grappi/1.0"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def clean(name):
    """Rend un nom utilisable comme fichier ou dossier."""
    name = re.sub(r'[/\\:*?"<>|\x00-\x1f]+', " ", str(name)).strip(" .")[:120] or tr("Sans titre")
    # Windows refuse ces noms, avec ou sans extension.
    return "_" + name if re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", name) else name


def register(source, kind, ref, title, artist, image="", detail=""):
    item_id = secrets.token_hex(8)
    items[item_id] = {"source": source, "kind": kind, "ref": ref, "title": title, "artist": artist,
                      "image": image}
    return {"id": item_id, "source": source, "kind": kind, "title": title,
            "artist": artist, "image": image, "detail": detail}


def flat(base, url, *extra):
    result = subprocess.run(base() + ["--flat-playlist", "-J", *extra, "--", url],
                            stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", errors="replace",
                            timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if result.returncode != 0:
        raise ValueError(tr("La recherche a échoué. Réessaie, ou lance la mise à jour."))
    return json.loads(result.stdout)


def artist_name(name):
    return re.sub(r" - Topic$", "", name or "")


def ytm_songs(base, query):
    url = f"https://music.youtube.com/search?q={quote_plus(query)}#songs"
    entries = flat(base, url, "-I", "1:10")["entries"]

    def describe(entry):
        watch = quote(f"https://www.youtube.com/watch?v={entry['id']}", safe="")
        try:
            artist = artist_name(fetch_json(f"https://www.youtube.com/oembed?format=json&url={watch}")["author_name"])
        except (OSError, KeyError, ValueError):
            artist = ""
        return register("youtube", "song", entry["url"], entry.get("title") or tr("Sans titre"), artist,
                        f"https://i.ytimg.com/vi/{entry['id']}/mqdefault.jpg")

    with ThreadPoolExecutor(8) as pool:
        return list(pool.map(describe, entries))


def ytm_albums(base, query):
    url = f"https://music.youtube.com/search?q={quote_plus(query)}#albums"
    entries = flat(base, url, "-I", "1:8")["entries"]

    def describe(entry):
        try:
            album = flat(base, entry["url"])
        except (ValueError, subprocess.TimeoutExpired):
            return None
        tracks = [t for t in album.get("entries") or [] if t]
        if not tracks:
            return None
        title = re.sub(r"^Album - ", "", album.get("title") or "Album")
        artist = artist_name(tracks[0].get("channel") or tracks[0].get("uploader"))
        thumbs = album.get("thumbnails") or []
        # La plus grande des adresses signées : « maxresdefault » sans signature renvoie une image grise.
        signed = [t for t in thumbs if "sqp=" in t["url"]] or thumbs
        image = signed[-1]["url"] if signed else ""
        return register("youtube", "album", album["webpage_url"], title, artist, image,
                        tr("{n} titres", n=len(tracks)) if len(tracks) > 1 else tr("1 titre"))

    with ThreadPoolExecutor(8) as pool:
        return [r for r in pool.map(describe, entries) if r]


def soundcloud(base, query):
    results = []
    for e in flat(base, f"scsearch15:{query}")["entries"]:
        # Les titres réservés aux abonnés ne donnent qu'un extrait de 30 s : on les écarte.
        if (e.get("duration") or 0) <= 31:
            continue
        thumbs = e.get("thumbnails") or []
        minutes, seconds = divmod(int(e["duration"]), 60)
        results.append(register("soundcloud", "song", e.get("webpage_url") or e["url"],
                                e.get("title") or tr("Sans titre"), e.get("uploader") or "",
                                thumbs[-1]["url"] if thumbs else "", f"{minutes}:{seconds:02d}"))
    return results


def archive(query):
    words = re.sub(r"[^\w\s'-]", " ", query).strip()
    if not words:
        return []
    params = urlencode({"q": f"({words}) AND mediatype:audio AND format:Flac",
                        "fl[]": ["identifier", "title", "creator"], "rows": 15,
                        "sort[]": "downloads desc", "output": "json"}, doseq=True)
    docs = fetch_json(f"https://archive.org/advancedsearch.php?{params}")["response"]["docs"]
    results = []
    for doc in docs:
        creator = doc.get("creator") or ""
        if isinstance(creator, list):
            creator = ", ".join(creator)
        ident = doc["identifier"]
        results.append(register("archive", "album", ident, html.unescape(str(doc.get("title") or ident)),
                                creator, f"https://archive.org/services/img/{quote(ident)}", tr("FLAC sans perte")))
    return results


def search(base, query, source, kind):
    query = query.strip()[:200]
    if not query:
        raise ValueError(tr("Tape un titre, un album ou un artiste."))
    if source == "youtube":
        return ytm_albums(base, query) if kind == "album" else ytm_songs(base, query)
    if source == "soundcloud":
        return soundcloud(base, query)
    if source == "archive":
        return archive(query)
    raise ValueError(tr("Source inconnue."))


def command(base, item, fmt):
    """Commande yt-dlp pour un titre ou un album (YouTube Music, SoundCloud)."""
    if fmt not in FORMATS:
        raise ValueError(tr("Format inconnu."))
    cmd = base() + ["-x", "--embed-metadata"]  # aucune image dans les fichiers audio
    if fmt == "mp3":
        cmd += ["-f", "ba/b", "--audio-format", "mp3", "--audio-quality", "320K"]
    elif item["source"] == "soundcloud":
        cmd += ["-f", "ba/b", "--audio-format", "best"]  # on garde l'original, sans ré-encodage
    elif fmt == "m4a":
        cmd += ["-f", "ba[ext=m4a]/ba", "--audio-format", "m4a"]
    else:
        cmd += ["-f", "ba[acodec=opus][format_id!$=-drc]/ba", "--audio-format", "opus"]

    name = f"%(artist,uploader).80B - %(title).120B ({fmt}).%(ext)s"
    return cmd, item["ref"], config.folder("Audio"), name


def album_entries(base, item):
    return [t for t in flat(base, item["ref"], "--yes-playlist")["entries"] if t]


def tracks(base, item_id):
    """Les titres d'un album, pour en choisir un seul."""
    item = items[item_id]
    if item["kind"] != "album" or item["source"] != "youtube":
        raise ValueError(tr("La liste des titres n'est pas disponible ici."))
    return [register("youtube", "song", t["url"], t.get("title") or tr("Sans titre"), item["artist"])
            for t in album_entries(base, item)]


def download_album(job, base, item, fmt):
    """Télécharge un album, plusieurs titres à la fois."""
    entries = []
    for number, track in enumerate(album_entries(base, item), 1):
        cmd = command(base, {**item, "kind": "song", "ref": track["url"]}, fmt)[0]
        cmd += ["--ppa", f"Metadata+ffmpeg_o:-metadata track={number}"]
        entries.append((cmd, track["url"], f"{number:02d} - %(title).120B ({fmt}).%(ext)s"))
    job.check()
    folder = album_folder(item)
    existed = folder.exists()
    save_cover(folder, item["image"])
    done = 0
    try:
        done, total = tasks.download_many(job, folder, entries, PARALLEL)
    finally:
        # Annulé avant le premier titre : on ne laisse pas un dossier avec la seule pochette.
        if not existed and folder.exists() and not any(p.suffix != ".jpg" and p.is_file() for p in folder.iterdir()):
            (folder / "cover.jpg").unlink(missing_ok=True)
            try:
                folder.rmdir()
            except OSError:
                pass
    tasks.finish_many(job, folder, done, total)


def save_cover(folder, url):
    """Une seule pochette par album, à côté des titres. Son absence n'est pas une erreur."""
    target = folder / "cover.jpg"
    if target.exists() or not url.startswith("https://"):
        return
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "Grappi/1.0"})
        with urllib.request.urlopen(request, timeout=30) as response:
            data = response.read(10_000_000)
            if len(data) < min(int(response.headers.get("Content-Length") or 0), 10_000_000):
                return
        folder.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    except (OSError, HTTPException):
        pass


def album_folder(item):
    return config.folder("Audio") / clean(f"{item['artist']} - {item['title']}" if item["artist"] else item["title"])


def archive_target(folder, name, taken):
    """Chemin d'un fichier de la fiche : sous-dossiers (disques) et extension conservés."""
    *parents, last = name.split("/")
    for parent in parents:
        folder = folder / clean(parent)
    stem, suffix = clean(Path(last).stem), clean(Path(last).suffix or "flac")
    target, number = folder / f"{stem}.{suffix}", 2
    while str(target).lower() in taken:  # deux noms identiques une fois raccourcis
        target, number = folder / f"{stem} ({number}).{suffix}", number + 1
    taken.add(str(target).lower())
    return target


def download_archive(job, item):
    """Télécharge les fichiers FLAC d'une fiche Internet Archive."""
    partial = None
    try:
        ident = item["ref"]
        meta = fetch_json(f"https://archive.org/metadata/{quote(ident)}")
        files = [f for f in meta.get("files", [])
                 if "flac" in f.get("format", "").lower() and f.get("private") != "true"]
        if not files:
            raise ValueError(tr("Aucun fichier FLAC en accès libre sur cette fiche."))
        folder = album_folder(item)
        folder.mkdir(parents=True, exist_ok=True)
        job["path"] = str(folder)
        save_cover(folder, item["image"])
        taken = set()
        for index, file in enumerate(files, 1):
            target = archive_target(folder, file["name"], taken)
            job.update(state="downloading", percent=0, track=f"{index}/{len(files)}", speed="", eta="")
            job.check()
            # Un fichier plus court qu'annoncé (ancienne coupure) est repris.
            size = str(file.get("size") or "")
            if target.exists() and (not size.isdigit() or target.stat().st_size >= int(size)):
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            partial = target.with_name(target.name + f".{secrets.token_hex(3)}.part")
            job.partials.add(partial)
            url = f"https://archive.org/download/{quote(ident)}/{quote(file['name'])}"
            request = urllib.request.Request(url, headers={"User-Agent": "Grappi/1.0"})
            with urllib.request.urlopen(request, timeout=60) as response, open(partial, "wb") as out:
                total = int(response.headers.get("Content-Length") or 0)
                done = 0
                while chunk := response.read(256 * 1024):
                    job.check()
                    out.write(chunk)
                    done += len(chunk)
                    if total:
                        job["percent"] = done * 100 / total
                if done < total:
                    raise ValueError(tr("Le téléchargement a été coupé : réessaie."))
            partial.replace(target)
            job.partials.discard(partial)
        job.update(state="done", percent=100)
    finally:
        if partial:
            partial.unlink(missing_ok=True)
            job.partials.discard(partial)
