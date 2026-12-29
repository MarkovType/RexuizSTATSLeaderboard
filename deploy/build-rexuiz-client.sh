#!/bin/sh
# build-rexuiz-client.sh — build the SDL client (rexuiz-sdl) matching the
# stats server build. Reuses the server build's already-compiled vendored
# deps (build/libs, override with SERVER_LIBS) when present; otherwise falls
# back to system dev packages (apt/dnf). Output: $OUT/rexuiz-sdl + cl pk3.
#
# Usage: ./build-rexuiz-client.sh [output-dir]        (default: ../client-out)
#        SERVER_LIBS=/path/to/build/libs ./build-rexuiz-client.sh
set -eu
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"     # project root (parent of deploy/)
OUT="${1:-$ROOT/client-out}"
SRC="$ROOT/build/src"
SERVER_LIBS="${SERVER_LIBS:-$ROOT/build/libs}"
mkdir -p "$SRC" "$OUT" "$ROOT/build"

say() { printf '\n==> %s\n' "$*"; }

# toolchain: git + C + C++ (with smoke tests)
command -v git >/dev/null 2>&1 || { echo "need git" >&2; exit 1; }
command -v cc  >/dev/null 2>&1 && CC=cc  || { command -v gcc >/dev/null 2>&1 && CC=gcc || { echo "need C compiler" >&2; exit 1; }; }
CXX=""
for c in g++ clang++ c++; do
    command -v "$c" >/dev/null 2>&1 || continue
    echo 'int main(){return 0;}' > "$ROOT/build/cxxtest.cpp"
    if "$c" -o "$ROOT/build/cxxtest" "$ROOT/build/cxxtest.cpp" 2>/dev/null; then CXX="$c"; break; fi
done
[ -n "$CXX" ] || { echo "need a working C++ compiler (g++/clang++/c++)" >&2; exit 1; }
export CC CXX
echo "CC=$CC CXX=$CXX"

# deps: reuse server build's vendored libs if present
if [ -d "$SERVER_LIBS/lib" ] && ls "$SERVER_LIBS/lib"/*.a "$SERVER_LIBS/lib"/*.so >/dev/null 2>&1; then
    echo "reusing prebuilt deps from $SERVER_LIBS"
    export PKG_CONFIG_PATH="$SERVER_LIBS/lib/pkgconfig${PKG_CONFIG_PATH:+:$PKG_CONFIG_PATH}"
    export CPPFLAGS="-I$SERVER_LIBS/include"
    export LDFLAGS="-L$SERVER_LIBS/lib"
    export LIBRARY_PATH="$SERVER_LIBS/lib"
else
    echo "no prebuilt deps at $SERVER_LIBS — installing system dev packages"
    if command -v apt-get >/dev/null 2>&1; then
        apt-get update -qq && apt-get install -y -qq git gcc g++ make pkg-config libsdl2-dev libogg-dev libvorbis-dev libcurl4-openssl-dev zlib1g-dev libpng-dev libjpeg-dev libfreetype-dev libgmp-dev
    elif command -v dnf >/dev/null 2>&1; then
        dnf install -y git gcc gcc-c++ make pkgconf-pkg-config SDL2-devel libogg-devel libvorbis-devel libcurl-devel zlib-devel libpng-devel libjpeg-turbo-devel freetype-devel gmp-devel
    else
        echo "no apt/dnf and no $SERVER_LIBS — run deploy/build-rexuiz-server-stats-enabled.sh first" >&2; exit 1
    fi
fi

clone() { [ -d "$2/.git" ] || git clone -q --depth 1 "$1" "$2"; }
clone https://github.com/MarkovType/DarkPlacesRM.git "$SRC/DarkPlacesRM"
clone https://github.com/MarkovType/1vs1.git          "$SRC/1vs1"
clone https://github.com/kasymovga/gmqcc.git         "$SRC/gmqcc"

say "gmqcc"
make -C "$SRC/gmqcc" -j"$(nproc)" CC="$CC" CXX="$CXX" >/dev/null || { echo "GMQCC BUILD FAILED" >&2; exit 1; }

say "1vs1 mod (client pk3)"
make -C "$SRC/1vs1" QCC="$SRC/gmqcc/gmqcc" -j"$(nproc)" CC="$CC" >/dev/null || { echo "1VS1 BUILD FAILED" >&2; exit 1; }

say "rexuiz-sdl client"
if [ -d "$SERVER_LIBS/lib" ]; then
    make -C "$SRC/DarkPlacesRM" -j"$(nproc)" sdl-rexuiz \
        CC="$CC" PKG_CONFIG_PATH="$PKG_CONFIG_PATH" LIBRARY_PATH="$LIBRARY_PATH" \
        DP_LINK_ZLIB=static DP_LINK_JPEG=static DP_LINK_PNG=static \
        DP_LINK_OGGVORBIS=static DP_LINK_OPUS=static DP_LIBMICROHTTPD=static \
        DP_LINK_CURL=static DP_LINK_FREETYPE=static DP_LINK_CRYPTO=shared \
        DP_VIDEO_CAPTURE=disabled DP_VOIP=disabled \
        SDL_CONFIG="$SERVER_LIBS/bin/sdl2-config" \
        CFLAGS="-I$SERVER_LIBS/include -I$SERVER_LIBS/include/SDL2" \
        LIBS_EXTRA="-L$SERVER_LIBS/lib -lz -ljpeg -lpng -logg -lvorbis -lvorbisfile -lopus -lfreetype -lcurl -lmicrohttpd -ld0_blind_id -ld0_rijndael" \
        >/dev/null || { echo "CLIENT BUILD FAILED (vendored libs)" >&2; exit 1; }
else
    make -C "$SRC/DarkPlacesRM" -j"$(nproc)" sdl-rexuiz CC="$CC" >/dev/null || { echo "CLIENT BUILD FAILED" >&2; exit 1; }
fi

say "collecting into $OUT"
cp "$SRC/DarkPlacesRM/rexuiz-sdl" "$OUT/"
cp "$SRC/1vs1"/cl_1vs1-*.pk3 "$OUT/"
cp "$SRC/1vs1/1vs1.cfg" "$OUT/"
echo "done — copy $OUT/rexuiz-sdl + cl_1vs1-*.pk3 into the game install (same build date as the server)."
