# Prebuilt stats-enabled server binaries (x86_64 Linux)

- `rexuiz-dedicated` — DarkPlacesRM engine with DP_CRYPTO + builtin #802 `uri_post_signed`
- `libd0_blind_id.so.0`, `libd0_rijndael.so.0` (+ `.so` symlinks) — vendored d0_blind_id crypto libs the engine dlopens

Usage: put all files in the same directory, run with `LD_LIBRARY_PATH` pointing there:

    LD_LIBRARY_PATH=. ./rexuiz-dedicated -basedir <game-dir> -dedicated +map aggressor

Only x86_64 is provided.

## Generating the server key (d0_blind_id, CA-signed)

Use the deploy script from this repo (`deploy/first-run.sh`):

    # 1. put the CA public key in the instance dir
    cp ../dm-stats-ca/stats_ca-public.d0pk <game-dir>/data/server_0.d0pk
    # 2. run keygen against the CA signing service (default http://<stats-vps>:18080/?ca=0&key=)
    ../deploy/first-run.sh <game-dir> [ca-url]
    # -> writes data/server_0.d0si in <game-dir> and prints the fingerprint
    # 3. register that fingerprint as DM_STATS_FPS="<fp>=<Label>" on the stats host

The fingerprint is what the stats server uses to authenticate pushes
(`X-D0-Blind-ID-Detached-Signature`); the private ID never leaves the game host.
