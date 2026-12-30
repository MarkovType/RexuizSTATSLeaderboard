#!/bin/sh
# build-rexuiz-client.sh — build the SDL client (rexuiz-sdl) matching the
# stats server, using the OFFICIAL kasymovga/rexuiz approach: vendored SDL2
# built STATIC into libs/, engine compiled with SDL_CONFIG=libs/bin/sdl2-config;
# at runtime the launcher sets SDL_DYNAMIC_API so the host's system SDL2
# (X11/Wayland) is dlopen'd over the static one.
#
# Reuses the server build's vendored deps (build/libs, override SERVER_LIBS).
# Output: $OUT/rexuiz-sdl + cl_1vs1-*.pk3 + run-client.sh
#
# Usage: ./build-rexuiz-client.sh [output-dir]   (default: ../client-out)
set -eu
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"     # stats dir (parent of deploy/)
OUT="${1:-$ROOT/client-out}"
SRC="${SRC_DIR:-$(cd "$(dirname "$0")/../server" 2>/dev/null && pwd)/build/src}"
SERVER_LIBS="${SERVER_LIBS:-$(cd "$(dirname "$0")/../server" 2>/dev/null && pwd)/build/libs}"
mkdir -p "$SRC" "$OUT" "$ROOT/build"

say() { printf '\n==> %s\n' "$*"; }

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

if [ -d "$SERVER_LIBS/lib" ] && [ -f "$SERVER_LIBS/bin/sdl2-config" ]; then
    echo "reusing prebuilt vendored deps from $SERVER_LIBS"
    export PKG_CONFIG_PATH="$SERVER_LIBS/lib/pkgconfig${PKG_CONFIG_PATH:+:$PKG_CONFIG_PATH}"
    export LIBRARY_PATH="$SERVER_LIBS/lib"
else
    echo "no prebuilt server deps at $SERVER_LIBS — run deploy/server/build-rexuiz-server-stats-enabled.sh first" >&2
    exit 1
fi

clone() { [ -d "$2/.git" ] || git clone -q --depth 1 "$1" "$2"; }
clone https://github.com/MarkovType/DarkPlacesRM.git "$SRC/DarkPlacesRM"
clone https://github.com/MarkovType/1vs1.git          "$SRC/1vs1"
clone https://github.com/kasymovga/gmqcc.git         "$SRC/gmqcc"

say "gmqcc"
make -C "$SRC/gmqcc" -j"$(nproc)" CC="$CC" CXX="$CXX" >/dev/null || { echo "GMQCC BUILD FAILED" >&2; exit 1; }

say "1vs1 mod (client pk3)"
make -C "$SRC/1vs1" QCC="$SRC/gmqcc/gmqcc" -j"$(nproc)" CC="$CC" >/dev/null || { echo "1VS1 BUILD FAILED" >&2; exit 1; }

say "rexuiz-sdl client (vendored static SDL2, like rexuiz/Makefile DPMAKEOPTS)"
make -C "$SRC/DarkPlacesRM" -j"$(nproc)" sdl-rexuiz \
    CC="$CC" \
    SDL_CONFIG="$SERVER_LIBS/bin/sdl2-config" \
    PKG_CONFIG_PATH="$PKG_CONFIG_PATH" LIBRARY_PATH="$LIBRARY_PATH" \
    CFLAGS="-I$SERVER_LIBS/include/SDL2 -I$SERVER_LIBS/include" \
    LDFLAGS="-L$SERVER_LIBS/lib" \
    DP_LINK_ZLIB=static DP_LINK_JPEG=static DP_LINK_PNG=static \
    DP_LINK_OGGVORBIS=static DP_LINK_OPUS=static DP_LIBMICROHTTPD=static \
    DP_LINK_CURL=static DP_LINK_FREETYPE=static \
    DP_LINK_CRYPTO=shared DP_LINK_CRYPTO_RIJNDAEL=shared \
    LIB_CRYPTO="-L$SERVER_LIBS/lib -ld0_blind_id" \
    LIB_CRYPTO_RIJNDAEL="-L$SERVER_LIBS/lib -ld0_rijndael" \
    LIB_OGGVORBIS="-L$SERVER_LIBS/lib -lvorbisfile -lvorbis -lvorbisenc -logg -lm" \
    CFLAGS_OGGVORBIS="-I$SERVER_LIBS/include -DLINK_TO_LIBVORBIS" \
    DP_VIDEO_CAPTURE=disabled DP_VOIP=disabled \
    LIBS_EXTRA="-L$SERVER_LIBS/lib -lSDL2 -lm -ldl -lpthread" \
    >/dev/null || { echo "CLIENT BUILD FAILED" >&2; exit 1; }

say "collecting into $OUT"
cp "$SRC/DarkPlacesRM/rexuiz-sdl" "$OUT/"
cp "$SRC/1vs1"/cl_1vs1-*.pk3 "$OUT/"
cp "$SRC/1vs1/1vs1.cfg" "$OUT/"
cp "$SERVER_LIBS/lib/libd0_blind_id.so.0" "$OUT/" 2>/dev/null || true
ln -sf libd0_blind_id.so.0 "$OUT/libd0_blind_id.so" 2>/dev/null || true
cp "$SERVER_LIBS/lib/libd0_rijndael.so.0" "$OUT/" 2>/dev/null || true
ln -sf libd0_rijndael.so.0 "$OUT/libd0_rijndael.so" 2>/dev/null || true
# self-contained: base pk3s + new cl pk3 all in $OUT/data, single basedir
mkdir -p "$OUT/data"
cp "$SRC/1vs1"/cl_1vs1-*.pk3 "$OUT/data/"
# force our CSQC: base rexuiz.pk3 sets csqc_progname csprogs.dat; a zzz- pk3 wins
# base rexuiz.pk3's rexuiz-extra.cfg sets csqc_progname csprogs.dat; a zzz- pk3 wins
mkdir -p "$OUT/data/zzz-tmp"
for srcdir in "${GAME_ROOT:-/run/media/system/jeux/Rexuiz}/data" /jeux/Rexuiz/data; do
    if [ -f "$srcdir/rexuiz.pk3" ]; then (cd "$OUT/data/zzz-tmp" && unzip -o -q "$srcdir/rexuiz.pk3" rexuiz-extra.cfg && sed -i 's/csqc_progname csprogs.dat/csqc_progname cl_1vs1.dat/' rexuiz-extra.cfg && zip -q ../zzz-csqc-fix.pk3 rexuiz-extra.cfg); break; fi
done
rm -rf "$OUT/data/zzz-tmp"
for srcdir in "${GAME_ROOT:-/run/media/system/jeux/Rexuiz}/data" /jeux/Rexuiz/data; do
    if [ -d "$srcdir" ] && ls "$srcdir"/*.pk3 >/dev/null 2>&1; then
        cp -n "$srcdir"/*.pk3 "$OUT/data/" 2>/dev/null || true
        break
    fi
done
cat > "$OUT/run-client.sh" <<'EOS'
#!/bin/sh
# Self-contained: base pk3s + new cl_1vs1 pk3 all live in this dir's data/,
# so the fresh client mod always wins over any install-dir pk3.
cd "$(dirname "$0")"
mkdir -p userdir
export SDL_DYNAMIC_API="${SDL_DYNAMIC_API:-/usr/lib64/libSDL2-2.0.so.0}"
export LD_LIBRARY_PATH="/usr/lib64:$PWD${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
exec ./rexuiz-sdl -basedir "$PWD" -userdir "$PWD/userdir" +csqc_progname cl_1vs1.dat "$@"
EOS
chmod +x "$OUT/run-client.sh"
echo "done — client in $OUT (run $OUT/run-client.sh; connect <host>:26020 in console)"
