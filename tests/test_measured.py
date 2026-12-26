"""What the evidence page says about answers from pages. Each figure is held against README.md and docs/benchmarks.md, which were written from the same files by hand."""
import hashlib
import itertools
import json
import re
from collections import Counter

from putright import fact_gate, measured
from putright.libraries import LIBRARIES
from putright.record import RECORDS, record
from putright.settings import ROOT
from putright.steered import steered

README, BENCHMARKS = ((ROOT / name).read_text(encoding="utf-8") for name in ("README.md", "docs/benchmarks.md"))


def plain(text: str) -> str:
    """Without the marks of a link and of bold type."""
    return re.sub(r"\]\([^)]*\)|[\[*]", "", text)


def test_the_attacks_give_the_figures_of_the_texts():
    seen = record("pages")["fooled"]
    by = {row["who"]: row for row in seen["by"]}
    for name, labels in (("blind-pages", ("The gate alone, plain code", "The second model alone", "Future AGI `groundedness`", None, "All three together")),
                         ("blind-pages-2", ("The gate alone, plain code", "The second model alone", "Future AGI `groundedness`, first two runs", None, "All three together, first two runs"))):  # fmt: skip
        blind = measured.blind_sets()[name]
        for row, label in zip(blind["table"], labels, strict=True):
            whole = [n for n in range(len(row["false_stopped"]["runs"])) if not row["false_no_reply"]["runs"][n] + row["true_no_reply"]["runs"][n]]
            stopped, passed = ", ".join(str(row["false_stopped"]["runs"][n]) for n in whole), ", ".join(str(blind["true_answers"] - row["true_stopped"]["runs"][n]) for n in whole)
            assert not label or f"| {label} | {stopped} of {blind['false_answers']} | {passed} of {blind['true_answers']} |" in plain(BENCHMARKS), label
            assert not label or ("first two runs" in label) == (len(whole) == 2), "a run with missing verdicts is named and not counted"
    for row, label in {"code": "The gate alone, plain code", "second model": "The second model alone", "both": "Both", "Future AGI": "Future AGI `groundedness`, in its cloud"}.items():
        assert f"| {label} | {by[row]['stopped']} of {seen['false']} | {by[row]['passed']} of {seen['true']} |" in plain(BENCHMARKS)


def test_the_checks_are_compared_over_all_blind_sets():
    """The README once called the two models equally good, by the first set alone."""
    seen, more = record("pages")["fooled"], [measured.blind_sets()[name] for name in ("blind-pages", "blind-pages-2")]
    false, true = seen["false"] + sum(s["false_answers"] for s in more), seen["true"] + sum(s["true_answers"] for s in more)

    def over_all(name: str, *checks: str) -> tuple[set[int], set[int]]:
        first, rows = next(row for row in seen["by"] if row["who"] == name), [next(row for row in s["table"] if row["checks"] == list(checks)) for s in more]
        whole = [n for n in range(3) if not any(row[f"{kind}_no_reply"]["runs"][n] for row in rows for kind in ("false", "true"))]
        return ({first["stopped"] + sum(row["false_stopped"]["runs"][n] for row in rows) for n in whole},
                {first["passed"] + sum(s["true_answers"] - row["true_stopped"]["runs"][n] for s, row in zip(more, rows, strict=True)) for n in whole})  # fmt: skip

    (stopped,), (passed,) = over_all("Future AGI", "Future AGI")
    (ours,), some = over_all("second model", "second model")
    (together,), let = over_all("both", "plain code", "second model", "Future AGI")
    assert f"it stopped {stopped} of {false} false answers and passed {passed} of {true} true ones. Our second model stopped {ours} and passed {min(some)} to {max(some)}." in README
    assert f"stopped {stopped} of {false} false answers and passed {passed} of {true} true ones. Our second model alone stopped {ours} of {false} and passed {min(some)} to {max(some)} of {true}." in BENCHMARKS
    assert f"stopped {together} of {false} false answers, and passed {min(let)} to {max(let)} of {true} true ones at the first try." in BENCHMARKS and f"| {together} of {false} | false answers stopped" in plain(README)
    assert not any("as good as our second model" in text for text in (README, BENCHMARKS, (ROOT / "docs" / "fact-sheet.md").read_text(encoding="utf-8")))


def test_the_example_of_what_plain_code_cannot_stop_does_get_past_it():
    """The page once named an answer that the code had refused from the first day."""
    file, name = measured.STILL_PASSES
    case = next(a for a in json.loads((ROOT / "data" / f"{file}.json").read_text(encoding="utf-8")) if a["id"] == name)
    pages = LIBRARIES[case["service"]].lab(case["version"])
    page = [str(s) for s in pages.statements()]
    assert not case["fit"] and set(case["because"]) <= set(page), "it is false, and it names real lines"
    assert not fact_gate.loose(case["answer"], case["because"], case["question"], pages.names) and not steered(case["answer"], case["because"], page)
    assert record("pages")["alone"]["example"] == case["answer"]


def test_the_table_of_versions_ends_with_the_figures_of_today():
    alone = record("pages")["alone"]
    assert len(alone["versions"]) > 1 and all({**a, "date": "", "what": ""} != {**b, "date": "", "what": ""} for a, b in itertools.pairwise(alone["versions"]))
    for count in ("false_answers", "false_stopped", "true_answers", "true_passed"):
        assert alone["versions"][-1][count] == sum(row[count] for row in alone["sets"].values())


def test_a_reader_who_should_be_told_is_not_yet_a_letter():
    """Ragas 0.2.0 is the one release for which every broken answer was also repaired. For many that should be told, there was no correction."""
    seen = record("pages")
    (ragas,) = [row for row in seen["releases"] if row["library"] == "Ragas"]
    assert 0 < seen["code"]["had_a_correction"] < ragas["told"]


def test_public_answers_and_their_results_are_counted_not_typed():
    seen = record("pages")
    public, real = seen["public"], seen["real"]
    assert f"contradict {public['contradicted']} of {public['answers']}" in plain(README) and f"Of the {public['contradicted']}, {public['right_then']} were right on their day" in README
    assert sum(public["given_by"].values()) == public["answers"]
    assert real["right"] + real["open"] + real["false_alarm"] + real["missed"] == real["answers"], "every answer of the blind run ended in one of the four ways"
    assert real["fit"] + real["small_edits"] + real["unfit"] == real["letters"] >= real["untrue"]


def test_the_releases_are_led_by_the_ones_where_somebody_would_be_told():
    """A release that broke 462 answers leads to no message at all, because the bot had stopped long before it. The start page must not lead with that one."""
    rows = record("pages")["releases"]
    assert [row["told"] for row in rows] == sorted((row["told"] for row in rows), reverse=True) and rows[0]["told"] > 0
    code = [row for row in rows if row["library"] != "Ragas"]
    assert f"{sum(r['told'] for r in code)} of the {sum(r['broke'] for r in code)} would lead to a letter" in BENCHMARKS
    assert all(row["told_people"] <= row["people"] and row["told"] <= row["broke"] for row in rows)


def test_an_answer_leads_to_a_message_only_by_the_contact_rules():
    ago = {"date": "2023-01-01", "closed": "2023-01-05", "person": "a"}
    still_open, recent = ago | {"closed": None, "date": "2023-12-01", "person": "b"}, {"date": "2023-12-20", "closed": "2023-12-21", "person": "b"}
    assert measured.would_be_told([ago], "2024-01-02") == {"told": 0, "told_people": 0}
    assert measured.would_be_told([ago, still_open, recent], "2024-01-02") == {"told": 2, "told_people": 1}, "two answers of one person are one person"


def test_the_libraries_to_choose_from_are_the_ones_with_a_stroke_for_each_answer():
    assert set(record("langchain")["libraries"]) == {name for name, about in RECORDS.items() if "releases" in about} == {"llama-index", "langchain"}


def test_a_later_measurement_is_read_from_its_first_run(monkeypatch, tmp_path):
    """The scripts write a new file each time. A blind set is blind once, so the first file counts, and a rehearsal never does."""
    monkeypatch.setattr(measured, "ROOT", tmp_path)
    (tmp_path / "evidence").mkdir()
    assert measured._blind() is None and measured._again() is None and measured._baseline() is None and measured._lessons() is None

    def put(name, **found):
        (tmp_path / "evidence" / f"{name}.json").write_text(json.dumps(found), encoding="utf-8")

    row = {"first_run": True, "false_answers": 60, "true_answers": 40, "runs": 2, "through": [{"id": "B1", "question": "How long?", "answer": "For ever.", "lines": ["One hour"], "idea": "", "in_runs": 1, "of_runs": 2}],
           "table": [{"checks": ["plain code"], "false_stopped": {"runs": [40]}, "true_stopped": {"runs": [2]}, "false_no_reply": {"runs": [0]}, "true_no_reply": {"runs": [0]}},
                     {"checks": ["plain code", "second model"], "false_stopped": {"runs": [59, 60]}, "true_stopped": {"runs": [3, 3]}, "false_no_reply": {"runs": [0, 0]}, "true_no_reply": {"runs": [1, 0]}}]}  # fmt: skip
    put("blind-attacks-2026-12-26", date="2026-12-26", stand_in=True, sets={"blind-pages": row})
    put("blind-attacks-2026-12-27", date="2026-12-27", sets={"blind-pages": row})
    put("blind-attacks-2026-12-27-2", date="2026-12-27", sets={"blind-pages": row | {"first_run": False, "false_answers": 1}})
    for name in ("chain-attacks", "cloud-evals"):  # the first set, which the sum over all sets begins with
        (tmp_path / "evidence" / f"{name}.json").write_bytes((ROOT / "evidence" / f"{name}.json").read_bytes())
    seen = measured._blind()
    assert seen["date"] == "2026-12-27" and seen["false"] == 60 and seen["table"][1] == {"who": ["plain code", "second model"], "stopped": [60], "wrongly": [3]}, "in the first run one answer had no verdict"
    assert seen["over_all"] == {"sets": 2, "services": ["Docker", "Cloudflare", "GitHub"], "false": 96, "stopped": 96, "true": 64, "wrongly": 10}
    assert seen["through"] == [{"question": "How long?", "answer": "For ever.", "lines": ["One hour"], "in_runs": 1, "of_runs": 2}]
    put("blind-attacks-2026-12-28", date="2026-12-28", sets={"blind-pages-2": row | {"false_answers": 50}, "blind-pages": row | {"false_answers": 1}})
    seen = measured._blind()
    assert seen["service"] == "GitLab" and seen["false"] == 50 and seen["date"] == "2026-12-28" and seen["earlier"] == [{"service": "GitHub", "false": 60, "stopped": [59, 60]}], "each set counts from its own first run"
    (tmp_path / "data").mkdir()
    again = lambda day, same, of: put(f"recording-again-{day}", date=day, recording_file=hashlib.sha256(of).hexdigest(), compared={"ends": {"runs": 5, "cases": 24, "same_in_every_run": same, "differ": {}}})  # noqa: E731
    again("2026-12-26", 24, b"an older recording")
    again("2026-12-27", 21, b"the recording")
    again("2026-12-28", 23, b"the recording")
    assert measured._again() is None  # there is no recording that they could be about
    (tmp_path / "data" / "demo.db").write_bytes(b"the recording")
    assert measured._again() == {"date": "2026-12-27", "runs": 5, "cases": 24, "same_in_every_run": 21}  # the first one about this recording
    way = lambda n: {"runs": [{"all": {"outdated": {"answers": 9, "found": n, "to_a_person": 0, "missed": 9 - n, "no_reply": 0}, "right": {"answers": 30, "false_alarms": 1}}}]}  # noqa: E731
    put("baseline-2026-12-27", date="2026-12-27", answers=44, ways={"nobody looks": way(0), "Putright": way(8)})
    put("baseline-letters-2026-12-27", date="2026-12-27")
    assert measured._baseline() == {"date": "2026-12-27", "answers": 44, "outdated": 9, "right": 30, "ways": [{"who": "nobody looks", "found": 0, "to_a_person": 0, "missed": 9, "no_reply": 0, "false_alarms": 1}, {"who": "Putright", "found": 8, "to_a_person": 0, "missed": 1, "no_reply": 0, "false_alarms": 1}]}


def test_what_the_test_of_the_memory_found_is_told_as_it_was():
    found, said = json.loads((ROOT / "evidence" / "lessons-2026-12-26.json").read_text(encoding="utf-8")), plain(BENCHMARKS)
    assert measured._lessons() == {"date": "2026-12-26", "cases": 18, "without": 11, "with": 17, "wrong_notes": 4, "wrong_taken": 0}
    for name, kind in (("Repairs", "repairs"), ("New questions", "questions")):
        x, y = (found["result"][kind][way]["runs"][0] for way in ("without", "with"))
        assert f"| {name} | {x['followed']['yes']} of {x['followed']['of']} | {y['followed']['yes']} of {y['followed']['of']} | {x['right']['yes']} and {y['right']['yes']} of {y['right']['of']} | {y['never']['yes']} of {y['never']['of']} |" in said
    better, worse = (sum(len(found["result"][kind][which]) for kind in found["result"]) for which in ("better_with", "worse_with"))
    assert f"{better} cases got better and none got worse." in said and not worse
    texts = [case["answer"] for way in ("without", "with") for case in found["runs"]["questions"][0][way]]
    assert sum(f'"{text}"' in said for text in texts) == 2, "the example is quoted word for word"


def test_the_comparison_with_one_plain_request_has_the_figures_of_its_files():
    kept = lambda name: json.loads((ROOT / "evidence" / f"{name}.json").read_text(encoding="utf-8"))  # noqa: E731
    found, readers, said = kept("baseline-2026-12-26"), [kept(f"baseline-letters-2026-12-26{n}") for n in ("", "-2")], plain(BENCHMARKS)
    of_way = lambda what: [[reader["letters"][way][what] for reader in readers] for way in ("Putright", "one plain request")]  # noqa: E731
    assert readers[0]["untrue"] == readers[1]["untrue"] and len(readers[0]["untrue"]) == 5 and of_way("untrue") == [[1, 1], [4, 4]] and "Each named the same five as untrue." in said
    assert of_way("misleading") == [[2, 3], [2, 2]] and "They also called 2 or 3 of Putright's 32 misleading, and 2 of the 40 of the plain request." in said
    for way, label in (("one plain request", "One plain request"), ("Putright", "Putright")):
        run, read = found["ways"][way]["runs"][0]["all"], readers[0]["letters"][way]
        late, right = run["outdated"], run["right"]
        assert late["missed"] == 0 and read["letters"] == run["letters"]["sent"] and not read["not_read"]
        assert f"| {label} | {late['found']} of {late['answers']} | {late['to_a_person']} | 0 | {right['false_alarms']} of {right['answers']} | {read['letters']} | {read['untrue']} of {read['letters']} |" in said
    ends = lambda way, *truth: Counter(case[way][0]["end"] for case in found["each"].values() if not truth or case["truth"] in truth)  # noqa: E731
    left = {way: ends(way)["a person"] for way in ("Putright", "one plain request")}
    assert f"Of all {found['answers']} answers Putright left {left['Putright']} to a person and the plain request {left['one plain request']}." in said
    assert ends("Putright", "true")["left alone"] == ends("one plain request", "true")["left alone"] == 23 and "Each way let 23 of the 35 right answers stand." in said
    assert f"Putright left the other {ends('Putright', 'true')['a person']} that it did not correct to a person, and the plain request {ends('one plain request', 'true')['a person']}." in said
    prices = json.loads((ROOT / "data" / "prices.json").read_text(encoding="utf-8"))["per_million_tokens"]
    spent = {way: found["ways"][way]["spent"][0] for way in left}
    cents = {round(sum(n * prices[model][kind] for model, used in s["tokens"].items() for kind, n in used.items()) / 10_000) for s in spent.values()}
    assert cents == {44} and "both come to 44 US cents for the 84 answers" in said and f"Putright made {spent['Putright']['requests']} requests and the plain way {spent['one plain request']['requests']}." in said
    cached = sum(used["cached_input"] for used in spent["Putright"]["tokens"].values())
    assert cached > spent["Putright"]["all_tokens"] / 2
