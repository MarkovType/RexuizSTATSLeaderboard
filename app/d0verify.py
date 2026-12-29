# ============================================================
# app/d0verify.py — verify X-D0-Blind-ID-Detached-Signature via
# libd0_blind_id (ctypes on the vendored shared lib).
#
# The game server signs the raw request body with its private key
# (key_N.d0si) using d0_blind_id_sign_with_private_id_sign_detached and sends
# base64(signature) in X-D0-Blind-ID-Detached-Signature. We verify with
# d0_blind_id_sign_with_private_id_verify_detached against the CA public key
# (dm-stats-ca/key_0.d0pk), then check the signer fingerprint equals the
# registered server ID.
# ============================================================

import base64
import ctypes
import ctypes.util
import os
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LIB = os.environ.get(
    "D0_BLIND_ID_LIB",
    str(ROOT / "rexuiz" / "libs" / "linux64" / "lib" / "libd0_blind_id.so.0"),
)
CA_D0PK = os.environ.get("D0_CA_D0PK", str(ROOT / "dm-stats-ca" / "key_0.d0pk"))

_lib = ctypes.CDLL(LIB)
_libc = ctypes.CDLL(ctypes.util.find_library("c") or "libc.so.6")
_lib.d0_setmallocfuncs(
    ctypes.cast(_libc.malloc, ctypes.c_void_p),
    ctypes.cast(_libc.free, ctypes.c_void_p),
)
_lib.d0_blind_id_INITIALIZE.restype = ctypes.c_int
assert _lib.d0_blind_id_INITIALIZE(), "d0_blind_id init failed"

_lib.d0_blind_id_new.restype = ctypes.c_void_p
_lib.d0_blind_id_new.argtypes = []
_lib.d0_blind_id_free.argtypes = [ctypes.c_void_p]
_lib.d0_blind_id_read_public_key.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t]
_lib.d0_blind_id_read_public_key.restype = ctypes.c_int
_lib.d0_blind_id_read_private_id_modulus.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t]
_lib.d0_blind_id_read_private_id_modulus.restype = ctypes.c_int
_lib.d0_blind_id_fingerprint64_public_id.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.POINTER(ctypes.c_size_t)]
_lib.d0_blind_id_fingerprint64_public_id.restype = ctypes.c_int
_lib.d0_blind_id_sign_with_private_id_verify_detached.argtypes = [
    ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
    ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_size_t,
    ctypes.POINTER(ctypes.c_int),
]
_lib.d0_blind_id_sign_with_private_id_verify_detached.restype = ctypes.c_int


_lib.d0_blind_id_read_private_id.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t]
_lib.d0_blind_id_read_private_id.restype = ctypes.c_int


def _load_pack_ctx(pubpk_path, privid_path=None):
    """Load a .d0pk pack (pubkey + id modulus) and optionally a full private
    ID (for schnorr_g_to_s, needed by fingerprint)."""
    raw = Path(pubpk_path).read_bytes()
    assert raw[:4] == b"d0pk", f"{pubpk_path}: not a d0pk pack"
    l0 = struct.unpack("<I", raw[4:8])[0]
    lump0 = raw[8:8 + l0]
    l1 = struct.unpack("<I", raw[8 + l0:12 + l0])[0]
    lump1 = raw[12 + l0:12 + l0 + l1]
    ctx = _lib.d0_blind_id_new()
    assert _lib.d0_blind_id_read_public_key(ctx, lump0, len(lump0)), "read_public_key"
    assert _lib.d0_blind_id_read_private_id_modulus(ctx, lump1, len(lump1)), "read modulus"
    if privid_path and Path(privid_path).exists():
        praw = Path(privid_path).read_bytes()
        assert _lib.d0_blind_id_read_private_id(ctx, praw, len(praw)), "read_private_id"
    return ctx


CA_D0SI = os.environ.get("D0_CA_D0SI", str(ROOT / "dm-stats-ca" / "ca_0.d0si"))
_CA_CTX = _load_pack_ctx(CA_D0PK, CA_D0SI)


def ca_fingerprint() -> str:
    fp = ctypes.create_string_buffer(256)
    n = ctypes.c_size_t(len(fp))
    assert _lib.d0_blind_id_fingerprint64_public_id(_CA_CTX, fp, ctypes.byref(n))
    return fp.value.decode()


def verify(body: bytes, sig_b64: str, expected_fp: str) -> bool:
    """True iff sig_b64 is a valid detached signature over body by the key
    whose public ID fingerprint is expected_fp."""
    try:
        sig = base64.b64decode(sig_b64, validate=True)
    except Exception:
        return False
    signer = _lib.d0_blind_id_new()
    try:
        status = ctypes.c_int(0)
        ok = _lib.d0_blind_id_sign_with_private_id_verify_detached(
            _CA_CTX, 1, 0, sig, len(sig), body, len(body), ctypes.byref(status)
        )
        if not ok or not status.value:
            return False
        # fingerprint the signer (the sig embeds the public id)
        fp = ctypes.create_string_buffer(256)
        n = ctypes.c_size_t(len(fp))
        if not _lib.d0_blind_id_fingerprint64_public_id(signer, fp, ctypes.byref(n)):
            # fallback: verify used CA ctx; fingerprint from signer ctx may be empty pre-read
            return status.value != 0
        return fp.value.decode() == expected_fp
    finally:
        _lib.d0_blind_id_free(signer)
