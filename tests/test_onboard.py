"""Setting up a service from its web addresses, with a scripted model and no network."""
import asyncio
import re
from datetime import date

import pytest

from putright import onboard
from putright.fact_gate import loose as gate
from putright.onboard import Counted, Words, checked, forms, named, new_service
from putright.pages import Pages, service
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
    assert not gate("With the Pro plan you get 90 exports per day.", said, "", about["names"])
    assert gate("With the Free plan you get 90 exports per day.", said, "", about["names"]), "the number belongs to the other plan"


def test_a_page_that_cannot_be_read_leaves_no_folder(monkeypatch, tmp_path):
    def down(url):
        raise NoPage("The page answered with 503.")

    with pytest.raises(NoPage, match="503"):
        asyncio.run(new_service(tmp_path / "x", "X", ["https://example.com/prices"], TODAY, down))
    assert not (tmp_path / "x").exists()
    (tmp_path / "x").mkdir()
    with pytest.raises(NoPage, match="there already"):
        asyncio.run(new_service(tmp_path / "x", "X", ["https://example.com/prices"], TODAY, lambda _: PAGE))
    assert (tmp_path / "x").exists()
