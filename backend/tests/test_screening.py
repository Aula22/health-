"""The automatic first look at posts (screening.py). It is a filter for a few clear patterns, not a judge."""
import pytest

from app import screening
from app.screening import RULE_IDS, screen


def levels(text, **kw):
    r = screen(text, **kw)
    return r.level, r.flags


@pytest.mark.parametrize("text", [
    "The malaria vaccine rollout in Kenya is documented by WHO and UNICEF.",
    "Vaccination coverage was 87 % in 2019 (WHO/UNICEF). Population 1,234,567,890 people.",
    "I disagree with this report, and here is why: the sample was small. Please read https://www.who.int/data",
    "Years 2019 2020 2021 2022 were used, and 2010-2015-2020 trends.",
    "Schistosomiasis parasites are carried by snails; killing the snails is one control measure.",
    "Humans are animals, biologically. Cholera spreads through contaminated water.",
    "We will kill the mosquito larvae with larvicide.",     # a threat pattern needs a person as the target
    "This is a hard conversation but a respectful one.",
])
def test_ordinary_discussion_passes(text):
    assert levels(text) == ("ok", [])


@pytest.mark.parametrize("text,flag", [
    ("I will kill you", "threat"), ("we'll murder them all", "threat"), ("kill yourself", "threat"), ("you should die", "threat"),
    ("These people are vermin", "dehumanizing"), ("they are subhuman", "dehumanizing"), ("go back to your country", "dehumanizing"),
    ("contact me at jane@example.org", "personal_details"), ("call +1 202 555 0143 now", "personal_details"),
    ("ring (202) 555-0143", "personal_details"), ("202-555-0143", "personal_details"),
    ("send me money via paypal.me/x", "fundraising"), ("donate to my gofundme", "fundraising"), ("wire transfer to my bank account", "fundraising"),
    ("buy bitcoin and send it", "fundraising"), ("see https://bit.ly/abc123", "link_shortener"),
])
def test_clear_patterns_are_held_for_a_person(text, flag):
    level, flags = levels(text)
    assert level == "hold" and flag in flags


@pytest.mark.parametrize("text,flag", [
    ("you are stupid", "insult"), ("shut up", "insult"),
    ("I live at 221 Baker Street in town", "street_address"),
    ("This miracle cure for malaria works", "health_claim"), ("vaccines cause autism", "health_claim"),
    ("THIS IS ALL IN CAPITAL LETTERS AND NOTHING ELSE HERE FRIENDS", "shouting"),
    ("aaaaaaaaaaaaaaaaaaaa", "repetition"), ("help " * 9, "repetition"),
])
def test_borderline_patterns_ask_the_writer_to_confirm(text, flag):
    level, flags = levels(text)
    assert level == "warn" and flag in flags


def test_hold_beats_warn_and_flags_accumulate():
    r = screen("YOU ARE STUPID. I will kill you")
    assert r.level == "hold" and set(r.flags) == {"insult", "threat"}


def test_links_from_new_accounts_and_link_floods():
    assert levels("read https://example.org/a", account_age_hours=2) == ("hold", ["new_account_link"])
    assert levels("read https://example.org/a", account_age_hours=30) == ("ok", [])
    three = " ".join(f"https://example.org/{n}" for n in range(3))
    four = three + " https://example.org/9"
    assert levels(three) == ("warn", ["many_links"]) and levels(four) == ("hold", ["many_links"])
    assert levels("no links here at all, only words", account_age_hours=1) == ("ok", [])


def test_every_rule_has_a_name_that_the_interface_can_show():
    produced = {flag for text in ["I will kill you", "vermin", "a@b.co", "a st", "paypal.me", "https://bit.ly/x", "stupid", "miracle cure"]
                for flag in screen(text).flags}
    assert produced <= set(RULE_IDS)
    assert set(RULE_IDS) >= {"threat", "dehumanizing", "personal_details", "fundraising", "many_links", "new_account_link", "shouting", "repetition"}
    assert screening.Screen().level == "ok"


def test_long_ordinary_posts_are_not_called_repetitive():
    text = " ".join(f"Paragraph {n} explains how the clinic and the school and the village share the water supply." for n in range(30))
    assert levels(text) == ("ok", [])
    assert levels("Buy now! " * 5)[1] == ["repetition"] and levels(("Clean water programmes need steady funding. " * 6))[1] == ["repetition"]
