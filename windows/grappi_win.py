"""Point d'entrée de Grappi sous Windows."""

import os
import sys

if len(sys.argv) > 1 and sys.argv[1] == "--yt-dlp":
    # Grappi.exe est sans console : on rebranche la sortie sur le tube du parent.
    for name, fd in (("stdout", 1), ("stderr", 2)):
        if getattr(sys, name) is None:
            setattr(sys, name, open(fd, "w", encoding="utf-8", errors="replace", closefd=False))
    import yt_dlp
    sys.exit(yt_dlp.main(sys.argv[2:]))

import subprocess
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import app


def main():
    server = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{server.server_port}/"

    if "--selftest" in sys.argv:
        # Utilisé par GitHub pour vérifier que l'exécutable construit fonctionne.
        assert b"Grappi" in urllib.request.urlopen(address).read()
        for command in (app.ytdlp_base() + ["--version"],
                        [os.path.join(sys._MEIPASS, "ffmpeg.exe"), "-version"],
                        [os.path.join(sys._MEIPASS, "node.exe"), "--version"]):
            out = subprocess.run(command, stdout=subprocess.PIPE, check=True, **app.PIPES).stdout
            assert out.strip(), command
        return

    import webview
    webview.create_window("Grappi", address, width=760, height=840)
    webview.start()
    app.shutdown()


main()
