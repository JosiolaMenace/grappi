"""Trouve les PDF d'une page web et les télécharge."""

import html
import re
import secrets
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urldefrag, urljoin, urlparse

from music import PDF_FOLDER, clean

found = {}  # id -> (adresse du PDF, page d'origine)
AGENT = "Mozilla/5.0 (compatible; Grappi/1.0)"


def open_url(url, referer=None):
    if urlparse(url).scheme not in ("http", "https"):
        raise ValueError("Colle une adresse qui commence par http ou https.")
    headers = {"User-Agent": AGENT}
    if referer:
        headers["Referer"] = referer
    try:
        return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=40)
    except urllib.error.HTTPError as exc:
        raise ValueError(f"Le site refuse l'accès (erreur {exc.code}).") from exc


def hidden_links(text):
    """Adresses de PDF cachées dans les scripts et les réglages d'un lecteur."""
    text = html.unescape(text.replace("\\/", "/").replace("\\u002F", "/").replace("\\u0026", "&"))
    urls = re.findall(r"""https?://[^"'<>\s\\()]+?\.pdf(?![\w.-])(?:\?[^"'<>\s\\()]*)?""", text, re.I)
    # Réglages du type "pdfUrl":"/fichiers/numero.pdf"
    urls += re.findall(r"""["'](?:pdf_?url|pdf|file|source|url|data-pdf)["']?\s*[:=]\s*["']([^"'<>]+?\.pdf(?:\?[^"'<>]*)?)["']""",
                       text, re.I)
    return urls


class Links(HTMLParser):
    """Relève tout ce qui peut mener à un PDF dans une page."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = []  # [adresse, texte, sûr]
        self.current = None

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        url = None
        if tag in ("a", "area"):
            url = a.get("href")
        elif tag in ("iframe", "embed"):
            url = a.get("src")
        elif tag == "object":
            url = a.get("data")
        elif tag == "meta" and a.get("name", "").lower() == "citation_pdf_url":
            url = a.get("content")
        elif tag == "link" and "pdf" in a.get("type", ""):
            url = a.get("href")
        if not url:
            return
        declared = tag == "meta" or "pdf" in a.get("type", "")
        link = [url.strip(), a.get("title", ""), declared or bool(re.search(r"\.pdf($|[?#&])", url, re.I))]
        self.links.append(link)
        if tag == "a":
            self.current = link

    def handle_data(self, data):
        if self.current is not None:
            self.current[1] = (self.current[1] + " " + data).strip()[:160]

    def handle_endtag(self, tag):
        if tag == "a" and self.current is not None:
            # Un lien intitulé « PDF » mène souvent au fichier sans que l'adresse le dise.
            if re.search(r"\bpdf\b", self.current[1], re.I):
                self.current[2] = self.current[2] or "texte"
            self.current = None


def register(url, referer, title):
    pdf_id = secrets.token_hex(8)
    found[pdf_id] = (url, referer)
    name = unquote(Path(urlparse(url).path).name) or "document.pdf"
    return {"id": pdf_id, "title": title or name, "detail": urlparse(url).netloc + " · " + name}


def scan(page):
    """Liste les PDF d'une page, ou le PDF lui-même si le lien y mène directement."""
    page = page.strip()
    with open_url(page) as response:
        final = response.geturl()
        start = response.read(1024)
        if start.lstrip().startswith(b"%PDF"):
            return [register(final, None, "")]
        body = start + response.read(5_000_000)
        charset = response.headers.get_content_charset() or "utf-8"
    parser = Links()
    try:
        parser.feed(body.decode(charset, errors="replace"))
    except LookupError:
        parser.feed(body.decode("utf-8", errors="replace"))
    links = []
    for url, title, likely in parser.links:
        # Visionneuse du type viewer.html?file=numero.pdf : on prend le fichier.
        inner = [v for _, v in parse_qsl(urlparse(url).query) if v.lower().split("?")[0].endswith(".pdf")]
        links.append((inner[0], title, True) if inner else (url, title, likely))
    links += [(url, "", True) for url in hidden_links(body.decode("utf-8", errors="replace"))]
    # Les liens seulement intitulés « PDF » (rubriques, aide...) ne servent qu'à défaut de mieux.
    sure = [link for link in links if link[2] is True]
    links = sure or [link for link in links if link[2] and not re.search(r"/(category|tag)/", link[0])]
    results, seen = [], set()
    for url, title, likely in links:
        url = urldefrag(urljoin(final, url))[0]
        if likely and url not in seen and urlparse(url).scheme in ("http", "https"):
            seen.add(url)
            results.append(register(url, final, title))
    return results[:60]


def free_path(folder, name):
    path, number = folder / name, 2
    while path.exists():
        path = folder / f"{Path(name).stem} ({number}).pdf"
        number += 1
    return path


def download(job, pdf_id):
    partial = None
    try:
        url, referer = found[pdf_id]
        with open_url(url, referer) as response:
            start = response.read(1024)
            if not start.lstrip().startswith(b"%PDF"):
                raise ValueError("Ce lien ne donne pas un PDF (il faut peut-être être connecté au site).")
            name = response.headers.get_filename() or unquote(Path(urlparse(response.geturl()).path).name)
            name = clean(re.sub(r"\.pdf$", "", name or "document", flags=re.I)) + ".pdf"
            folder = PDF_FOLDER
            folder.mkdir(parents=True, exist_ok=True)
            target = free_path(folder, name)
            partial = target.with_name(target.name + ".part")
            total = int(response.headers.get("Content-Length") or 0)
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
            partial.replace(target)
        job.update(state="done", percent=100, path=str(target))
    finally:
        if partial:
            partial.unlink(missing_ok=True)
