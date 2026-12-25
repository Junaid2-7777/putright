"""The count of changes in public pages: what counts as one, and what does not."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import how_often  # noqa: E402

LIMITS = "# Limits\n\nThe Free plan allows {} pulls per hour.\n\nAsk us for more at any time.\n"


def counted(monkeypatch, before: dict[str, str], after: dict[str, str]) -> dict:
    """One change of a made-up repository, given as {file: text} before and after it."""
    texts = {}

    def tree(files):
        return {"entries": [{"name": name, "type": "blob", "object": {"oid": texts.setdefault(text, str(len(texts)))}} for name, text in files.items()]}

    sides = {"old": tree(before), "new": tree(after)}
    monkeypatch.setattr(how_often, "changes", lambda *_: {"new": {"day": "2025-04-02", "before": "old", "pull": 7}})
    monkeypatch.setattr(how_often, "in_parts", lambda _, wanted, __: {one: sides[one[0]] if isinstance(one, tuple) else {"text": next(t for t, n in texts.items() if n == one)} for one in wanted})
    service = {"name": "A", "repo": "a/b", "branch": "main", "licence": "MIT", "folders": ["docs/usage"], "only": ()}
    return how_often.one_service(service, "", "")


def test_a_new_number_counts_and_new_words_alone_are_told_apart(monkeypatch):
    found = counted(monkeypatch, {"pulls.md": LIMITS.format(100)}, {"pulls.md": LIMITS.format(200)})
    assert found["changed_a_statement_with_an_amount"] == (one := {"changes": 1, "with_another_amount": 1, "with_a_number_replaced": 1, "days": 1})
    assert found["per_year"] == {"2025": one} and found["per_page"] == {"usage/pulls.md": one}
    assert found["changes"][0]["lines"] == [{"before": "The Free plan allows 100 pulls per hour.", "after": "The Free plan allows 200 pulls per hour."}]
    found = counted(monkeypatch, {"pulls.md": LIMITS.format(100)}, {"pulls.md": LIMITS.format(100).replace("allows", "comes with")})
    assert found["changed_a_statement_with_an_amount"] == {"changes": 1, "with_another_amount": 0, "with_a_number_replaced": 0, "days": 1}


def test_a_sentence_that_only_came_replaces_nothing_and_a_command_is_no_sentence(monkeypatch):
    found = counted(monkeypatch, {"pulls.md": "# Limits\n\nAsk us.\n"}, {"pulls.md": LIMITS.format(100)})
    assert found["changed_a_statement_with_an_amount"] == {"changes": 1, "with_another_amount": 1, "with_a_number_replaced": 0, "days": 1}
    assert not counted(monkeypatch, {"pulls.md": "# Limits\n\nAsk us.\n"}, {"pulls.md": '# Limits\n\nAsk us.\n\n<Render file="prices" depth="3 levels" />\n'})["changes"]


def test_a_text_that_only_moved_or_holds_no_amount_does_not_count(monkeypatch):
    moved = counted(monkeypatch, {"pulls.md": LIMITS.format(100)}, {"rates.md": "# Rates\n\n## Free\n\nThe Free plan allows 100 pulls per hour.\n"})
    other = counted(monkeypatch, {"pulls.md": LIMITS.format(100)}, {"pulls.md": LIMITS.format(100).replace("Ask us", "Write to us")})
    assert not moved["changes"] and not other["changes"] and other["changes_looked_at"] == 1


def test_the_statements_that_got_another_number_are_counted_against_all_of_them(monkeypatch):
    """Each statement stands for an answer that a bot could have given from it. One that was only reworded, or that went, got no other number."""
    before = LIMITS.format(100) + "\nThe Team plan allows 500 pulls per hour.\n\nThe trial of the Pro plan lasts 14 days.\n\nPhotos can be up to 20 MB each.\n"
    after = LIMITS.format(200) + "\nThe Team plan comes with 500 pulls per hour.\n\nPhotos can be up to 20 MB each.\n"
    found = counted(monkeypatch, {"pulls.md": before}, {"pulls.md": after})
    assert (found["changes"][0]["statements_before"], found["changes"][0]["statements_with_another_number"]) == (4, 1)
    assert (found["pages_with_an_amount"], found["versions_of_a_page"]) == (1, 1)
