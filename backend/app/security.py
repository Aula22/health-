"""Passwords, tokens and the small validators that protect accounts.

* Passwords are hashed with Argon2id (the OWASP-recommended default) and never stored or logged in clear.
* Session and e-mail tokens are random 256-bit values; only their SHA-256 is stored.
* No composition rules ("one capital, one symbol"): the policy is length plus a refusal of common passwords,
  as in NIST SP 800-63B. This is a floor, not a promise that a password is strong.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import unicodedata

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

PASSWORD_MIN, PASSWORD_MAX = 10, 128
DISPLAY_NAME_MIN, DISPLAY_NAME_MAX = 3, 30

_PRODUCTION_HASHER = PasswordHasher()  # Argon2id: 64 MiB, 3 passes, 4 lanes
_FAST_HASHER = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)  # tests only; refused in production


def hasher(fast: bool = False) -> PasswordHasher:
    return _FAST_HASHER if fast else _PRODUCTION_HASHER


def hash_password(password: str, fast: bool = False) -> str:
    return hasher(fast).hash(unicodedata.normalize("NFKC", password))


def verify_password(stored_hash: str, password: str) -> bool:
    """True only when the password matches. Works with either hasher setting (parameters live in the hash)."""
    try:
        return _PRODUCTION_HASHER.verify(stored_hash, unicodedata.normalize("NFKC", password))
    except (VerificationError, InvalidHashError):
        return False


def needs_rehash(stored_hash: str) -> bool:
    try:
        return _PRODUCTION_HASHER.check_needs_rehash(stored_hash)
    except InvalidHashError:
        return True


# A hash to compare against when the e-mail is unknown, so "no such account" takes as long as "wrong password".
DUMMY_HASH = _PRODUCTION_HASHER.hash("dummy password used only to equalize timing")

COMMON_PASSWORDS = frozenset(
    """password password1 password12 password123 passw0rd p@ssw0rd p@ssword 123456 1234567 12345678 123456789
    1234567890 12345678910 0123456789 1111111111 0000000000 qwerty qwerty123 qwertyuiop qwertyuiop123 qazwsxedc
    1q2w3e4r 1q2w3e4r5t 1qaz2wsx zxcvbnm asdfghjkl iloveyou iloveyou1 letmein letmein123 welcome welcome1
    welcome123 admin admin123 administrator changeme trustno1 sunshine princess football baseball dragon master
    monkey shadow superman batman abc123 abcd1234 abcdefghij monkey123 dragon123 master123 football1 baseball1
    starwars whatever freedom computer internet michael jennifer jessica charlie summer2020 summer2021 summer2022
    summer2023 summer2024 winter2024 spring2024 password2024 password2023 password2022 password2025 password2026
    globalawareness medaccess health123 healthcare""".split()
)


def check_password(password: str, email: str = "", display_name: str = "") -> str | None:
    """Return an error code, or None when the password is acceptable."""
    pw = unicodedata.normalize("NFKC", password)
    if len(pw) < PASSWORD_MIN:
        return "password_too_short"
    if len(pw) > PASSWORD_MAX:
        return "password_too_long"
    lowered = pw.casefold()
    stripped = re.sub(r"[\W_]+", "", lowered)
    if lowered in COMMON_PASSWORDS or stripped in COMMON_PASSWORDS or len(set(lowered)) <= 2:
        return "password_common"
    # a common word with digits after it ("password2031"), or one repeated ("passwordpassword")
    base = stripped.rstrip("0123456789")
    unit = re.fullmatch(r"(.+?)\1+", base)
    if base in COMMON_PASSWORDS or (unit and unit.group(1) in COMMON_PASSWORDS):
        return "password_common"
    # sequences such as 0123456789012 or abcdefghijkl
    if re.fullmatch(r"(?:0123456789|1234567890|abcdefghij|qwertyuiop|asdfghjkl)+.*", stripped) and len(set(stripped)) <= 10:
        return "password_common"
    local = email.split("@")[0].casefold() if email else ""
    for personal in (local, display_name.casefold()):
        folded = re.sub(r"[\W_]+", "", personal)
        if len(folded) >= 4 and folded in stripped:  # ignoring dots, dashes and spaces on both sides
            return "password_personal"
    return None


# ------------------------------------------------------------------------------------------- tokens
def new_token() -> tuple[str, str]:
    """(value to give the browser or put in a link, value to store)."""
    raw = secrets.token_urlsafe(32)
    return raw, token_hash(raw)


def token_hash(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def same_secret(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


# ------------------------------------------------------------------------------------ e-mail and names
_EMAIL = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,24}$")


def normalize_email(value: str) -> str | None:
    """Lower-cased address, or None if it is not plausibly one. (Only a message to it can prove it exists.)"""
    email = value.strip()
    if len(email) > 254 or ".." in email or email.startswith(".") or ".@" in email or not _EMAIL.match(email):
        return None
    return email.lower()


_NAME_OK = re.compile(r"^[\w .\-]+$")  # letters, digits, underscore, space, dot, dash (Unicode aware)
RESERVED_NAMES = frozenset(
    "admin administrator moderator mod staff support help team official globalawareness medaccess system root "
    "deleteduser deleted anonymous nobody null undefined".split()
)


IMPERSONATION_WORDS = ("admin", "moderator", "globalawareness", "medaccess")


def clean_display_name(value: str, allow_reserved: bool = False) -> tuple[str | None, str | None]:
    """(cleaned name, None) or (None, error code). Only the command line that creates staff may use reserved names."""
    name = unicodedata.normalize("NFKC", value)
    name = re.sub(r"\s+", " ", name).strip()
    if not (DISPLAY_NAME_MIN <= len(name) <= DISPLAY_NAME_MAX) or not _NAME_OK.match(name):
        return None, "display_name_invalid"
    if any(unicodedata.category(ch).startswith(("C", "Z")) and ch != " " for ch in name):
        return None, "display_name_invalid"  # control, format (zero-width, bidi) and odd space characters
    if not re.search(r"[^\W_]", name):
        return None, "display_name_invalid"  # needs at least one letter or digit
    if re.search(r"(https?:|www\.|@|\.(com|org|net|io|co)\b)", name, re.I):
        return None, "display_name_invalid"  # no addresses, handles or links
    key = name_key(name)
    # Names that could be mistaken for the site's own people or the site itself ("Admin Sarah", "GlobalAwareness_team").
    reserved = key in RESERVED_NAMES or any(word in key for word in IMPERSONATION_WORDS) or re.fullmatch(r"(staff|support|team|official|help)\d*", key)
    if reserved and not allow_reserved:
        return None, "display_name_reserved"
    return name, None


def name_key(name: str) -> str:
    """What makes two names 'the same': case, spacing and the . _ - separators are ignored."""
    return re.sub(r"[\s._\-]+", "", unicodedata.normalize("NFKC", name).casefold())
