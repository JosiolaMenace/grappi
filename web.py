"""Fouille une page web : PDF, documents, images, sons et vidéos."""

import html
import ipaddress
import mimetypes
import re
import secrets
import socket
import threading
import urllib.error
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qsl, quote, unquote, urldefrag, urljoin, urlparse

import config
from i18n import tr
from music import clean

found = {}  # id -> {url, referer, type}
naming = threading.Lock()  # choisir un nom libre et le prendre d'un seul geste
AGENT = "Mozilla/5.0 (compatible; Grappi/1.0)"
# Pas de programmes (.exe, .dmg, .pkg...) : Grappi ne ramène que des contenus.
TYPES = {
    "pdf": {"pdf"},
    "image": {"jpg", "jpeg", "png", "gif", "webp", "avif", "tif", "tiff", "bmp", "svg"},
    "audio": {"mp3", "m4a", "flac", "wav", "ogg", "opus", "aac"},
    "video": {"mp4", "webm", "mov", "mkv", "m4v"},
    "doc": {"epub", "mobi", "docx", "doc", "xlsx", "xls", "pptx", "ppt", "odt", "ods", "odp",
            "csv", "txt", "rtf", "zip", "7z", "rar", "srt", "gpx", "ics"},
}
FOLDERS = {"pdf": "PDF", "image": "Images", "audio": "Audio", "video": "Vidéo", "doc": "Documents"}


def extension(url):
    try:
        path = urlparse(url).path
    except ValueError:  # adresse mal formée sur la page
        return ""
    return Path(unquote(path)).suffix.lower().lstrip(".")


def type_of(url):
    ext = extension(url)
    return next((kind for kind, exts in TYPES.items() if ext in exts), None)


def is_local(url):
    """Vrai si l'adresse mène à cet ordinateur ou au réseau local."""
    try:
        addresses = socket.getaddrinfo(urlparse(url).hostname, None)
        return any(not ipaddress.ip_address(a[4][0].split("%")[0]).is_global for a in addresses)
    except (OSError, ValueError):  # nom inconnu : la connexion échouera d'elle-même
        return False


class Redirects(urllib.request.HTTPRedirectHandler):
    def __init__(self, local_allowed):
        self.local_allowed = local_allowed

    def redirect_request(self, request, fp, code, message, headers, new_url):
        if urlparse(new_url).scheme not in ("http", "https") or (not self.local_allowed and is_local(new_url)):
            raise ValueError(tr("Le site renvoie vers une adresse non autorisée."))
        return super().redirect_request(request, fp, code, message, headers, new_url)


def open_url(url, referer=None):
    if urlparse(url).scheme not in ("http", "https"):
        raise ValueError(tr("Colle une adresse qui commence par http ou https."))
    url = quote(url, safe=":/?#[]@!$&'()*+,;=%~")  # espaces et accents dans l'adresse
    headers = {"User-Agent": AGENT}
    if referer:
        headers["Referer"] = quote(referer, safe=":/?#[]@!$&'()*+,;=%~")
    try:
        opener = urllib.request.build_opener(Redirects(is_local(url)))
        return opener.open(urllib.request.Request(url, headers=headers), timeout=40)
    except urllib.error.HTTPError as exc:
        raise ValueError(tr("Le site refuse l'accès (erreur {code}).", code=exc.code)) from exc


def hidden_pdfs(text):
    """Adresses de PDF cachées dans les scripts et les réglages d'un lecteur."""
    text = html.unescape(text.replace("\\/", "/").replace("\\u002F", "/").replace("\\u0026", "&"))
    urls = re.findall(r"""https?://[^"'<>\s\\()]+?\.pdf(?![\w.-])(?:\?[^"'<>\s\\()]*)?""", text, re.I)
    urls += re.findall(r"""["'](?:pdf_?url|pdf|file|source|url|data-pdf)["']?\s*[:=]\s*["']([^"'<>]+?\.pdf(?:\?[^"'<>]*)?)["']""",
                       text, re.I)
    return urls


def largest(srcset):
    """La plus grande image d'un attribut srcset."""
    best, best_size = None, -1.0
    for candidate in re.split(r",\s+", srcset.strip()):
        parts = candidate.split()
        if not parts:
            continue
        match = re.match(r"[\d.]+", parts[1]) if len(parts) > 1 else None
        size = float(match[0]) if match else 0
        if size > best_size:
            best, best_size = parts[0].rstrip(","), size
    return best


class Links(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = []  # [adresse, titre, type ou None, sûr]
        self.title = ""
        self.current = None
        self.in_title = False

    def add(self, url, title, kind, sure=True):
        if url and not url.startswith(("data:", "blob:", "javascript:", "#", "mailto:")):
            link = [url.strip(), (title or "").strip()[:160], kind, sure]
            self.links.append(link)
            return link

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        if tag == "title":
            self.in_title = True
        elif tag in ("a", "area"):
            url = a.get("href", "")
            kind = type_of(url)
            self.current = self.add(url, a.get("title"), kind, bool(kind))
        elif tag == "img":
            url = largest(a.get("data-srcset") or a.get("srcset") or "") or \
                a.get("data-src") or a.get("data-lazy-src") or a.get("src")
            self.add(url, a.get("alt"), "image")
        elif tag == "meta":
            name = (a.get("property") or a.get("name") or "").lower()
            if name == "citation_pdf_url":
                self.add(a.get("content"), "", "pdf")
            elif name == "og:image":
                self.add(a.get("content"), "", "image")
            elif name in ("og:video", "og:audio") and type_of(a.get("content", "")):
                self.add(a.get("content"), "", type_of(a["content"]))
        elif tag in ("video", "audio", "source", "iframe", "embed", "object"):
            url = a.get("src") or a.get("data") or ""
            kind = "pdf" if "pdf" in a.get("type", "") else type_of(url)
            if tag in ("video", "audio"):
                kind = kind or (tag if url else None)
                self.add(a.get("poster"), "", "image")
            if kind:
                self.add(url, a.get("title"), kind)
            elif tag in ("iframe", "embed", "object"):
                self.add(url, a.get("title"), None, False)

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        if self.current is not None:
            self.current[1] = (self.current[1] + " " + data.strip()).strip()[:160]

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
        elif tag == "a" and self.current is not None:
            # Un lien intitulé « PDF » mène souvent au fichier sans que l'adresse le dise.
            if not self.current[2] and re.search(r"\bpdf\b", self.current[1], re.I):
                self.current[2] = "pdf"
            self.current = None


def register(url, referer, kind, title):
    item_id = secrets.token_hex(8)
    found[item_id] = {"url": url, "referer": referer, "type": kind}
    name = unquote(Path(urlparse(url).path).name) or "fichier"
    return {"id": item_id, "type": kind, "title": title or name,
            "detail": urlparse(url).netloc + " · " + name[:80], "preview": url if kind == "image" else ""}


def scan(page):
    """Renvoie ce qu'on peut grapper sur une page (ou le fichier lui-même)."""
    page = page.strip()
    with open_url(page) as response:
        final = response.geturl()
        content_type = response.headers.get_content_type()
        start = response.read(1024)
        if start.lstrip().startswith(b"%PDF"):
            return {"title": "", "results": [register(final, None, "pdf", "")]}
        if content_type != "text/html" and content_type != "application/xhtml+xml":
            guessed = (mimetypes.guess_extension(content_type) or "").lstrip(".")
            kind = type_of(final) or next((k for k, e in TYPES.items() if guessed in e), None)
            if not kind:
                raise ValueError(tr("Ce type de fichier n'est pas pris en charge."))
            return {"title": "", "results": [register(final, None, kind, "")]}
        body = start + response.read(5_000_000)
        charset = response.headers.get_content_charset() or "utf-8"
    try:
        text = body.decode(charset, errors="replace")
    except LookupError:
        text = body.decode("utf-8", errors="replace")
    parser = Links()
    parser.feed(text)

    links = []
    for url, title, kind, sure in parser.links:
        # Visionneuse du type viewer.html?file=numero.pdf : on prend le fichier.
        try:
            query = urlparse(url).query
        except ValueError:  # un lien mal formé ne doit pas gâcher toute la page
            continue
        inner = [v for _, v in parse_qsl(query) if extension(v) == "pdf"]
        links.append((inner[0], title, "pdf", True) if inner else (url, title, kind, sure))
    links += [(url, "", "pdf", True) for url in hidden_pdfs(text)]
    # Les liens seulement intitulés « PDF » (rubriques, aide...) ne servent qu'à défaut de mieux.
    if any(kind == "pdf" and sure for _, _, kind, sure in links):
        links = [l for l in links if not (l[2] == "pdf" and not l[3])]

    results, seen, counts = [], set(), {}
    # Seule une page elle-même locale peut mener au réseau local.
    local_page, local_hosts = is_local(final), {}
    for url, title, kind, _ in links:
        if not kind or re.search(r"/(category|tag)/", url):
            continue
        try:
            url = urldefrag(urljoin(final, url))[0]
        except ValueError:
            continue
        if url in seen or urlparse(url).scheme not in ("http", "https") or counts.get(kind, 0) >= 150:
            continue
        seen.add(url)
        if not local_page:
            host = urlparse(url).netloc
            if host not in local_hosts:
                local_hosts[host] = is_local(url)
            if local_hosts[host]:
                continue
        counts[kind] = counts.get(kind, 0) + 1
        results.append(register(url, final, kind, title))
    return {"title": parser.title.strip(), "results": results}


def free_path(folder, name):
    path, number = folder / name, 2
    while path.exists():
        path = folder / f"{Path(name).stem} ({number}){Path(name).suffix}"
        number += 1
    return path


def filename(response, kind):
    """Nom et extension sûrs : l'extension doit correspondre au type annoncé."""
    name = response.headers.get_filename() or unquote(Path(urlparse(response.geturl()).path).name) or "fichier"
    stem, ext = Path(name).stem or tr("fichier"), Path(name).suffix.lower().lstrip(".")
    if ext not in TYPES[kind]:
        guessed = (mimetypes.guess_extension(response.headers.get_content_type()) or "").lstrip(".")
        fallback = {"pdf": "pdf", "image": "jpg", "audio": "mp3", "video": "mp4"}.get(kind)
        ext = guessed if guessed in TYPES[kind] else fallback
        stem = name
    if not ext:
        raise ValueError(tr("Ce lien ne donne pas un fichier reconnu."))
    return f"{clean(stem)}.{ext}"


def download(job, item_id, subfolder=""):
    item = found[item_id]
    kind, partial = item["type"], None
    try:
        with open_url(item["url"], item["referer"]) as response:
            start = response.read(1024)
            if kind == "pdf" and not start.lstrip().startswith(b"%PDF"):
                raise ValueError(tr("Ce lien ne donne pas un PDF (il faut peut-être être connecté au site)."))
            if response.headers.get_content_type() == "text/html":
                raise ValueError(tr("Le site renvoie une page au lieu du fichier."))
            name = filename(response, kind)
            if item.get("name"):
                name = clean(item["name"]) + Path(name).suffix
            folder = config.folder(FOLDERS[kind])
            if subfolder:
                folder = folder / clean(subfolder)
            folder.mkdir(parents=True, exist_ok=True)
            target = free_path(folder, name)
            partial = target.with_name(target.name + f".{secrets.token_hex(3)}.part")
            total = int(response.headers.get("Content-Length") or 0)
            job.partials.add(partial)
            job.update(state="downloading", speed="", eta="")
            with open(partial, "wb") as out:
                done, chunk = 0, start
                while chunk:
                    job.check()
                    out.write(chunk)
                    done += len(chunk)
                    if total:
                        job["percent"] = min(100, done * 100 / total)
                    chunk = response.read(256 * 1024)
                # Connexion coupée : read() s'arrête sans erreur, il faut compter.
                if done < total:
                    raise ValueError(tr("Le téléchargement a été coupé : réessaie."))
            with naming:
                target = free_path(folder, name)
                partial.replace(target)
        job.update(state="done", percent=100, path=str(target))
    finally:
        if partial:
            partial.unlink(missing_ok=True)
            job.partials.discard(partial)
