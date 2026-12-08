"""The pump.fun bonding curve read without any package: base58, program-derived addresses and the curve account.

Pure standard library, no network. A pump.fun token's bonding-curve account is a program-derived address (PDA) of the
pump.fun program with the seeds b"bonding-curve" + the mint's 32 bytes. Its data starts with the Anchor account
discriminator (8 bytes), five u64 reserves, then one byte `complete`: 1 once the token graduated (left the curve),
0 while it is still on the curve. parse_curve reads only these first 49 bytes; anything else is "unknown", never an
exception. The 32 bytes after them are the token's creator (curve_creator).

Checked on 8 Dec 2026 against the public Solana RPC for three mints (see tests/test_ltcheck_offline.py).
"""
import hashlib

B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_B58_IDX = {c: i for i, c in enumerate(B58)}
PUMP_PROGRAM = "6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P"
# Anchor discriminator of the pump.fun BondingCurve account: sha256("account:BondingCurve")[:8]
CURVE_DISC = hashlib.sha256(b"account:BondingCurve").digest()[:8]
CURVE_MIN_LEN = 49

_P = 2 ** 255 - 19
_D = (-121665 * pow(121666, _P - 2, _P)) % _P
_SQRT_M1 = pow(2, (_P - 1) // 4, _P)


def b58decode(s):
    """Bytes of a base58 string (Bitcoin alphabet). ValueError on any other character."""
    if not isinstance(s, str):
        raise ValueError("not a string")
    n = 0
    for ch in s:
        i = _B58_IDX.get(ch)
        if i is None:
            raise ValueError("not base58")
        n = n * 58 + i
    raw = n.to_bytes((n.bit_length() + 7) // 8, "big") if n else b""
    pad = len(s) - len(s.lstrip("1"))
    return b"\0" * pad + raw


def b58encode(b):
    n = int.from_bytes(b, "big")
    out = ""
    while n:
        n, r = divmod(n, 58)
        out = B58[r] + out
    return "1" * (len(b) - len(b.lstrip(b"\0"))) + out


def on_curve(b):
    """True when 32 bytes decode to a point on ed25519 (RFC 8032 section 5.1.3 decoding)."""
    if len(b) != 32:
        return False
    y = int.from_bytes(b, "little") & ((1 << 255) - 1)
    if y >= _P:
        return False
    y2 = y * y % _P
    u, v = (y2 - 1) % _P, (_D * y2 + 1) % _P
    x2 = u * pow(v, _P - 2, _P) % _P
    if x2 == 0:
        return True
    x = pow(x2, (_P + 3) // 8, _P)
    if (x * x - x2) % _P == 0:
        return True
    x = x * _SQRT_M1 % _P
    return (x * x - x2) % _P == 0


def find_pda(seeds, program):
    """(address, bump) of the program-derived address: the first bump from 255 down whose hash is off the curve."""
    prog = b58decode(program) if isinstance(program, str) else bytes(program)
    base = b"".join(seeds)
    for bump in range(255, -1, -1):
        h = hashlib.sha256(base + bytes([bump]) + prog + b"ProgramDerivedAddress").digest()
        if not on_curve(h):
            return b58encode(h), bump
    raise ValueError("no program address")


def curve_address(mint):
    """The pump.fun bonding-curve account of a mint (base58)."""
    raw = b58decode(mint)
    if len(raw) != 32:
        raise ValueError("not a 32-byte address")
    return find_pda([b"bonding-curve", raw], PUMP_PROGRAM)[0]


def parse_curve(raw):
    """"complete" (graduated), "open" (still on the curve) or "unknown" (wrong length, discriminator or flag)."""
    try:
        raw = bytes(raw or b"")
    except (TypeError, ValueError):
        return "unknown"
    if len(raw) < CURVE_MIN_LEN or raw[:8] != CURVE_DISC:
        return "unknown"
    flag = raw[48]
    return "complete" if flag == 1 else ("open" if flag == 0 else "unknown")


CREATOR_AT = 49          # the creator's 32 bytes start right after the `complete` byte
SLICE_AT, SLICE_LEN = 48, 33   # the cheap read: only `complete` + creator (getMultipleAccounts dataSlice)


def curve_creator(raw):
    """(creator as base58 or None, is_pda) from a bonding-curve account: the creator is bytes 49..81 (checked on
    8 Dec 2026 on three graduated mints; the account outlives graduation). `raw` is either the whole account or the
    33-byte slice from offset 48 (complete + creator). None when the data is too short or the field is all zero.
    is_pda: the address is not on the ed25519 curve, so it is a program-derived account (the creator fee was handed
    to a program, e.g. fee sharing) and not a person's wallet."""
    try:
        raw = bytes(raw or b"")
    except (TypeError, ValueError):
        return None, False
    if len(raw) == SLICE_LEN:
        key = raw[1:33]
    elif len(raw) >= CREATOR_AT + 32:
        key = raw[CREATOR_AT:CREATOR_AT + 32]
    else:
        return None, False
    if not any(key):
        return None, False
    return b58encode(key), not on_curve(key)
