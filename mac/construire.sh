#!/bin/zsh
# Reconstruit Grappi.app à partir des sources et du yt-dlp installé dans .venv.
set -e
cd "${0:A:h}/.."
APP="Grappi.app"
TMP=$(mktemp -d)
mkdir -p "$TMP/$APP/Contents/MacOS" "$TMP/$APP/Contents/Resources/python" "$TMP/Grappi.iconset"

swiftc -O mac/Grappi.swift -o "$TMP/$APP/Contents/MacOS/Grappi"
swift mac/icone.swift mac/icone.svg "$TMP/Grappi.iconset"
iconutil -c icns "$TMP/Grappi.iconset" -o "$TMP/$APP/Contents/Resources/Grappi.icns"
cp app.py config.py i18n.py music.py tasks.py web.py index.html "$TMP/$APP/Contents/Resources/"
rsync -a --exclude __pycache__ --exclude 'pip*' .venv/lib/python*/site-packages/ "$TMP/$APP/Contents/Resources/python/"
# Précompilé : sinon chaque appel à yt-dlp recompile tout, et la recherche rame.
PY=/opt/homebrew/bin/python3.13
[[ -x $PY ]] || PY=python3
$PY -m compileall -q -j 0 --invalidation-mode unchecked-hash "$TMP/$APP/Contents/Resources" >/dev/null

cat > "$TMP/$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>Grappi</string>
  <key>CFBundleIdentifier</key><string>local.grappi</string>
  <key>CFBundleExecutable</key><string>Grappi</string>
  <key>CFBundleIconFile</key><string>Grappi</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSAppTransportSecurity</key><dict><key>NSAllowsLocalNetworking</key><true/></dict>
</dict></plist>
PLIST

codesign --force --deep --sign - "$TMP/$APP"
rm -rf "./$APP"
mv "$TMP/$APP" .
rm -rf "$TMP"
echo "Grappi.app est prête."
