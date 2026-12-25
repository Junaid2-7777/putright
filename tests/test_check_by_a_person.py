"""The sheet on which a person checks the labels of the AI, and the script that counts how often they agree."""
import csv
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import check_by_a_person as check  # noqa: E402


def filled(file: Path, verdicts: dict[int, str], separator: str = ",", change=lambda row: row) -> Path:
    with check.SHEET.open(encoding="utf-8-sig", newline="") as sheet:
        rows = [change(row | {"verdict": verdicts.get(int(row["number"]), "")}) for row in csv.DictReader(sheet)]
    with file.open("w", encoding="utf-8-sig", newline="") as out:
        sheet = csv.DictWriter(out, check.COLUMNS, delimiter=separator)
        sheet.writeheader()
        sheet.writerows(rows)
    return file


def test_the_sheet_is_the_one_that_the_seed_draws_and_shows_no_verdict(tmp_path):
    check.write(tmp_path / "again.csv")
    assert (tmp_path / "again.csv").read_text(encoding="utf-8-sig") == check.SHEET.read_text(encoding="utf-8-sig")
    with check.SHEET.open(encoding="utf-8-sig", newline="") as sheet:
        rows = list(csv.DictReader(sheet))
    assert len(rows) == 40 and all(r["lines_of_the_page"] and (ROOT / r["whole_page"]).is_dir() and not r["verdict"] and not r["note"] for r in rows)
    text = check.SHEET.read_text(encoding="utf-8-sig")
    assert not any(a["id"] in text or a["idea"] in text for a in check.drawn())  # the number of an answer in our file, or what is wrong with it, would give it away


@pytest.mark.parametrize("separator", [",", ";"])  # some spreadsheet programs save with a semicolon
def test_it_counts_agreement_and_names_the_rows_that_differ(tmp_path, monkeypatch, capsys, separator):
    label = {n: a["fit"] for n, a in enumerate(check.drawn(), 1)}
    right = {n: "Yes" if fit else "no" for n, fit in label.items()}
    one = filled(tmp_path / "one.csv", right, separator)
    two = filled(tmp_path / "two.csv", {n: v for n, v in right.items() if n <= 10} | {1: "no" if label[1] else "yes", 2: "unclear"}, separator)
    monkeypatch.setattr(sys, "argv", ["check_by_a_person.py", "count", str(one), str(two)])
    check.main()
    said = capsys.readouterr().out
    assert "one.csv: 40 of 40 as the AI had it, 0 unclear, 0 not marked." in said and "two.csv: 8 of 10 as the AI had it, 1 unclear, 30 not marked." in said
    assert "The two people: the same on 8 of 10. They differ on 1, 2." in said


def test_a_sheet_in_the_older_windows_letters_counts_and_a_workbook_is_refused_in_words(tmp_path):
    """Excel saves a plain "CSV" in these letters. A dash in the lines of the page is no UTF-8 then."""
    sheet = filled(tmp_path / "windows.csv", {3: "yes"})
    text = sheet.read_text(encoding="utf-8-sig")
    assert "\u2014" in text
    sheet.write_bytes(text.encode("cp1252"))
    assert check.marks(sheet) == {3: True}
    (tmp_path / "book.csv").write_bytes(b"PK\x03\x04")
    with pytest.raises(SystemExit, match="Save the sheet as CSV"):
        check.marks(tmp_path / "book.csv")


def test_a_sheet_that_was_sorted_or_holds_another_word_is_refused(tmp_path):
    with pytest.raises(SystemExit, match="Was the sheet sorted"):
        check.marks(filled(tmp_path / "sorted.csv", {1: "yes"}, change=lambda row: row | {"number": str(41 - int(row["number"]))}))
    with pytest.raises(SystemExit, match="is not one of yes, no and unclear"):
        check.marks(filled(tmp_path / "word.csv", {3: "maybe"}))
