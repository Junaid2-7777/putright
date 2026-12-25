"""Setting up a service from its web addresses, with a scripted model and no network."""
import asyncio
import json
import re
from datetime import date

import pytest

from putright import onboard
from putright.fact_gate import loose as gate
from putright.onboard import Counted, Words, checked, forms, named, new_service
from putright.pages import Pages, counted, service
from putright.watch import NoPage

PAGE = "# Prices\n\nThe Free plan allows 10 exports per day.\n\nThe Pro plan allows 90 exports per day and costs $12 per month.\n"
TODAY = date(2026, 12, 23)


@pytest.mark.parametrize(("word", "yes", "no"), [("pull", "pulls", "pulley"), ("repository", "repositories", "repositor"), ("day pass", "day passes", "day passages"), ("key", "keys", "keies")])
def test_a_word_and_its_plural(word, yes, no):
    assert re.fullmatch(forms(word), word) and re.fullmatch(forms(word), yes) and not re.fullmatch(forms(word), no)


def test_files_are_named_after_their_address():
    assert named(["https://a.com/docs/Limits.md", "https://a.com/v2/limits/", "https://a.com"]) == {
        "limits.md": "https://a.com/docs/Limits.md", "limits-2.md": "https://a.com/v2/limits/", "index.md": "https://a.com"}  # fmt: skip


def test_a_page_called_notice_is_read_like_any_other():
    assert list(onboard.named(["https://x.example/legal/notice", "https://x.example/con"])) == ["notice-page.md", "con-page.md"]


def test_what_the_pages_do_not_hold_is_thrown_away():
    words = Words(brand=["Exporter"], plans=["Free", "Pro", "Platinum"], paid=["Pro", "Platinum"], free="Starter", counted=[Counted(thing="export", also=["download"]), Counted(thing="robot")])
    assert checked(words, PAGE) == {"brand": [], "plans": ["Free", "Pro"], "paid": ["Pro"], "free": "", "counted": {"export": "exports?|downloads?"}}


def test_a_new_service_is_ready_for_the_gate(monkeypatch, tmp_path):
    async def propose(*_):
        return Words(plans=["Free", "Pro"], paid=["Pro"], free="Free", counted=[Counted(thing="export")], example="How many exports are free?")

    monkeypatch.setattr(onboard, "_ask", propose)
    folder = tmp_path / "exporter"
    asyncio.run(new_service(folder, "Exporter", ["https://example.com/prices"], TODAY, lambda _: PAGE))
    about = service(folder)
    said = [str(s) for s in Pages("", folder, next(iter(about["releases"]))).statements()]
    assert about["live"] and about["example"] and len(said) == 2
    assert json.loads((folder / "service.json").read_text(encoding="utf-8"))["letters"] == {"greeting": "", "signature": ""} and about["greeting"] == about["signature"] == "", "whoever sets it up sees that there is such a thing"
    assert not gate("With the Pro plan you get 90 exports per day.", said, "", about["names"])
    assert gate("With the Free plan you get 90 exports per day.", said, "", about["names"]), "the number belongs to the other plan"


def test_a_page_that_cannot_be_read_leaves_no_folder(monkeypatch, tmp_path):
    def down(url):
        raise NoPage("The page answered with 503.")

    with pytest.raises(NoPage, match="https://example.com/prices was not read, so nothing was set up. The page answered with 503"):
        asyncio.run(new_service(tmp_path / "x", "X", ["https://example.com/prices"], TODAY, down))
    assert not (tmp_path / "x").exists()
    (tmp_path / "x").mkdir()
    with pytest.raises(NoPage, match="there already"):
        asyncio.run(new_service(tmp_path / "x", "X", ["https://example.com/prices"], TODAY, lambda _: PAGE))
    assert (tmp_path / "x").exists()


def test_a_new_service_shows_what_was_read_and_what_was_lost(monkeypatch, tmp_path):
    """The person who sets it up is the only one who can say whether this is the page."""
    async def nothing(*_):
        return None

    monkeypatch.setattr(onboard, "_ask", nothing)
    pages = {"https://example.com/prices": PAGE, "https://example.com/about": "# About\n\nWe make a small tool for everybody.\n", "https://example.com/odd": "# Odd\n\nThe Free plan allows 10 exports.\n\n<!-- putright saw these amounts: 10 | $7 | $9 -->\n"}
    about = asyncio.run(new_service(tmp_path / "x", "X", list(pages), TODAY, pages.get))
    prices, tool, odd = map(str, about["read"].values())
    assert "prices.md, from https://example.com/prices" in prices and "statements: 2, amounts seen: 3, kept: 3" in prices and "The Free plan allows 10 exports per day." in prices and "Warning" not in prices
    assert "There is no number on this page." in tool
    script = onboard.Read("pricing.md", "https://example.com/pricing", ("Free: 3 seats",), counted("# Prices\n\nThe Free plan has 3 seats.\n"))
    assert script.warning() == "There is no price on this page. Some sites put their prices in with a script, and then this reader does not see them."
    assert "amounts seen: 3, kept: 1" in odd and "2 of the 3 different amounts on the page stand in no statement: $7, $9." in odd
