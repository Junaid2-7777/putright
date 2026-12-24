"""What the evidence page says about answers from pages. Each figure is held against the README, which was written from the same files by hand."""
import re

from putright import measured
from putright.record import RECORDS, record
from putright.settings import ROOT

README = (ROOT / "README.md").read_text(encoding="utf-8")


def fact(name: str) -> str:
    """One line of the fact sheet at the end of the README."""
    return re.search(rf"^ *{name}: (.+?)(?: +#|$)", README, re.M)[1]


def test_the_attacks_give_the_figures_of_the_readme():
    seen = record("pages")["fooled"]
    by = {row["who"]: row for row in seen["by"]}
    assert fact("false_answers_stopped") == f"{by['both']['stopped']} of {seen['false']}"
    for row, label in {"code": "The gate alone, plain code", "second model": "The second model alone", "Future AGI": "Future AGI `groundedness`, in its cloud"}.items():
        assert f"| {label} | {by[row]['stopped']} of {seen['false']} | {by[row]['passed']} of {seen['true']} |" in README


def test_public_answers_and_their_results_are_counted_not_typed():
    seen = record("pages")
    public, real = seen["public"], seen["real"]
    assert fact("public_answers_the_page_contradicts").startswith(f"{public['contradicted']} of {public['answers']}, {public['right_then']} of them right")
    assert sum(public["given_by"].values()) == public["answers"]
    assert real["right"] + real["open"] + real["false_alarm"] + real["missed"] == real["answers"], "every answer of the blind run ended in one of the four ways"
    assert real["fit"] + real["small_edits"] + real["unfit"] == real["letters"] >= real["untrue"]


def test_the_releases_are_led_by_the_ones_where_somebody_would_be_told():
    """A release that broke 462 answers leads to no message at all, because the bot had stopped long before it. The start page must not lead with that one."""
    rows = record("pages")["releases"]
    assert [row["told"] for row in rows] == sorted((row["told"] for row in rows), reverse=True) and rows[0]["told"] > 0
    code = [row for row in rows if row["library"] != "Ragas"]
    assert f"Of {sum(r['broke'] for r in code)} broken answers about LlamaIndex and LangChain, {sum(r['told'] for r in code)} would lead to one" in README
    assert all(row["told_people"] <= row["people"] and row["told"] <= row["broke"] for row in rows)


def test_an_answer_leads_to_a_message_only_by_the_contact_rules():
    ago = {"date": "2023-01-01", "closed": "2023-01-05", "person": "a"}
    still_open, recent = ago | {"closed": None, "date": "2023-12-01", "person": "b"}, {"date": "2023-12-20", "closed": "2023-12-21", "person": "b"}
    assert measured.would_be_told([ago], "2024-01-02") == {"told": 0, "told_people": 0}
    assert measured.would_be_told([ago, still_open, recent], "2024-01-02") == {"told": 2, "told_people": 1}, "two answers of one person are one person"


def test_the_libraries_to_choose_from_are_the_ones_with_a_stroke_for_each_answer():
    assert set(record("langchain")["libraries"]) == {name for name, about in RECORDS.items() if "releases" in about} == {"llama-index", "langchain"}
