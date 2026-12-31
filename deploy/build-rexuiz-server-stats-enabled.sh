#!/bin/sh
# build-rexuiz-server-stats-enabled.sh — autonomously build the Rexuiz DM-stats server
# (gmqcc + 1vs1 mod with dmstats + d0_blind_id crypto engine) and install
# installs into the stats dir = two levels up from this script (deploy/server -> stats root).
#
# Platform independent, NO PACKAGE MANAGER NEEDED (works on Atomic Fedora):
# all C dependencies are built from vendored source tarballs; only a POSIX
# shell, a C compiler (cc/gcc/clang), make, tar, and wget/curl are required.
#
# Usage:
#   ./build-rexuiz-server-stats-enabled.sh                 # build into ./build, install to the stats dir
#   ./build-rexuiz-server-stats-enabled.sh /some/dir       # install elsewhere
#   BUILD_ONLY=1 ./build-rexuiz-server-stats-enabled.sh      # build only, no install
set -u

ROOT="$(cd "$(dirname "$0")" && pwd)"
DEST="${1:-${STATS_DIR:-$(cd "$(dirname "$0")" && pwd)}}"  # stats root = script dir
BUILD="$ROOT/build"
SRC="$BUILD/src"
DEPS="$BUILD/deps"
LIBDIR="$BUILD/libs"
mkdir -p "$SRC" "$DEPS" "$LIBDIR/lib" "$LIBDIR/include"

say() { printf '\n==> %s\n' "$*"; }

# pick a downloader
if command -v wget >/dev/null 2>&1; then DL="wget -q -O"; else DL="curl -sL -o"; fi

# ================================================================ toolchain check
say "checking toolchain"
for t in cc make tar git $DL; do :; done
command -v cc >/dev/null 2>&1 && CC=cc || { command -v gcc >/dev/null 2>&1 && CC=gcc || { command -v clang >/dev/null 2>&1 && CC=clang || { echo "need a C compiler (cc/gcc/clang)" >&2; exit 1; }; }; }
CXX=""
for c in g++ clang++ c++; do
    command -v "$c" >/dev/null 2>&1 || continue
    echo 'int main(){return 0;}' > "$BUILD/cxxtest.cpp"
    if "$c" -o "$BUILD/cxxtest" "$BUILD/cxxtest.cpp" 2>/dev/null; then CXX="$c"; break; fi
done
[ -n "$CXX" ] || { echo "need a working C++ compiler (g++/clang++/c++) — on Atomic: rpm-ostree install gcc-c++ or use a toolbox container" >&2; exit 1; }
export CC CXX
echo "CXX=$CXX"
echo 'int main(){return 0;}' > "$BUILD/cctest.c" && "$CC" -o "$BUILD/cctest" "$BUILD/cctest.c" || { echo "C compiler $CC does not work (try installing gcc)" >&2; exit 1; }
command -v make >/dev/null 2>&1 || { echo "need make" >&2; exit 1; }
command -v tar >/dev/null 2>&1 || { echo "need tar" >&2; exit 1; }
command -v git >/dev/null 2>&1 || { echo "need git" >&2; exit 1; }
export PKG_CONFIG_PATH="$LIBDIR/lib/pkgconfig${PKG_CONFIG_PATH:+:$PKG_CONFIG_PATH}"
export CPPFLAGS="-I$LIBDIR/include"
export LDFLAGS="-L$LIBDIR/lib"
export LIBRARY_PATH="$LIBDIR/lib${LIBRARY_PATH:+:$LIBRARY_PATH}"
echo "CC=$CC PKG_CONFIG_PATH=$PKG_CONFIG_PATH"

# ================================================================ fetch sources
say "fetching source repos"
clone() { if [ -d "$2/.git" ]; then git -C "$2" fetch -q --depth 1 origin HEAD && git -C "$2" checkout -q FETCH_HEAD; else git clone -q --depth 1 "$1" "$2"; fi; }
clone https://github.com/MarkovType/rexuiz.git        "$SRC/rexuiz"
clone https://github.com/MarkovType/DarkPlacesRM.git  "$SRC/DarkPlacesRM"
clone https://github.com/MarkovType/1vs1.git           "$SRC/1vs1"
clone https://github.com/kasymovga/gmqcc.git          "$SRC/gmqcc"
clone https://github.com/MarkovType/d0_blind_id.git     "$SRC/d0_blind_id"   # fork with large-detached-message fix (7c3768a)
clone https://github.com/libtom/libtommath.git        "$SRC/libtommath"
(cd "$SRC/libtommath" 2>/dev/null && git fetch -q --depth 1 origin tag v1.2.0 2>/dev/null && git checkout -q v1.2.0 2>/dev/null) || true  # d0_blind_id needs the 1.2.x API

# ================================================================ vendored dep tarballs
# (versions pinned; URLs mirror rexuiz/Makefile)
say "fetching vendored dependency tarballs"
fetch() { # fetch <url> <outfile>
    [ -s "$2" ] && return 0
    echo "  GET $1"
    $DL "$2" "$1" || { echo "  DOWNLOAD FAILED: $1" >&2; return 1; }
    [ -s "$2" ] || { echo "  EMPTY DOWNLOAD: $1" >&2; return 1; }
    tar tf "$2" >/dev/null 2>&1 || { echo "  BAD TARBALL (retrying once): $1" >&2; rm -f "$2"; $DL "$2" "$1"; }
    tar tf "$2" >/dev/null 2>&1 || { echo "  CORRUPT TARBALL: $1" >&2; exit 1; }
}
fetch "https://github.com/madler/zlib/releases/download/v1.3.2/zlib-1.3.2.tar.gz"                                        "$DEPS/zlib-1.3.2.tar.gz"
fetch "http://www.ijg.org/files/jpegsrc.v9d.tar.gz"                             "$DEPS/jpegsrc.v9d.tar.gz"
fetch "http://prdownloads.sourceforge.net/libpng/libpng-1.6.36.tar.gz?download" "$DEPS/libpng-1.6.36.tar.gz"
fetch "https://downloads.xiph.org/releases/ogg/libogg-1.3.5.tar.gz"           "$DEPS/libogg-1.3.5.tar.gz"
fetch "https://downloads.xiph.org/releases/vorbis/libvorbis-1.3.7.tar.gz"        "$DEPS/libvorbis-1.3.7.tar.gz"
fetch "https://archive.mozilla.org/pub/opus/opus-1.3.1.tar.gz"                   "$DEPS/opus-1.3.1.tar.gz"
fetch "https://download.savannah.gnu.org/releases/freetype/freetype-2.10.4.tar.gz" "$DEPS/freetype-2.10.4.tar.gz"
fetch "https://github.com/libsdl-org/SDL/releases/download/release-2.0.20/SDL2-2.0.20.tar.gz" "$DEPS/SDL2-2.0.20.tar.gz"
fetch "https://curl.se/download/curl-7.68.0.tar.gz"                              "$DEPS/curl-7.68.0.tar.gz"
fetch "https://ftp.gnu.org/gnu/libmicrohttpd/libmicrohttpd-0.9.71.tar.gz"       "$DEPS/libmicrohttpd-0.9.71.tar.gz"

# ================================================================ build deps into $LIBDIR
say "building vendored deps into $LIBDIR"
build_zlib() {
    [ -f "$LIBDIR/lib/libz.a" ] && return 0
    d="$BUILD/zlib"; mkdir -p "$d"; tar xzf "$DEPS/zlib-1.3.2.tar.gz" -C "$d" --strip-components=1
    (cd "$d" && ./configure --prefix="$LIBDIR" --static >/dev/null && make -j"$(nproc)" >/dev/null && make install >/dev/null)
}
build_jpeg() {
    [ -f "$LIBDIR/lib/libjpeg.a" ] && return 0
    d="$BUILD/jpeg"; mkdir -p "$d"; tar xzf "$DEPS/jpegsrc.v9d.tar.gz" -C "$d" --strip-components=1
    (cd "$d" && ./configure --prefix="$LIBDIR" --enable-static --disable-shared >/dev/null && make -j"$(nproc)" >/dev/null && make install >/dev/null)
}
build_png() {
    [ -f "$LIBDIR/lib/libpng.a" ] && return 0
    d="$BUILD/libpng"; mkdir -p "$d"; tar xzf "$DEPS/libpng-1.6.36.tar.gz" -C "$d" --strip-components=1
    (cd "$d" && ./configure --prefix="$LIBDIR" --enable-static --disable-shared CPPFLAGS="-I$LIBDIR/include" LDFLAGS="-L$LIBDIR/lib" >/dev/null && make -j"$(nproc)" >/dev/null && make install >/dev/null)
}
build_ogg_vorbis() {
    [ -f "$LIBDIR/lib/libvorbisfile.a" ] && return 0
    d="$BUILD/ogg"; mkdir -p "$d"; tar xzf "$DEPS/libogg-1.3.5.tar.gz" -C "$d" --strip-components=1
    (cd "$d" && ./configure --prefix="$LIBDIR" --enable-static --disable-shared >/dev/null && make -j"$(nproc)" >/dev/null && make install >/dev/null)
    d="$BUILD/vorbis"; mkdir -p "$d"; tar xzf "$DEPS/libvorbis-1.3.7.tar.gz" -C "$d" --strip-components=1
    (cd "$d" && ./configure --prefix="$LIBDIR" --enable-static --disable-shared CPPFLAGS="-I$LIBDIR/include" LDFLAGS="-L$LIBDIR/lib" >/dev/null && make -j"$(nproc)" >/dev/null && make install >/dev/null)
}
build_freetype() {
    [ -f "$LIBDIR/lib/libfreetype.a" ] && return 0
    d="$BUILD/freetype"; mkdir -p "$d"; tar xzf "$DEPS/freetype-2.10.4.tar.gz" -C "$d" --strip-components=1
    (cd "$d" && ./configure --prefix="$LIBDIR" --enable-static --disable-shared --with-zlib=yes --with-png=yes --with-harfbuzz=no --with-bzip2=no CPPFLAGS="-I$LIBDIR/include" LDFLAGS="-L$LIBDIR/lib" >/dev/null && make -j"$(nproc)" >/dev/null && make install >/dev/null)
}
build_sdl2() {
    [ -f "$LIBDIR/lib/libSDL2.a" ] && return 0
    d="$BUILD/SDL2"; mkdir -p "$d"; tar xzf "$DEPS/SDL2-2.0.20.tar.gz" -C "$d" --strip-components=1
    (cd "$d" && ./configure --prefix="$LIBDIR" --enable-static --disable-shared >/dev/null && make -j"$(nproc)" >/dev/null && make install >/dev/null)
}
build_curl() {
    [ -f "$LIBDIR/lib/libcurl.a" ] && return 0
    d="$BUILD/curl"; mkdir -p "$d"; tar xzf "$DEPS/curl-7.68.0.tar.gz" -C "$d" --strip-components=1
    (cd "$d" && ./configure --prefix="$LIBDIR" --enable-static --disable-shared --without-ssl --without-nghttp2 --without-libpsl --without-brotli --without-zstd --disable-ldap CPPFLAGS="-I$LIBDIR/include" LDFLAGS="-L$LIBDIR/lib" >/dev/null && make -j"$(nproc)" >/dev/null && make install >/dev/null)
}
build_microhttpd() {
    [ -f "$LIBDIR/lib/libmicrohttpd.a" ] && return 0
    d="$BUILD/mhd"; mkdir -p "$d"; tar xzf "$DEPS/libmicrohttpd-0.9.71.tar.gz" -C "$d" --strip-components=1
    (cd "$d" && ./configure --prefix="$LIBDIR" --enable-static --disable-shared --disable-https >/dev/null && make -j"$(nproc)" >/dev/null && make install >/dev/null)
}
for fn in build_zlib build_jpeg build_png build_ogg_vorbis build_freetype build_sdl2 build_curl build_microhttpd; do
    $fn || { echo "BUILD FAILED: $fn" >&2; exit 1; }
done

# bignum backend for d0_blind_id: prefer gmp if present, else tommath (vendored in d0_blind_id, no deps)
say "checking bignum backend"
if "$CC" -lgmp -x c -o "$BUILD/gmptest" - <<'EOF' 2>/dev/null
#include <gmp.h>
int main(){ mpz_t x; mpz_init(x); mpz_clear(x); return 0; }
EOF
then
    BIGNUM_BACKEND=gmp; BIGNUM_LIBS="-lgmp"; BIGNUM_SRC="d0_bignum-gmp.c"; BIGNUM_INC=""
    echo "using system gmp"
else
    BIGNUM_BACKEND=tommath; BIGNUM_LIBS="-ltommath"; BIGNUM_SRC="d0_bignum-tommath.c"
    # build libtommath (all .c in one archive)
    (cd "$SRC/libtommath" && "$CC" -O2 -fPIC -c *.c -I. >/dev/null 2>&1 && ar rcs "$LIBDIR/lib/libtommath.a" *.o) || { echo "TOMMATH BUILD FAILED" >&2; exit 1; }
[ -s "$LIBDIR/lib/libtommath.a" ] || { echo "libtommath.a missing/empty" >&2; exit 1; }
    BIGNUM_INC="-DTOMMATH -I$SRC/libtommath"
    echo "no usable gmp (Atomic without glibc-devel?) — using vendored libtommath"
fi

# ================================================================ gmqcc
say "building gmqcc"
make -C "$SRC/gmqcc" -j"$(nproc)" CC="$CC" CXX="$CXX" >/dev/null || { echo "GMQCC BUILD FAILED" >&2; exit 1; }
GMQCC="$SRC/gmqcc/gmqcc"

# ================================================================ d0_blind_id shared lib
say "building libd0_blind_id.so"
"$CC" -shared -fPIC -O2 -o "$LIBDIR/lib/libd0_blind_id.so.0" \
    "$SRC/d0_blind_id/d0.c" "$SRC/d0_blind_id/d0_blind_id.c" \
    "$SRC/d0_blind_id/$BIGNUM_SRC" "$SRC/d0_blind_id/d0_iobuf.c" \
    "$SRC/d0_blind_id/d0_rijndael.c" "$SRC/d0_blind_id/sha2.c" \
    $([ "$BIGNUM_BACKEND" = tommath ] && echo "$LIBDIR/lib/libtommath.a") \
    -I"$SRC/d0_blind_id" $BIGNUM_INC -I"$LIBDIR/include" -L"$LIBDIR/lib" $BIGNUM_LIBS
ln -sf libd0_blind_id.so.0 "$LIBDIR/lib/libd0_blind_id.so"
"$CC" -shared -fPIC -O2 -o "$LIBDIR/lib/libd0_rijndael.so.0" "$SRC/d0_blind_id/d0_rijndael.c" -I"$SRC/d0_blind_id"
ln -sf libd0_rijndael.so.0 "$LIBDIR/lib/libd0_rijndael.so"
[ -f "$LIBDIR/lib/libd0_blind_id.so.0" ] && [ -f "$LIBDIR/lib/libd0_rijndael.so.0" ] || { echo "D0 LIB BUILD FAILED" >&2; exit 1; }
echo "d0 libs: $(ls -la $LIBDIR/lib/libd0_*.so* | tr '\n' ' ')"
# reference verifier binary (32-bit prebuilt from upstream, else build native)
if [ -f "$SRC/d0_blind_id/misc/infrastructure/keygen/crypto-keygen-standalone" ]; then
    cp "$SRC/d0_blind_id/misc/infrastructure/keygen/crypto-keygen-standalone" "$LIBDIR/crypto-keygen-standalone"
    chmod +x "$LIBDIR/crypto-keygen-standalone"
fi
if [ ! -x "$LIBDIR/crypto-keygen-standalone" ] || ! "$LIBDIR/crypto-keygen-standalone" 2>/dev/null | head -1 | grep -q Usage; then
    gcc -O2 -o "$LIBDIR/crypto-keygen-standalone" "$SRC/d0_blind_id/main.c" \
        "$SRC/d0_blind_id/d0.c" "$SRC/d0_blind_id/d0_blind_id.c" \
        "$SRC/d0_blind_id/$BIGNUM_SRC" "$SRC/d0_blind_id/d0_iobuf.c" \
        "$SRC/d0_blind_id/d0_rijndael.c" "$SRC/d0_blind_id/sha2.c" \
        -I"$SRC/d0_blind_id" $BIGNUM_INC -I"$LIBDIR/include" -L"$LIBDIR/lib" $BIGNUM_LIBS
fi

# ================================================================ 1vs1 mod
say "building 1vs1 mod (dmstats)"
make -C "$SRC/1vs1" QCC="$GMQCC" -j"$(nproc)" CC="$CC" >/dev/null || { echo "1VS1 BUILD FAILED" >&2; exit 1; }

# ================================================================ engine
say "building rexuiz-dedicated (DP_CRYPTO enabled, vendored libs)"
make -C "$SRC/DarkPlacesRM" -j"$(nproc)" sv-rexuiz \
    CC="$CC" \
    PKG_CONFIG_PATH="$PKG_CONFIG_PATH" LIBRARY_PATH="$LIBDIR/lib" \
    DP_LINK_ZLIB=static DP_LINK_JPEG=static DP_LINK_PNG=static \
    DP_LINK_OGGVORBIS=static DP_LINK_OPUS=static DP_LIBMICROHTTPD=static \
    DP_LINK_CURL=static DP_LINK_FREETYPE=static \
    DP_LINK_CRYPTO=shared DP_LINK_CRYPTO_RIJNDAEL=shared \
    CFLAGS="-I$LIBDIR/include" \
    LIB_CRYPTO="-L$LIBDIR/lib -ld0_blind_id" \
    LIB_CRYPTO_RIJNDAEL="-L$LIBDIR/lib -ld0_rijndael" \
    LIB_MICROHTTPD="-L$LIBDIR/lib -lmicrohttpd" \
    LIBS_EXTRA="-L$LIBDIR/lib -lz -ljpeg -lpng -logg -lvorbis -lvorbisfile -lopus -lfreetype -lcurl -lmicrohttpd $BIGNUM_LIBS" \
    >/dev/null
ENGINE="$SRC/DarkPlacesRM/rexuiz-dedicated"
[ -x "$ENGINE" ] || { echo "engine build failed" >&2; exit 1; }

# ================================================================ install
if [ "${BUILD_ONLY:-0}" = "1" ]; then say "BUILD_ONLY set — not installing"; exit 0; fi
say "installing into $DEST"
mkdir -p "$DEST/data"
cp "$ENGINE" "$DEST/rexuiz-dedicated"
cp "$LIBDIR/lib/libd0_blind_id.so.0" "$DEST/"
ln -sf libd0_blind_id.so.0 "$DEST/libd0_blind_id.so"
cp "$LIBDIR/lib/libd0_rijndael.so.0" "$DEST/"
ln -sf libd0_rijndael.so.0 "$DEST/libd0_rijndael.so"
cp "$LIBDIR/crypto-keygen-standalone" "$DEST/" 2>/dev/null || true
cp "$SRC/1vs1/1vs1.dat" "$SRC/1vs1/1vs1.cfg" "$SRC/1vs1/menu.dat" "$DEST/data/"
for p in "$SRC/1vs1"/cl_1vs1-*.pk3; do cp "$p" "$DEST/data/"; done
for srcdir in "${GAME_ROOT:-$(dirname "$DEST")/Rexuiz/data}" "$(dirname "$DEST")/Rexuiz/data" "$HOME/.local/share/rexuiz/data"; do
    if [ -d "$srcdir" ] && ls "$srcdir"/*.pk3 >/dev/null 2>&1; then
        cp -n "$srcdir"/*.pk3 "$DEST/data/" 2>/dev/null || true
        break
    fi
done
[ -f "$ROOT/dm-stats-ca/stats_ca-public.d0pk" ] && cp "$ROOT/dm-stats-ca/stats_ca-public.d0pk" "$DEST/server_0.d0pk"
cat > "$DEST/run.sh" <<'EOS'
#!/bin/sh
cd "$(dirname "$0")"
export LD_LIBRARY_PATH="$PWD:$LD_LIBRARY_PATH"
exec ./rexuiz-dedicated -basedir "$PWD" -dedicated +map q1dm4_rex_v2
EOS
chmod +x "$DEST/run.sh"
[ -f "$DEST/data/server.cfg" ] || cat > "$DEST/data/server.cfg" <<'EOS'
exec 1vs1.cfg
hostname "[ARG]Mark's server (STATS ENABLED)"
port 26020
gametype dm
set g_dm_timelimit "10"
set g_dm_scorelimit "30"
minplayers 2
maxplayers 16
sv_dm_stats 1
set sv_dm_stats_keyid 0
set sv_dm_stats_url "http://179.237.110.37:81/api/matches"
set sv_dm_stats_send_ip 1
log_file server.log
EOS

say "done — server ready in $DEST"
echo "onboard once (CA service must be up on the stats host, port 18080):"
echo "  printf 'crypto_keygen 0 http://<stats-vps>:18080/?ca=0&key=\\nquit\\n' > $DEST/data/autoexec.cfg"
echo "  $DEST/run.sh    # then delete data/autoexec.cfg"
echo "register the printed fingerprint as DM_STATS_FPS on the stats host, restart dm_ingest."
