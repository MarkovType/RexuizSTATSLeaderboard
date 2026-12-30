# Prebuilt stats-enabled server binaries (x86_64 Linux)

- `rexuiz-dedicated` — DarkPlacesRM engine with DP_CRYPTO + builtin #802 `uri_post_signed`
- `libd0_blind_id.so.0`, `libd0_rijndael.so.0` (+ `.so` symlinks) — vendored d0_blind_id crypto libs the engine dlopens

Usage: put all files in the same directory, run with `LD_LIBRARY_PATH` pointing there:

    LD_LIBRARY_PATH=. ./rexuiz-dedicated -basedir <game-dir> -dedicated +map aggressor

Keys: place `data/server_0.d0pk` (CA public key) and `data/server_0.d0si` (signed private ID)
in the instance's `data/` dir (next to `server.cfg`). Only x86_64 is provided.
