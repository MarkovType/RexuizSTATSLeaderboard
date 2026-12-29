# ============================================================
# app/d0verify.py — verify X-D0-Blind-ID-Detached-Signature with the
# REFERENCE tool (crypto-keygen-standalone from divVerent/d0_blind_id,
# vendored in rexuiz/d0_blind_id + a prebuilt binary or built locally).
#
#   crypto-keygen-standalone -p ca.d0pk -d body.bin -s sig.raw -O id.d0pi
# prints "<status>\n<fingerprint>" on success.
#
# The engine signs body + "\0" + query-string, so we reproduce that.
# Env: D0_KEYGEN (path to tool), D0_CA_D0PK (path to CA public key).
# ============================================================

import base64
import os
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
KEYGEN = os.environ.get(
    "D0_KEYGEN",
    str(ROOT / "rexuiz" / "d0_blind_id" / "crypto-keygen-standalone"),
)
_cand = [ROOT / "dm-stats-ca" / "key_0.d0pk", ROOT / "RexuizSTATSLeaderboard" / "dm-stats-ca" / "key_0.d0pk"]
CA_D0PK = os.environ.get("D0_CA_D0PK") or str(next(c for c in _cand if c.exists()))


def verify(body: bytes, sig_b64: str, query: bytes = b"", expected_fp: str = "") -> bool:
    """True iff the detached signature over body+\\0+query is valid and the
    signer fingerprint matches expected_fp (empty = any)."""
    try:
        sig = base64.b64decode(sig_b64, validate=True)
    except Exception:
        return False
    data = body + b"\x00" + query  # engine signs postdata + NUL + query string
    import sys
    print("DBG d0verify: bodylen=", len(body), "querylen=", len(query), file=sys.stderr)
    with tempfile.TemporaryDirectory() as td:
        bp, sp, op = (os.path.join(td, x) for x in ("body.bin", "sig.raw", "id.d0pi"))
        Path(bp).write_bytes(data)
        Path(sp).write_bytes(sig)
        r = subprocess.run(
            [KEYGEN, "-p", CA_D0PK, "-d", bp, "-s", sp, "-O", op],
            capture_output=True, timeout=30,
        )
        print("DBG keygen rc=", r.returncode, "stdout=", r.stdout.decode('ascii','ignore')[:120], "stderr=", r.stderr.decode('ascii','ignore')[:120], file=sys.stderr)
        if r.returncode != 0 or not os.path.exists(op):
            return False
        # -O writes the signer's public ID as a d0pk pack; fingerprint it with -p
        # -O wrote a d0pk pack of the signer; fingerprint it via -p on the CA
        # is wrong — the pack IS the signer's public id. Use -i on it? The tool
        # prints the fingerprint when given -p <pack> only if it's a d0pk —
        # cap_id.d0pi is d0pk-packed id; convert: -p accepts d0pk only.
        # Simpler: re-run verify with -O to a d0pk? The tool wrote d0pi (id pack).
        # Use the tool's stdout instead: it prints "status\nfingerprint".
        out = r.stdout.decode("ascii", "ignore").strip().splitlines()
        fp = out[-1] if out else ""
        status = out[0] if out else "0"
        if status != "0":
            return False
        return fp == expected_fp if expected_fp else bool(fp)
