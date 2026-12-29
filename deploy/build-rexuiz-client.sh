#!/bin/sh
# build-rexuiz-client.sh — build the SDL client (rexuiz-sdl) matching the
# stats server build, from a machine WITH a full toolchain (Ubuntu/Fedora
# with gcc, make, SDL2 dev, etc.). Output: ./rexuiz-sdl (+ cl pk3 via mod).
#
# Usage: ./build-rexuiz-client.sh [output-dir]     (default: ./client-out)
set -eu
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"     # project root (parent of deploy/)
OUT="${1:-$ROOT/client-out}"
SRC="$ROOT/build/src"
mkdir -p "$SRC" "$OUT"

say() { printf '\n==> %s\n' "$*"; }
if command -v apt-get >/dev/null 2>&1; then
    apt-get install -y -qq git gcc g++ make pkg-config libsdl2-dev libogg-dev libvorbis-dev libcurl4-openssl-dev zlib1g-dev libpng-dev libjpeg-dev libfreetype-dev libgmp-dev
elif command -v dnf >/dev/null 2>&1; then
    dnf install -y git gcc gcc-c++ make pkgconf-pkg-config SDL2-devel libogg-devel libvorbis-devel libcurl-devel zlib-devel libpng-devel libjpeg-turbo-devel freetype-devel gmp-devel
fi

clone() { [ -d "$2/.git" ] || git clone -q --depth 1 "$1" "$2"; }
clone https://github.com/MarkovType/DarkPlacesRM.git "$SRC/DarkPlacesRM"
clone https://github.com/MarkovType/1vs1.git          "$SRC/1vs1"
clone https://github.com/kasymovga/gmqcc.git         "$SRC/gmqcc"

say "gmqcc"
make -C "$SRC/gmqcc" -j"$(nproc)" >/dev/null

say "1vs1 mod (client pk3)"
make -C "$SRC/1vs1" QCC="$SRC/gmqcc/gmqcc" -j"$(nproc)" >/dev/null

say "rexuiz-sdl client"
make -C "$SRC/DarkPlacesRM" -j"$(nproc)" sdl-rexuiz >/dev/null

say "collecting into $OUT"
cp "$SRC/DarkPlacesRM/rexuiz-sdl" "$OUT/"
cp "$SRC/1vs1"/cl_1vs1-*.pk3 "$OUT/"
cp "$SRC/1vs1/1vs1.cfg" "$OUT/"
echo "done — copy $OUT/rexuiz-sdl + cl_1vs1-*.pk3 into the game install, same build date as the server."
