"""Automatic first look at a post or comment (manual Part VIII, moderation layers 1 and 2).

This is deliberately modest. It catches a few clear patterns and asks a person to look; it does NOT decide who is
right and it is NOT a hate-speech detector. It cannot read context, irony, quotations, other languages or
deliberately disguised spelling, so it will miss things and sometimes flag legitimate discussion. Human moderators
and reports are the real safeguard. Three outcomes:

  ok    nothing found
  warn  the writer sees a message and must confirm before it is posted (it is still visible to moderators)
  hold  the text is saved but only its author and moderators can see it until a moderator approves it
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

# rule id -> (level, compiled pattern)
_RULES: list[tuple[str, str, re.Pattern]] = [
    ("threat", "hold", re.compile(
        r"\b(i|we)\s*(will|'ll|'m going to|am going to|'m gonna|am gonna|gonna|shall)\s+(kill|murder|hurt|shoot|stab|rape|beat up|burn|find)\s+(you|u|him|her|them|your|his|their|every(one|body)|all of)\b"
        r"|\b(kill|murder|exterminate|shoot|hang|burn)\s+(them\s+)?(all|every(one|body))\b"
        r"|\byou\s+(should|deserve to|will|are going to)\s+(die|burn|suffer)\b"
        r"|\b(kill yourself|go die|kys)\b", re.I)),
    ("dehumanizing", "hold", re.compile(
        r"\b(sub-?human|go back to (your|their) (own )?countr(y|ies))\b"
        r"|\b(these|those|all)\s+\w+\s+(people\s+)?(are|is)\s+(just\s+)?(vermin|cockroaches|a disease|a plague|savages)\b", re.I)),
    ("insult", "warn", re.compile(
        r"\byou(?:'re|\s+are|\s+people are)\s+(an?\s+)?(idiots?|stupid|morons?|pathetic|worthless|scum|trash|liars?|fools?)\b"
        r"|\b(shut up|f+u+c+k\s+(you|off))\b", re.I)),
    ("personal_details", "hold", re.compile(
        r"[\w.+-]+@[\w-]+(\.[\w-]+)+"                                  # an e-mail address
        r"|(?<![\w+])\+\d[\d\s().-]{8,}\d"                              # +international number
        r"|\(\d{3}\)\s?\d{3}[-.\s]\d{4}"                                # (202) 555-0143
        r"|(?<!\d)\d{3}[-.]\d{3}[-.]\d{4}(?!\d)", re.I)),                # 202-555-0143 (not a run of years)
    ("street_address", "warn", re.compile(
        r"\b\d{1,5}\s+[A-Za-z][\w'. ]{2,30}\s(street|st\.?|avenue|ave\.?|road|rd\.?|lane|ln\.?|boulevard|blvd\.?|drive|dr\.?)\b", re.I)),
    ("fundraising", "hold", re.compile(
        r"\b(paypal\.me|cash\.?app|venmo|gofund\.?me|bitcoin|btc|ethereum|wallet address|western union|moneygram|"
        r"gift ?cards?|wire transfer|bank account|iban|routing number|send (me|us) (money|funds|cash)|donate to my)\b", re.I)),
    ("link_shortener", "hold", re.compile(
        r"https?://(www\.)?(bit\.ly|tinyurl\.com|t\.co|goo\.gl|ow\.ly|is\.gd|cutt\.ly|rb\.gy|shorturl\.at)/", re.I)),
    ("health_claim", "warn", re.compile(
        r"\b(miracle cure|cures? (all )?(cancer|hiv|aids|malaria|diabetes)|vaccines? cause autism|doctors don'?t want you to know|"
        r"100% (safe|effective|cure)|guaranteed cure)\b", re.I)),
]
_URL = re.compile(r"https?://\S+|www\.\S+", re.I)
_LETTERS = re.compile(r"[^\W\d_]", re.U)

# What a person is told for each rule (looked up as screen.<id> in the locale file).
RULE_IDS = tuple(r[0] for r in _RULES) + ("many_links", "new_account_link", "shouting", "repetition")


@dataclass
class Screen:
    level: str = "ok"
    flags: list[str] = field(default_factory=list)

    def add(self, flag: str, level: str) -> None:
        if flag not in self.flags:
            self.flags.append(flag)
        if level == "hold" or (level == "warn" and self.level == "ok"):
            self.level = level


def screen(text: str, account_age_hours: float = 1000.0) -> Screen:
    result = Screen()
    for rule_id, level, pattern in _RULES:
        if pattern.search(text):
            result.add(rule_id, level)
    links = _URL.findall(text)
    if len(links) >= 4:
        result.add("many_links", "hold")
    elif len(links) >= 3:
        result.add("many_links", "warn")
    if links and account_age_hours < 24:
        result.add("new_account_link", "hold")  # a common spam pattern: a brand-new account posting links
    letters = _LETTERS.findall(text)
    if len(letters) >= 30 and sum(ch.isupper() for ch in letters) / len(letters) > 0.7:
        result.add("shouting", "warn")
    if re.search(r"(.)\1{9,}", text) or _repeated_word(text):
        result.add("repetition", "warn")
    return result


def _repeated_word(text: str) -> bool:
    """Copy-paste spam: one word making up most of the text, or the same sentence over and over."""
    folded = text.casefold()
    words = re.findall(r"\w+", folded)
    if len(words) >= 8 and max(Counter(words).values()) / len(words) >= 0.5:
        return True
    sentences = [re.sub(r"\s+", " ", part).strip() for part in re.split(r"[.!?\n]+", folded)]
    counts = Counter(part for part in sentences if len(part) >= 10)
    return bool(counts) and max(counts.values()) >= 4
