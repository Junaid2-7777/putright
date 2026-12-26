"""Pages of settings: a name, a default, a sentence. What an old answer says of a setting is held against the row of that name, and not against any row with such a number.
The service here is made up, and so is every sentence of its pages."""
import asyncio

import pytest
from test_facts import YES, script
from test_then_and_now import KILN, correct, lines, quote, store

from putright import facts, letters, then_and_now

HEAD = "# Settings\n\n| Variable | Default | Description |\n| --- | --- | --- |\n"
THEN = f"""{HEAD}| KILN_WORKER_AMOUNT | 1 | Number of workers. The recommended value is (2 x CPU cores) + 1. |
| KILN_POOL_SIZE | 30 | Connections to the store of glazes. |
| KILN_MAX_BAKE_TIME | 1200 | Longest time of one firing, in seconds. |
| KILN_IDLE_TIME | 3600 | Seconds until a cold kiln sleeps. |
| KILN_RUN_TIMEOUT | 900 | Seconds until a run of the new oven stops. |
| KILN_HOT_PLATES | 2 | Plates that stay hot over night. |
"""
TODAY = f"""{HEAD}| KILN_WORKER_AMOUNT | 1 | Number of workers. With wood, one worker is enough. For gas kilns, use (2 x CPU cores) + 1. |
| KILN_POOL_SIZE | 30 | Connections to the store of glazes. A test checks each one before it is used. |
| KILN_MAX_BAKE_TIME | 3600 | Longest time of one firing, in seconds. |
| KILN_IDLE_TIME | 3600 | Seconds until a cold kiln sleeps. Studios on Pro may set more. |
| KILN_STOP_AFTER | 7200 | Seconds until a run of the new oven stops. Replaces the former KILN_RUN_TIMEOUT, which is no longer read. |
"""
FORMULA = "Set `KILN_WORKER_AMOUNT` to (2 x CPU cores) + 1"
POOL = "Raise `KILN_POOL_SIZE` (default 30 connections) if the store is slow"
BAKE = "The default of `KILN_MAX_BAKE_TIME` is 1200 seconds"
OVEN = "Set `KILN_RUN_TIMEOUT` to a higher number"


def row(name):
    return f"Variable: {name}"


@pytest.fixture
def settings(tmp_path):
    return store(tmp_path, d2026_3_1=THEN, d2026_12_1=TODAY)


def now_and_then(pages):
    return then_and_now.ever_before(pages[-1]), then_and_now.lines_of(pages[-1])


def test_the_name_of_a_setting_is_quoted_letter_by_letter():
    """The letter spelled it KILNPOOLSIZE, because "_" also marks words as italic. Nobody can set that."""
    said = "Raise **KILN_POOL_SIZE** if the store is _really_ slow."
    assert letters.in_pieces([said], f"Hello. {said} Bye.") == "Raise KILN_POOL_SIZE if the store is really slow."


@pytest.mark.parametrize(("passage", "is_out"), [
    (POOL, False),  # the row has another sentence now, and the default stands
    ("`KILN_IDLE_TIME` defaults to 60 minutes", False),  # the page says 3600 and means seconds
    (BAKE, True),
    ("Leave `KILN_MAX_BAKE_TIME` alone (default 20 minutes)", True),
    (FORMULA, True),  # it holds for gas kilns only
    ("For gas kilns, set `KILN_WORKER_AMOUNT` to (2 x CPU cores) + 1", False),
    (OVEN, True),
    ("Set `KILN_HOT_PLATES` to a higher number", True),
    ("Set `KILN_POOL_SIZE` to a higher number", False),
])  # fmt: skip
def test_a_setting_is_judged_by_its_own_row(settings, passage, is_out):
    older, today = now_and_then(settings)
    gone = [x for x in older if x not in today]
    assert bool(then_and_now.out_of_date([passage], gone, today, "", KILN, older)) is is_out


@pytest.mark.parametrize(("told", "page", "same"), [
    ("60 minutes", "1 hour", True), ("20 min", "1200", True), ("60s", "60000", True), ("5000 ms", "5000", True), ("10 MB", "10485760", True), ("5 GB", "5000 MB", True), ("30 connections", "30", True),
    ("10 MB", "10 GB", False), ("5", "5000", False), ("20 minutes", "20 hours", False), ("1200s", "3600", False), ("30 seconds", "30 MB", False),
])  # fmt: skip
def test_two_defaults_are_the_same_in_whatever_unit(told, page, same):
    assert bool(then_and_now.other_defaults(f"KILN_X (default {told})", [f"Variable: KILN_X. Default: {page}."])) is not same


def test_the_older_default_is_given_in_the_unit_of_today():
    older = [f"Variable: KILN_X. Default: {x}." for x in ("20 minutes", "1200", "900")]
    assert then_and_now.defaults_changed("KILN_X (default 1200s)", older, ["Variable: KILN_X. Default: 3600."]) == [("KILN_X", "1200", "3600")]


def test_a_default_belongs_to_the_setting_of_its_own_paragraph():
    row_of = ["Variable: KILN_X. Default: 7."]
    assert then_and_now.other_defaults("Set KILN_X. It counts pots. The default is 5.", row_of) and not then_and_now.other_defaults("Set KILN_X.\n\nThe oven has a default of 5 shelves.", row_of)


def test_the_name_may_stand_in_the_heading(tmp_path):
    """The older page had a heading for each setting, and the name was in no line below it."""
    older, today = store(tmp_path, d2026_3_1="# Settings\n\n## KILN_MAX_BAKE_TIME\n\nDefault value: 1200. Longest time of one firing.\n", d2026_12_1=TODAY)
    changed = then_and_now.defaults_changed(BAKE, then_and_now.ever_before(today), then_and_now.lines_of(today))
    assert changed == [("KILN_MAX_BAKE_TIME", "1200", "3600")] and then_and_now.rows_that_gave(changed, today)[0]["text"].startswith("Default value: 1200")


def test_only_the_passage_about_the_changed_setting_is_quoted(monkeypatch, settings):
    """A default that still stands was quoted as out of date, because another cell of its row had changed."""
    new = "The default of KILN_MAX_BAKE_TIME is 3600 now. KILN_POOL_SIZE still has 30."
    said = correct(monkeypatch, settings, POOL, BAKE, answer=new, cites=(row("KILN_MAX_BAKE"), row("KILN_POOL")), body=f"{POOL}. {BAKE}.", stood=(row("KILN_POOL"), row("KILN_MAX_BAKE")))
    assert quote(said["message"]) == f"{BAKE.replace('`', '')}." and "The page said 30" not in said["message"]
    assert "What changed: The page gave 1200 as the default of KILN_MAX_BAKE_TIME. It now gives 3600." in said["message"]


def test_code_writes_what_became_of_a_default(settings):
    older, today = now_and_then(settings)
    changed = then_and_now.defaults_changed(f"{POOL}. {BAKE}.", older, today)
    assert changed == [("KILN_MAX_BAKE_TIME", "1200", "3600")]
    assert then_and_now.by_default(changed) == "The page gave 1200 as the default of KILN_MAX_BAKE_TIME. It now gives 3600."
    assert then_and_now.by_default([]) == ""
    case = facts.Asked("How long?", settings[1], old=f"{POOL}. {BAKE}.", old_lines=lines(settings[0], row("KILN_MAX_BAKE")), before=settings[0])
    said = facts.Stated(answer="The default of KILN_MAX_BAKE_TIME is 3600 now.", because=[2], changed="Something else.")
    assert facts.changed_by_code(case, said).startswith("The page gave 1200") and "gave" not in facts.changed_by_code(case, said.model_copy(update={"answer": "One hour."}))


def test_what_an_older_page_said_was_not_wrong_from_the_start(monkeypatch, tmp_path):
    """The answer was given before the first copy, by the pages of that time. The next letter called it "does not match the page", as if somebody had made it up."""
    pages = store(tmp_path, d2026_3_1=THEN, d2026_6_1=TODAY, d2026_12_1=TODAY.replace("3600 | Longest", "5400 | Longest"))
    new = "The default of KILN_MAX_BAKE_TIME is 5400 now."
    script(monkeypatch, ("search", {"words": "bake"}), ("stated", {"answer": new, "because": [2], "changed": "The page gives 5400 seconds, and the old answer 1200."}), marks=YES)
    check = {"lines": lines(pages[1], row("KILN_MAX_BAKE")), "standing": "already broken", "parts": []}
    asked = {"question": "How long can a firing take?", "body": f"{BAKE}.", "original_body": None, "answered": "2026-06-05"}
    said = asyncio.run(facts.correct(asked, check, check["lines"], pages[-1], "5 June 2026", "1 December 2026", before=pages[1]))
    assert "That is out of date" in said["message"] and "does not match" not in said["message"], said["message"]
    check["lines"] = lines(pages[-1], row("KILN_MAX_BAKE"))  # the same if the answer was first checked on the page of today, so that no line of it is gone
    said = asyncio.run(facts.correct(asked, check, [], pages[-1], "5 June 2026", "1 December 2026", before=pages[1]))
    assert "That is out of date" in said["message"] and "It now gives 5400." in said["message"], said["message"]


@pytest.mark.parametrize(("name", "line"), [("KILN_RUN_TIMEOUT", row("KILN_STOP_AFTER")), ("KILN_HOT_PLATES", "")])
def test_a_name_that_is_gone_is_found(settings, name, line):
    older, today = now_and_then(settings)
    ((found, says),) = then_and_now.dropped(f"Set `{name}` and `KILN_POOL_SIZE`, then restart.", older, today, KILN)
    assert found == name and (line in says if line else not says)
    assert not then_and_now.dropped("Set `KILN_NEVER_THERE` and KILN_STOP_AFTER.", older, today, KILN), "no page ever had the first, and the second replaces another"


@pytest.mark.parametrize(("today", "is_gone"), [("PRO. Price: $20.", False), ("The pro plan costs $20.", False), ("A pro will help you with the Hobby plan.", True)])
def test_a_plan_is_not_gone_because_it_is_written_in_other_letters(today, is_gone):
    """The letter said "The pages no longer name Pro", and the page had it in capitals."""
    assert bool(then_and_now.dropped("Take the Pro plan.", ["The Pro plan costs $20."], [today], KILN)) is is_gone


def test_a_letter_that_said_it_is_not_put_right_again(settings):
    """A letter is the answer that the next release is tested on. It named the setting as gone, and would have been called out of date for that name."""
    older, today = now_and_then(settings)
    said = "KILN_STOP_AFTER replaces KILN_RUN_TIMEOUT, which is no longer read. The pages no longer name KILN_POTS and KILN_HOT_PLATES."
    assert not then_and_now.dropped(said, older, today, KILN) and then_and_now.dropped(f"{said} Set KILN_HOT_PLATES to 3.", older, today, KILN)


@pytest.mark.parametrize(("says", "is_gone"), [
    ("KILN_OLD is deprecated.", True), ("KILN_OLD was removed in May.", True), ("KILN_OLD has been replaced by KILN_NEW.", True), ("KILN_NEW replaces KILN_OLD.", True),
    ("KILN_OLD replaces the former KILN_NEW.", False), ("KILN_OLD is deprecated but still read.", False), ("KILN_OLD sets how long removed pots are kept.", False),
    ("Replace KILN_OLD with a number of your own.", False), ("KILN_NEW was replaced by KILN_OLD.", False), ("Set KILN_OLD, since KILN_NEW is no longer read.", False),
])  # fmt: skip
def test_what_a_page_calls_replaced(says, is_gone):
    assert bool(then_and_now.dropped("Set KILN_OLD.", ["KILN_OLD: 5."], [says])) is is_gone


def test_the_new_answer_has_to_name_a_setting_that_nothing_reads(monkeypatch, settings):
    """The letter gave a new default and kept silent about the setting beside it, which the customer had been told to set and which nothing reads any more."""
    body = f"{BAKE}. {OVEN}. Your pots are safe, and nobody will touch any of them while you make up your mind."
    case = facts.Asked("How long can a run take?", settings[1], old=f"{BAKE}\n{OVEN}", old_lines=lines(settings[0], row("KILN_MAX_BAKE")), before=settings[0])
    bake, both = "The default of KILN_MAX_BAKE_TIME is 3600 now.", "The default of KILN_MAX_BAKE_TIME is 3600 now. KILN_STOP_AFTER replaces KILN_RUN_TIMEOUT, which is no longer read."
    asks = lambda text, *because: [x for x in facts.objections(case, facts.Stated(answer=text, because=list(because), changed=""))[0] if "names KILN_RUN_TIMEOUT" in x]  # noqa: E731
    assert asks(bake, 2) and asks(both, 2) and not asks(both, 2, 4), "the name has to be in the answer, and its line in the proof"
    told = lambda answer, *cites: correct(monkeypatch, settings, BAKE, answer=answer, cites=cites, body=body, stood=(row("KILN_MAX_BAKE"),))  # noqa: E731
    good = told(both, row("KILN_MAX_BAKE"), row("KILN_STOP"))
    assert good["status"] == "repaired" and "KILN_RUN_TIMEOUT" in quote(good["message"]) and both in good["message"]
    assert "> KILN_STOP_AFTER. … Replaces the former KILN_RUN_TIMEOUT, which is no longer read." in good["message"], "and the letter shows the line that says so"


def gate(settings, old, text, *because, still_true=False):
    case = facts.Asked("How do I set it up?", settings[1], old=old, old_lines=lines(settings[0], row("KILN_MAX_BAKE")), before=settings[0])
    return " ".join(facts.objections(case, facts.Stated(answer=text, because=list(because), changed="", still_true=still_true))[0])


def test_the_gate_lets_no_replaced_name_stand(settings):
    asks = "the old answer cannot stand as it was: the old answer names KILN_RUN_TIMEOUT"
    assert asks in gate(settings, f"{POOL}\n{OVEN}", f"{POOL}\n{OVEN}", 1, still_true=True) and "cannot stand" not in gate(settings, POOL, POOL, 1, still_true=True)


def test_the_new_answer_has_to_give_the_default_of_today(settings):
    asks = "gives 1200 seconds as the default of KILN_MAX_BAKE_TIME, and a page gives 3600 today"
    assert asks in gate(settings, BAKE, "KILN_IDLE_TIME counts the seconds until a cold kiln sleeps.", 3)
    assert asks in gate(settings, BAKE, "KILN_MAX_BAKE_TIME is the longest time of one firing.", 2) and asks not in gate(settings, BAKE, "The default of KILN_MAX_BAKE_TIME is 3600 now.", 2)


def test_the_new_answer_has_to_say_for_whom_a_rule_holds(settings):
    asks = 'only "for gas kilns" today. Say for whom it holds'
    assert asks in gate(settings, FORMULA, "The default of KILN_WORKER_AMOUNT is 1.", 0) and asks not in gate(settings, FORMULA, "For gas kilns, use (2 x CPU cores) + 1.", 0)


def test_without_that_name_a_person_gets_the_case(monkeypatch, settings):
    row_of = told_by(monkeypatch, settings, "The default of KILN_MAX_BAKE_TIME is 3600 now.", (row("KILN_MAX_BAKE"),), BAKE, body=f"{BAKE}. {OVEN}.")
    assert row_of["status"] == "needs a person" and "KILN_RUN_TIMEOUT" in row_of["reason"] and "no longer read" in row_of["reason"] and not row_of["message"]


def test_a_name_that_no_page_holds_any_more_is_named_by_code(monkeypatch, settings):
    """No statement can bear out that something is not there, so the agent cannot say it. The program has read every line."""
    new = "The default of KILN_MAX_BAKE_TIME is 3600 now."
    body = f"{BAKE}. Keep `KILN_HOT_PLATES` at 2."
    said = correct(monkeypatch, settings, BAKE, answer=new, cites=(row("KILN_MAX_BAKE"),), body=body, stood=(row("KILN_MAX_BAKE"),))
    assert f"{new} The pages no longer name KILN_HOT_PLATES." in said["message"], said["message"]


def test_a_letter_does_not_deny_the_new_default(monkeypatch, settings):
    """The page gives 3600 and no unit beside it, so the gate saw no figure in the new answer. The letter took the old one back and said that there is no other figure."""
    said = correct(monkeypatch, settings, BAKE, answer="The default of KILN_MAX_BAKE_TIME is 3600 now.", cites=(row("KILN_MAX_BAKE"),), stood=(row("KILN_MAX_BAKE"),))
    assert said["status"] == "repaired" and "no other figure" not in said["message"]


def test_a_name_that_is_missing_does_not_make_the_answer_out_of_date(monkeypatch, settings):
    """That no page names it any more does not prove that it is gone."""
    kept = "KILN_POOL_SIZE is the number of connections to the store of glazes."
    said = told_by(monkeypatch, settings, kept, (row("KILN_POOL"),), "Keep `KILN_HOT_PLATES` at 2.")
    assert "The page no longer says that" in said["message"] and f"{kept} The pages no longer name KILN_HOT_PLATES." in said["message"], said["message"]


@pytest.mark.parametrize(("line", "shown"), [
    ("Variable: KILN_WORKER_AMOUNT. Default: 1. Description: The number of workers. More need more wood.", "KILN_WORKER_AMOUNT: default 1. The number of workers. More need more wood."),
    ("Setting: Retries. Free: 3. Pro: 10.", "Retries: Free 3, Pro 10."),
    ("Plan: Free. Pulls per 6 hours: 200.", "Free. Pulls per 6 hours: 200."), ("Plan: Free. Pulls per hour: 40.", "Free. Pulls per hour: 40."),
    ("Plan: Free. … Shelves: 3. …", "Free. … Shelves: 3. …"), ("Variable: KILN_X. … It bakes pots.", "KILN_X. … It bakes pots."),
    ("Status: 429. Description: Too many requests.", "Status: 429. Description: Too many requests."),  # "429." alone would not say what it is
    ("Guests. Free: No. Pro: Yes.", "Guests. Free: No. Pro: Yes."), ("Hobby: For small studios.", "Hobby: For small studios."), ("Pro: $12 per month. …", "Pro: $12 per month. …"),
])  # fmt: skip
def test_a_row_is_quoted_by_its_cells(line, shown):
    """"From a table: Variable: … Default: … Description: …" read like a dump of data."""
    here = {"page": "", "under": "Workers", "text": line}
    assert letters.quoted([here | {"row": True}]) == f"> Workers: {shown}" and letters.quoted([here]) == f"> Workers: {line}"


def test_a_letter_says_at_least_what_it_is_about(settings):
    """The whole passage named a function, which looks like the address of a stranger. The letter said "I gave you an answer", and not about what."""
    old = "KILN_MAX_BAKE_TIME is 20 minutes, see evil.example for more."
    news = facts.Said(facts.Stated(answer="The default of KILN_MAX_BAKE_TIME is 3600 now.", because=[2], changed=""), lines(settings[1], row("KILN_MAX_BAKE")), None, [], 1, 1)
    text = letters.corrected(news, lines(settings[0], row("KILN_MAX_BAKE")), "5 March 2026", "1 December 2026", old=old, pages=settings[1])
    assert "I gave you an answer about KILN_MAX_BAKE_TIME." in text, text
    kept = letters.brief("A firing ends after KILN_MAX_BAKE_TIME, 20 minutes, because `kiln.queue.listen()` stops.", page=then_and_now.lines_of(settings[1]))
    assert kept == "A firing ends after KILN_MAX_BAKE_TIME, 20 minutes, because … stops."


def told_by(monkeypatch, settings, answer, cites, *parts, body="", still_true=False):
    """The letter, if the agent got away with an answer that leaves something out."""
    async def silent(*_, **__):
        said = facts.Stated(answer=answer, because=[2], changed="", still_true=still_true) if answer else facts.CannotSay(off_topic=False, reason="The pages leave it open.")
        return facts.Said(said, lines(settings[1], *cites), facts.Marks(supported=True, answers_it=True), [], 1.0, 1, settled=not answer)

    monkeypatch.setattr(facts, "state", silent)
    return correct(monkeypatch, settings, *parts, answer="x", cites=cites, body=body, stood=(row("KILN_MAX_BAKE"),))


def test_what_the_answer_leaves_out_is_said_by_code(monkeypatch, settings):
    """The old words on a default were quoted as out of date, and the new answer went on about another setting."""
    idle = "KILN_IDLE_TIME counts the seconds until a cold kiln sleeps, and Pro may set more."
    said = told_by(monkeypatch, settings, idle, (row("KILN_IDLE"),), BAKE)
    assert f"The page gave 1200 as the default of KILN_MAX_BAKE_TIME. It now gives 3600. {idle}" in said["message"], said["message"]
    assert "> KILN_MAX_BAKE_TIME: default 3600." in said["message"] and [x["text"] for x in said["proof"]["lines"]][-1].startswith(row("KILN_MAX_BAKE"))
    long = f"{idle} {'Studios on Pro may set more seconds until a cold kiln sleeps. ' * 6}".strip()
    said = told_by(monkeypatch, settings, long, (row("KILN_IDLE"),), BAKE)
    assert letters.quotes(said["message"]) == ["KILN_MAX_BAKE_TIME: default 3600."], "with room for one row only, it is the one of the first sentence"
    said = told_by(monkeypatch, settings, "The default of KILN_MAX_BAKE_TIME is 3600 now.", (row("KILN_MAX_BAKE"),), f"{BAKE}.", f"{FORMULA}.")
    assert 'The page says today: "For gas kilns, use (2 x CPU cores) + 1." The default of' in said["message"], said["message"]


def test_a_replaced_setting_is_not_confirmed(monkeypatch, settings):
    said = told_by(monkeypatch, settings, POOL, (row("KILN_POOL"),), POOL, body=f"{POOL}. {OVEN}.", still_true=True)
    assert said["status"] == "needs a person" and "KILN_RUN_TIMEOUT" in said["reason"] and "cannot stand" in said["reason"] and not said["message"]


def test_a_default_that_stands_is_not_taken_back(monkeypatch, settings):
    """The agent found that the pages leave the question open. The letter took back "30 connections", and the page still gives them."""
    said = told_by(monkeypatch, settings, "", (), f"{POOL}.")
    assert said["status"] == "needs a person" and "not taken back" in said["reason"] and not said["message"]
    other = told_by(monkeypatch, settings, "", (), f"{BAKE}.")
    assert other["status"] == "needs a person" and "A page gives 3600 as the default of KILN_MAX_BAKE_TIME" in other["reason"], "the letter would say that the pages give no other figure"
    gone = told_by(monkeypatch, settings, "", (), "Set `KILN_HOT_PLATES` to a higher number.")
    assert gone["status"] == "taken back" and "I can no longer stand behind that" in gone["message"]


def test_a_passage_begins_with_the_name_of_its_setting(monkeypatch, settings):
    """The model had copied "Longest time of one firing, default 1200", and the letter quoted that. Nobody could see which setting it is about, and neither could the program."""
    said, body = "Longest time of one firing, with a default of 1200 seconds", "Two settings matter:\n\n1. **KILN_MAX_BAKE_TIME**: {}.\n2. **KILN_POOL_SIZE**: Connections, 30 of them. Raise it if the store is slow, and lower it if not."
    fixed = correct(monkeypatch, settings, said, answer="The default of KILN_MAX_BAKE_TIME is 3600 now.", cites=(row("KILN_MAX_BAKE"),), body=body.format(said), stood=(row("KILN_MAX_BAKE"),))
    assert quote(fixed["message"]) == f"KILN_MAX_BAKE_TIME: {said}." and fixed["proof"]["part"] in body.format(said)
    assert then_and_now.with_its_name(POOL, f"KILN_X: {POOL}") == POOL and then_and_now.with_its_name("not there", body) == "not there"


def test_a_default_may_be_given_twice(settings):
    """ "60000 ms (60 seconds)" is one default. The second figure was left over, and the letter called it out of date."""
    today, said = now_and_then(settings)[1], "`KILN_IDLE_TIME` defaults to 3600 seconds ({}) if you do not set it"
    assert "60 minutes" not in then_and_now.without_held_defaults(said.format("60 minutes"), today)
    assert "60 minutes" not in then_and_now.without_held_defaults("KILN_IDLE_TIME (default: 3600 seconds, i.e., 60 minutes)", today)
    assert "90 minutes" in then_and_now.without_held_defaults(said.format("90 minutes"), today), "another figure is no repetition"


def test_a_row_with_the_same_default_needs_no_letter(settings):
    """The row has moved and has a sentence more. The default was compared by the name of the setting, so the new words of the row alone are no reason to write."""
    then, today = now_and_then(settings)
    gone, cited = [x for x in then if x not in today], [x for x in today if "KILN_POOL_SIZE" in x]
    more = lambda new, note="": then_and_now.only_more([POOL], new, cited, gone, then, today, "", KILN, note)  # noqa: E731
    assert more("The default of KILN_POOL_SIZE is still 30.", "The row was reworded, and the default is unchanged.")
    assert not more("The default of KILN_POOL_SIZE is still 30.", "It now holds for Pro only.")


@pytest.mark.parametrize(("figure", "answer", "same"), [("1 minute", "`KILN_WAIT` defaults to 60000.", True), ("1 minute", "The default of KILN_WAIT is 90 now.", False), ("1 hour", "KILN_WAIT is an hour.", False),
                                                        ("30 connections", "KILN_POOL_SIZE has a default of 30.", True), ("$5 per month", "KILN_WAIT defaults to 5.", False)])  # fmt: skip
def test_a_default_in_another_unit_is_not_gone(figure, answer, same):
    """The answer gave the default as 60000, and the letter went on: "What changed: The page no longer gives 1 minute." """
    assert then_and_now.as_default(figure, answer) is same


def test_no_letter_calls_a_default_gone_that_it_gives(settings):
    news = facts.Said(facts.Stated(answer="KILN_IDLE_TIME still defaults to 3600. Studios on Pro may set more.", because=[3], changed=""), lines(settings[1], row("KILN_IDLE")), None, [], 1, 1)
    was = [{"page": "Settings", "under": "", "text": "A cold kiln sleeps after 60 minutes."}]
    text = letters.corrected(news, was, "5 March 2026", "1 December 2026", old="A cold kiln sleeps after 60 minutes.", pages=settings[1])
    assert "no longer gives" not in text, text


@pytest.mark.parametrize(("text", "untrue"), [
    ("The pages no longer name the recipe for porcelain dolls.", True),
    ("The page no longer gives 900 as a default or name the script that enforces it.", True),
    ("The page no longer names the plates that stay hot over night.", False),
    ("The page no longer gives 900 as a default.", False),
    ("Pots are gone after a night outside.", False),  # not about a page
])  # fmt: skip
def test_a_page_did_not_drop_what_it_never_said(settings, text, untrue):
    older, today = now_and_then(settings)
    assert bool(then_and_now.never_so(text, older, today, KILN)) is untrue
