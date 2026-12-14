"""SHA-512-crypt and the modem's normal web login proof."""

from hashlib import sha512
from itertools import cycle, islice
from secrets import randbelow

ALPHABET = "./0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"


def sha512_crypt(password: str, salt: str) -> str:
    """Calculate the router's fixed 5000-round SHA-512-crypt hash."""
    key = password.encode("utf-8")
    salt_bytes = salt.encode("ascii")
    size = len(key)
    alternate = sha512(key + salt_bytes + key).digest()
    initial = sha512(key + salt_bytes + bytes(islice(cycle(alternate), size)))
    remaining = size
    while remaining:
        initial.update(alternate if remaining & 1 else key)
        remaining >>= 1
    digest = initial.digest()

    key_bytes = bytes(islice(cycle(sha512(key * size).digest()), size))
    salt_digest = sha512(salt_bytes * (16 + digest[0])).digest()
    salt_bytes = salt_digest[: len(salt_bytes)]
    for index in range(5000):
        round_hash = sha512(key_bytes if index & 1 else digest)
        if index % 3:
            round_hash.update(salt_bytes)
        if index % 7:
            round_hash.update(key_bytes)
        round_hash.update(digest if index & 1 else key_bytes)
        digest = round_hash.digest()

    encoded = []
    for offset in range(21):
        group = (offset, offset + 21, offset + 42)
        rotation = offset % 3
        value = int.from_bytes(bytes(digest[i] for i in group[rotation:] + group[:rotation]))
        encoded.extend(ALPHABET[(value >> shift) & 63] for shift in range(0, 24, 6))
    encoded.extend((ALPHABET[digest[63] & 63], ALPHABET[digest[63] >> 6]))
    return f"$6${salt}$" + "".join(encoded)


def login_form(password: str, salt: str, nonce: str) -> dict[str, str]:
    """Build the form submitted by the router's web login."""
    digest = sha512_crypt(password, salt)
    proof = sha512(f"admin:{nonce}:{digest[3:]}".encode()).hexdigest()
    cnonce = f"{randbelow(10**19):019d}"
    return {
        "login": "admin",
        "auth_key": sha512(f"{proof}:0:{cnonce}".encode()).hexdigest(),
        "cnonce": cnonce,
    }
