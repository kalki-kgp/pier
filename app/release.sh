#!/bin/sh
# Builds a self-contained Pier.app (its own Python + engine) and packs dist/Pier-<version>.dmg.
set -e
cd "$(dirname "$0")"
./build.sh
APP="Pier.app"
RES="$APP/Contents/Resources"
VERSION=$(/usr/libexec/PlistBuddy -c "Print CFBundleShortVersionString" Info.plist)

for f in ../engine/pyproject.toml ../engine/pierd/__init__.py; do
    grep -qi "^version = \"$VERSION\"" "$f" || { echo "$f doesn't say $VERSION" >&2; exit 1; }
done

# A relocatable CPython (python-build-standalone, as uv installs it).
uv python install 3.13 >/dev/null
# Its real folder: uv may answer with a link, and what is removed below must be our copy's.
PY_HOME=$(dirname "$(dirname "$(realpath "$(uv python find 3.13)")")")
cp -R "$PY_HOME" "$RES/python"
[ ! -L "$RES/python" ] || { echo "$RES/python is a link, not a copy" >&2; exit 1; }
rm -rf "$RES/python/lib/python3.13/test" "$RES/python/lib/python3.13/idlelib" \
       "$RES/python/lib/python3.13/tkinter" "$RES/python/lib/python3.13/turtledemo" "$RES/python/share"
PY="$RES/python/bin/python3.13"

# The engine and its packages, outside the interpreter so PYTHONPATH picks them up.
mkdir -p "$RES/engine"
cp -R ../engine/pierd "$RES/engine/"
uv pip install -q --python "$PY" --target "$RES/engine/site-packages" -r ../engine/pyproject.toml
find "$RES" -name "__pycache__" -type d -prune -exec rm -rf {} +
# Compile now: the app must never write into its own signed bundle.
"$PY" -m compileall -q -j 0 "$RES/engine" "$RES/python/lib/python3.13" >/dev/null || true

# Every part of the engine has to load with the packages in the bundle.
PYTHONPATH="$RES/engine:$RES/engine/site-packages" "$PY" -B -c '
import importlib, pkgutil, pierd
names = [m.name for m in pkgutil.walk_packages(pierd.__path__, "pierd.") if not m.name.endswith("__main__")]
for name in names: importlib.import_module(name)
print(len(names), "engine modules load")'

codesign --force --deep --sign - --identifier dev.kalki.pier "$APP"
codesign --verify --deep --strict "$APP"

mkdir -p dist
DMG="dist/Pier-$VERSION.dmg"
rm -f "$DMG"
STAGE=$(mktemp -d)
cp -R "$APP" "$STAGE/"
create-dmg \
    --volname "Pier $VERSION" \
    --volicon Assets/AppIcon.icns \
    --window-size 540 360 \
    --icon-size 112 \
    --icon "Pier.app" 140 170 \
    --app-drop-link 400 170 \
    --hide-extension "Pier.app" \
    --no-internet-enable \
    "$DMG" "$STAGE" >/dev/null
rm -rf "$STAGE"
du -sh "$APP" "$DMG"
