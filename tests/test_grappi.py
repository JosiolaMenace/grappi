"""Tests sans Internet : python3 -m unittest discover tests"""

import ast
import json
import re
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app
import config
import i18n
import music
import tasks
import web


class Base(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        # Rien ne touche aux vrais réglages, à l'historique ni aux notifications.
        for patch in (mock.patch.object(config, "DATA", self.folder / "data"),
                      mock.patch.object(config, "notify", lambda label: None),
                      mock.patch.object(config, "settings", lambda: {
                          **config.DEFAULTS, "language": "fr", "folder": str(self.folder / "out")})):
            patch.start()
            self.addCleanup(patch.stop)

    def serve(self, body, content_type="application/pdf", length=None, chunked=False):
        """Un serveur qui envoie « body » puis raccroche, quoi qu'il ait annoncé."""
        server = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(server.close)
        framing = "Transfer-Encoding: chunked" if chunked else \
            f"Content-Length: {len(body) if length is None else length}"
        answer = (f"HTTP/1.1 200 OK\r\nContent-Type: {content_type}\r\n{framing}\r\n"
                  "Connection: close\r\n\r\n").encode() + body

        def loop():
            while True:
                try:
                    client, _ = server.accept()
                except OSError:
                    return
                with client:
                    client.recv(4096)
                    client.sendall(answer)

        threading.Thread(target=loop, daemon=True).start()
        return f"http://127.0.0.1:{server.getsockname()[1]}"

    def files(self):
        return [p for p in (self.folder / "out").rglob("*") if p.is_file()]

    def finish(self, job_id):
        for _ in range(500):
            job = app.jobs[job_id]
            if job["state"] in ("done", "error", "cancelled"):
                return job
            threading.Event().wait(0.01)
        self.fail("le travail ne finit pas")


class CutDownloads(Base):
    def test_web_file_cut_short(self):
        url = self.serve(b"%PDF" + b"x" * 5000, length=1_000_000)
        item = web.register(url + "/a.pdf", None, "pdf", "")["id"]
        with self.assertRaisesRegex(ValueError, "coupé"):
            web.download(tasks.Job(), item)
        self.assertEqual(self.files(), [])

    def test_web_file_complete(self):
        url = self.serve(b"%PDF" + b"x" * 5000)
        job = tasks.Job()
        web.download(job, web.register(url + "/a.pdf", None, "pdf", "")["id"])
        self.assertEqual(job["state"], "done")

    def test_archive_file_cut_short(self):
        server = self.serve(b"x" * 500, "audio/flac", length=9000)
        meta = {"files": [{"name": "01.flac", "format": "Flac"}]}
        real = music.urllib.request.urlopen
        item = {"ref": "fiche", "title": "T", "artist": "", "image": ""}
        with mock.patch.object(music, "fetch_json", lambda url: meta), \
                mock.patch.object(music.urllib.request, "urlopen", lambda *a, **k: real(server)):
            with self.assertRaisesRegex(ValueError, "coupé"):
                music.download_archive(tasks.Job(), item)
        self.assertEqual(self.files(), [])


class NetworkErrors(Base):
    def test_batch_goes_on_after_cut_connection(self):
        bad = self.serve(b"ffff\r\n%PDFabc", chunked=True)
        good = self.serve(b"%PDF ok")
        ids = [web.register(u + name, None, "pdf", "")["id"] for u, name in ((bad, "/a.pdf"), (good, "/b.pdf"))]
        job = tasks.Job()
        app.download_web(job, ids, "page")
        self.assertEqual(job["state"], "done")
        self.assertIn("1 sur 2", job["warning"])

    def test_single_cut_connection_has_readable_message(self):
        bad = self.serve(b"ffff\r\n%PDFabc", chunked=True)
        item = web.register(bad + "/a.pdf", None, "pdf", "")["id"]
        job = self.finish(app.start("a", web.download, item))
        self.assertEqual(job["state"], "error")
        self.assertIn("coupée", job["error"])


class MalformedLinks(Base):
    def test_bad_links_do_not_break_the_page(self):
        body = (b'<a href="ok.pdf">ok</a><a href="http://[bad">x</a><a href="http://[bad/y.pdf">y</a>'
                b'<img src="http://[bad.png"><iframe src="http://[z"></iframe>')
        results = web.scan(self.serve(body, "text/html"))["results"]
        self.assertEqual([r["title"] for r in results], ["ok"])


class Subtitles(Base):
    def run_video(self, fetch):
        video = self.folder / "v.mp4"
        video.write_bytes(b"video")

        def ytdlp(job, command, url, folder, name, on_line, timeout=None):
            if timeout is None:
                return True, video, ""
            return fetch(job)

        with mock.patch.object(tasks, "run_ytdlp", ytdlp):
            return self.finish(app.start("v", app.run_job, [], "u", self.folder, "n", True))

    def test_timeout_keeps_the_video(self):
        job = self.run_video(lambda job: (False, None, ""))
        self.assertEqual(job["state"], "done")
        self.assertIn("sous-titres", job["warning"])

    def test_cancel_keeps_the_video(self):
        def cancel(job):
            job.cancel()
            job.check()

        job = self.run_video(cancel)
        self.assertEqual(job["state"], "done")
        self.assertIn("annulés", job["warning"])

    def test_timeout_kills_the_process(self):
        command = [sys.executable, "-c", "import time; time.sleep(30)"]
        success, _, _ = tasks.run_ytdlp(tasks.Job(), command, "u", self.folder, "n", None, timeout=0.3)
        self.assertFalse(success)


class ArchiveNames(Base):
    def test_long_name_keeps_extension(self):
        target = music.archive_target(self.folder, "a" * 200 + ".flac", set())
        self.assertEqual(target.suffix, ".flac")
        self.assertLessEqual(len(target.stem), 120)

    def test_discs_and_duplicates_stay_apart(self):
        taken = set()
        names = ["disc1/01.flac", "disc2/01.flac", "b" * 150 + "1.flac", "b" * 150 + "2.flac"]
        targets = [music.archive_target(self.folder, n, taken) for n in names]
        self.assertEqual(len(set(targets)), 4)

    def test_no_escape_from_folder(self):
        target = music.archive_target(self.folder, "../../x.flac", set())
        self.assertIn(self.folder, target.parents)
        self.assertNotIn("..", target.parts)


class DroppedLinks(unittest.TestCase):
    def test_only_real_video_sites(self):
        page = (ROOT / "index.html").read_text(encoding="utf-8")
        pattern = re.compile(re.search(r"const VIDEO_SITES = /(.*)/;", page)[1])
        for host in ("x.com", "youtu.be", "www.youtube.com", "artist.bandcamp.com"):
            self.assertTrue(pattern.search(host), host)
        for host in ("dropbox.com", "netflix.com", "wix.com", "notyoutube.com"):
            self.assertFalse(pattern.search(host), host)


class Server(Base):
    def setUp(self):
        super().setUp()
        self.server = app.ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def get(self, url, **headers):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers)) as response:
                return response.status, response.headers, response.read().decode()
        except urllib.error.HTTPError as error:
            with error:
                return error.code, error.headers, ""

    def test_page_needs_the_key(self):
        address = app.address_of(self.server)
        bare = address.split("?")[0]
        for url in (bare, bare + "?k=faux", bare + "?k=%C3%A9"):
            self.assertEqual(self.get(url)[0], 403, url)
        status, headers, page = self.get(address)
        self.assertEqual(status, 200)
        nonce = re.search(r"'nonce-([^']+)'", headers["Content-Security-Policy"])[1]
        self.assertIn(f'<script nonce="{nonce}">', page)

    def test_api_needs_the_token(self):
        url = app.address_of(self.server).split("?")[0] + "api/state"
        self.assertEqual(self.get(url)[0], 403)
        self.assertEqual(self.get(url, **{"X-Token": app.TOKEN})[0], 200)


class LocalNetwork(Base):
    def test_public_page_cannot_list_local_addresses(self):
        body = b'<a href="http://192.168.1.1/a.pdf">a</a><a href="http://8.8.8.8/b.pdf">b</a>'
        address = self.serve(body, "text/html")
        real = web.is_local
        with mock.patch.object(web, "is_local", lambda url: "127.0.0.1" not in url and real(url)):
            results = web.scan(address)["results"]
        self.assertEqual([r["title"] for r in results], ["b"])

    def test_local_page_can(self):
        address = self.serve(b'<a href="http://192.168.1.1/a.pdf">a</a>', "text/html")
        self.assertEqual(len(web.scan(address)["results"]), 1)

    def test_redirect_to_local_or_ftp_is_refused(self):
        for local_allowed, target in ((False, "http://127.0.0.1/x"), (False, "http://10.0.0.1/x"),
                                      (True, "ftp://8.8.8.8/x")):
            with self.assertRaises(ValueError):
                web.Redirects(local_allowed).redirect_request(
                    urllib.request.Request("http://8.8.8.8"), None, 302, "", {}, target)


class Leftovers(Base):
    def test_quitting_removes_unfinished_files(self):
        job = tasks.Job()
        partial = self.folder / "a.part"
        partial.write_bytes(b"x")
        job.partials.add(partial)
        job.clean_up()
        self.assertFalse(partial.exists())

    def test_simultaneous_same_name_keeps_both(self):
        url = self.serve(b"%PDF ok") + "/a.pdf"
        threads = [threading.Thread(target=web.download, args=(tasks.Job(), web.register(url, None, "pdf", "")["id"]))
                   for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(len(self.files()), 8)

    def test_short_archive_file_is_fetched_again(self):
        server = self.serve(b"x" * 500, "audio/flac")
        meta = {"files": [{"name": "01.flac", "format": "Flac", "size": "500"}]}
        real = music.urllib.request.urlopen
        item = {"ref": "fiche", "title": "T", "artist": "", "image": ""}
        target = self.folder / "out" / "Audio" / "T" / "01.flac"
        target.parent.mkdir(parents=True)
        target.write_bytes(b"x" * 10)
        with mock.patch.object(music, "fetch_json", lambda url: meta), \
                mock.patch.object(music.urllib.request, "urlopen", lambda *a, **k: real(server)):
            music.download_archive(tasks.Job(), item)
        self.assertEqual(target.stat().st_size, 500)

    def test_reserved_windows_names(self):
        self.assertEqual(music.clean("CON"), "_CON")
        self.assertEqual(music.clean("lpt1.txt"), "_lpt1.txt")
        self.assertEqual(music.clean("Concert"), "Concert")

    def test_playlist_name_carries_quality(self):
        seen = []
        with mock.patch.object(tasks, "download_many", lambda job, folder, entries, n: seen.extend(entries) or (1, 1)):
            for choice in ({"key": "v480", "selector": "b"}, {"key": "v1080", "selector": "b"}):
                app.download_playlist(tasks.Job(), {"title": "L", "entries": [(1, "u")]}, choice)
        self.assertNotEqual(seen[0][2], seen[1][2])


class Language(unittest.TestCase):
    def test_english_is_the_default(self):
        self.assertEqual(config.DEFAULTS["language"], "en")

    def test_every_text_is_translated(self):
        """Python : tout texte passé à tr() ; page : tout texte passé à t()."""
        for source in ROOT.glob("*.py"):
            for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "tr" \
                        and isinstance(node.args[0], ast.Constant):
                    self.assertIn(node.args[0].value, i18n.EN, source.name)
        page = (ROOT / "index.html").read_text(encoding="utf-8")
        table = page[page.index("const EN = {"):page.index("let lang =")]
        for text in re.findall(r'\bt\("([^"]+)"', page):
            self.assertIn(f'"{text}":', table)

    def test_switching(self):
        for language, note, folder in (("en", "plays everywhere", "Video"), ("fr", "lisible partout", "Vidéo")):
            with mock.patch.object(config, "settings", lambda: {**config.DEFAULTS, "language": language}):
                self.assertEqual(i18n.tr("lisible partout"), note)
                self.assertEqual(config.folder("Vidéo").name, folder)


if __name__ == "__main__":
    unittest.main()
