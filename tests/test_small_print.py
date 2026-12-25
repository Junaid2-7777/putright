"""The small print of the benchmarks, counted again from the files in evidence/."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import small_print as small  # noqa: E402


def test_the_small_print_is_what_the_files_say():
    """These numbers stand in docs/benchmarks.md. Whoever changes a file in evidence/ has to change the sentence too."""
    assert small.wrong_from_the_start() == {"answers": 19, "noticed": 1, "taken for right": 12, "left open": 6, "borderline labels": 12}
    assert small.letters() == {
        "all": {"letters": 42, "untrue": 3, "misleading": 20, "fit unchanged": 13},
        "that change an answer": {"letters": 25, "untrue": 2, "misleading": 17, "fit unchanged": 4}, "wrong verdicts": 11,
    }  # fmt: skip
    assert small.two_outcomes() == {"outcomes": 28, "right": 26, "with two allowed": 9, "right by the second one": 3}
    assert small.releases_that_did_more() == {"releases": 5, "broken": 127, "repaired": 8}
    assert small.not_independent() == {"answers": 13, "share a thread": 7, "in a thread that was read": 2}
    assert small.warned() == {"broken": 462, "lose such a name": 291, "lose only such names": 186, "given before 0.1 came out": 407}
    assert small.ages() == {"answers": 280, "overtaken": 68, "median age in months": 42, "under a year old": 3, "all answers under a year old": 69}


def test_the_held_back_answers_add_up_to_the_number_we_quote():
    """203 of 249, once for the names that were known and once for the new ones."""
    count = small.new_names()
    assert count == {"only names seen before": 127, "only names seen before, repaired": 109, "with a new name": 122, "with a new name, repaired": 94}
    told = small.load("lookup-held-to-calls")["held_back_together"]
    assert (127 + 122, 109 + 94) == (told["answers"], told["repaired_by_lookup"])


def test_the_changes_of_the_pages_are_split_by_kind():
    changes = small.page_changes()
    assert {name: (x["changes"], x["with_a_number_replaced"], x["days"]) for name, x in changes.items()} == {"Docker": (29, 4, 28), "Cloudflare Workers": (38, 13, 34)}
