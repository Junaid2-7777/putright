"""Numbers as people in India write them, and texts that are not English. The gate read ₹1,20,000 as 1 and 20,000, and let "10 per hour" pass for "10 pro Tag"."""
import asyncio
import time

import pytest
from test_facts import FREE, YES, pages, script  # noqa: F401  (the page of a service and its stand-in models)

from putright import facts, tie
from putright.edited import moved
from putright.fact_gate import Names, figures, loose
from putright.facts import CannotSay, state
from putright.language import foreign

N = Names(plans=("Free", "Pro"), paid=("Pro",), free="Free", counted=(("export", "exports?"),))


@pytest.mark.parametrize(("written", "number"), [
    ("1,20,000", "120000"), ("12,34,567", "1234567"), ("1,00,00,000", "10000000"), ("1.2 lakh", "120000"), ("1.15 lakh", "115000"), ("3 lakhs", "300000"), ("2.5 crore", "25000000"), ("one lakh", "100000"), ("10 lakh", "1000000"),
    ("120,000", "120000"), ("1,234,567", "1234567"), ("1,200", "1200"),
])  # fmt: skip
def test_grouping_and_words_for_large_numbers(written, number):
    assert figures(written) == number


@pytest.mark.parametrize(("price", "same", "other"), [
    ("₹1,20,000", ["₹1,20,000", "₹120000", "₹1.2 lakh", "Rs 1,20,000", "Rs. 1.2 lakh", "Rs.120000", "INR 120,000", "1,20,000 rupees", "one lakh twenty thousand rupees"], ["₹20,000", "₹20000", "₹1", "₹1.2 crore", "₹12,000", "$1,20,000"]),
    ("Rs. 2.5 crore", ["₹2,50,00,000", "₹25,000,000", "₹2.5 cr", "250 lakh rupees"], ["₹2.5 lakh", "₹50,00,000"]),
    ("A$20", ["A$20", "AUD 20"], ["$20", "US$20", "C$20"]), ("CHF 20", ["20 CHF"], ["$20", "AED 20", "SEK 20"]), ("¥2000", ["2,000 yen", "JPY 2000"], ["$2000"]), ("$20", ["US$20", "USD 20", "20 dollars"], ["C$20", "₹20"]),
])  # fmt: skip
def test_a_price_is_the_same_price_however_it_is_written(price, same, other):
    page = [f"The Pro plan costs {price} per year."]
    for one in same:
        assert loose(f"The Pro plan costs {one} per year.", page, "", N) == [], one
    for one in other:
        assert loose(f"The Pro plan costs {one} per year.", page, "", N), one


def test_a_person_may_not_change_a_price_in_rupees():
    assert moved("It costs ₹1,20,000 a year.", "It costs ₹1,30,000 a year.") and moved("It costs Rs. 500.", "It costs $500.") and moved("It costs 2 lakh.", "It costs 2 crore.")
    assert not moved("It costs ₹1,20,000 a year.", "The price is ₹1,20,000 a year.")


ELSEWHERE = [
    ("Wie viele Pulls sind im Free-Tarif frei?", "German"), ("Mit Free sind 10 Exporte pro Tag möglich.", "German"), ("Combien de pulls gratuits par jour ?", "French"), ("Avec Free, 10 exports par heure.", "French"),
    ("¿Cuántas descargas son gratis?", "Spanish"), ("El plan Free incluye exportaciones.", "Spanish"), ("Quantos pulls tenho por dia?", "Portuguese"), ("Quanti pull posso fare al giorno?", "Italian"), ("Hoeveel pulls krijg ik per dag?", "Dutch"),
    ("Kitne pulls free hain?", "Hindi"), ("Free प्लान में प्रति घंटा 10 एक्सपोर्ट मिलते हैं।", "Devanagari letters"), ("Сколько запросов бесплатно?", "Cyrillic letters"), ("無料プランの制限は?", "Chinese or Japanese"),
    ("Kuinka monta latausta saan ilmaiseksi joka päivä tällä tilillä oikeasti nyt?", "Finnish"), ("Kiek kainuoja planas ir kaip galiu gauti daugiau kvietimų savo komandai?", "another language"),
]  # fmt: skip

ELSEWHERE += [  # vowel signs cut these words into single letters, and a short question had none of the small words
    ("Pro के लिए कितना देना होगा?", "Devanagari letters"), ("ప్రో ధర ఎంత?", "Telugu letters"), ("Pro ਦੀ ਕੀਮਤ?", "Gurmukhi letters"), ("Pro-இன் விலை என்ன?", "Tamil letters"), ("প্রো এর দাম কত?", "Bengali letters"),
    ("Preis?", "German"), ("Docker Team Kosten?", "German"), ("Wann beginnt das Limit neu?", "German"), ("Pro bietet unbegrenzt Pulls.", "German"), ("Precio de Pro?", "Spanish"), ("Los pulls son ilimitados.", "Spanish"),
    ("Prix de Pro ?", "French"), ("Prezzo di Pro?", "Italian"), ("Preço do Pro?", "Portuguese"), ("Ile kosztuje Pro?", "Polish"), ("Hur mycket kostar Pro?", "Swedish"), ("Hvad koster Pro?", "Danish or Norwegian"), ("Kolik stojí Pro?", "Czech"),
    ("Gói Pro giá bao nhiêu?", "Vietnamese"), ("Cât costă Pro?", "Romanian"), ("Mennyibe kerül a Pro?", "Hungarian"), ("Paljonko Pro maksaa?", "Finnish"), ("Magkano ang Pro?", "Filipino"),
]  # fmt: skip


@pytest.mark.parametrize(("text", "language"), ELSEWHERE)
def test_other_languages_are_seen(text, language):
    assert foreign(text) == language


@pytest.mark.parametrize("text", [
    "Docker Pro price?", "429?", "Pull limit Docker Team", "SSO on Team?", "El Capitan support?", "How do I run `docker pull le/la`?", "Is Pro worth it?", "Limits KV vs D1 vs R2", "GPU minutes", "Le Chat pricing?",
    "What does 'Zugriff verweigert' mean on Docker Hub?", "Do the São Paulo servers count?", "10 GB per repo", "Docker Team: unlimited private repositories, SSO, SCIM, audit logs, image access management", "Workers AI Llama Guard neurons", "It takes 50 μs.", "",
    "HOW MANY PULLS", "Jan van der Berg here, how many seats on Team?", "LA region?", "Los Angeles region?", "Pro vs Team", "Hola! How many pulls are free?", "Can Rahul and Priya share one seat?", "Con Edison pricing", "Max sur mesure plan price", "Prix fixe menu app price?", "Is there a limit für Personal?",
    "What does नमस्ते mean?", "Koster AI pricing?", "refund?", "Bao cloud limits", "Do es-la and pt-br builds count?", "Ang Lee film API limits", "Personal: 200 pulls. Pro: unlimited.", "naïve façade tests",
])  # fmt: skip
def test_short_questions_names_and_code_are_no_other_language(text):
    assert foreign(text) == ""


@pytest.mark.parametrize("question", ["Wie viele Pulls sind im Free-Tarif frei?", "मुझे कितने पुल मिलते हैं?"])
def test_a_question_in_another_language_goes_to_a_person(monkeypatch, pages, question):  # noqa: F811
    asked = script(monkeypatch, ("search", {"words": "free pulls"}), ("stated", FREE), marks=YES)
    said = asyncio.run(state(question, pages[0]))
    assert isinstance(said.result, CannotSay) and said.why == "language" and not said.settled and asked == [], "no model is asked"
    assert "is not in English" in said.result.reason and "a person has to answer it" in said.result.reason


@pytest.mark.parametrize(("question", "body"), [("Wie viele Pulls sind im Free-Tarif frei?", FREE["answer"]), ("How many pulls are free?", "Mit Free sind 40 Pulls pro Stunde möglich.")])
def test_no_letter_is_written_in_a_language_nobody_checked(monkeypatch, pages, question, body):  # noqa: F811
    gone = [{"page": "Limits", "under": "Pulls", "text": "Plan: Free. Pulls per hour: 40."}]
    asked = script(monkeypatch, ("search", {"words": "free pulls"}), ("stated", FREE | {"changed": "New."}), marks=YES)
    row = asyncio.run(facts.correct({"question": question, "body": body}, {"lines": gone}, gone, pages[1], "1 May 2025", "1 June 2025"))
    assert (row["status"], row["message"], row["proof"]["why"], asked) == ("needs a person", "", "language", [])
    got = asyncio.run(tie.reading(question, body, pages[0]))
    assert got["standing"] == tie.UNSURE and "a person has to read it" in got["why"]


def test_an_answer_in_another_language_is_refused(monkeypatch, pages):  # noqa: F811
    script(monkeypatch, ("search", {"words": "free pulls"}), ("stated", FREE | {"answer": "Mit Free sind 40 Pulls pro Stunde möglich."}), marks=YES)
    said = asyncio.run(state("How many pulls are free?", pages[0]))
    assert said.why == "stopped" and any("is not in English (German)" in s["about"] for s in said.steps)


@pytest.mark.parametrize("price", ["₹1.2 lakh per year", "Rs. 1,20,000 per year", "INR 1.2 lakh p.a.", "Rs 1,20,000/- p.a."])
def test_a_price_in_lakh_fits_a_line_that_has_no_other_word(price):
    """"lakh" was taken for what the price is for, so "costs ₹1,20,000" did not follow from "Pro: ₹1.2 lakh"."""
    names = Names(plans=("Pro", "Team"), paid=("Pro", "Team"))
    assert loose("Pro costs ₹1,20,000 per year.", [f"Pro: {price}."], "", names) == [] and loose("Pro costs ₹12,000 per year.", [f"Pro: {price}."], "", names)
    assert loose("Pro costs ₹1,20,000 per month.", [f"Pro: {price}."], "", names) and loose("Team costs ₹1,20,000 per year.", [f"Pro: {price}."], "", names)


def test_an_hour_of_the_day_is_no_month():
    assert loose("It costs ₹500 per month.", ["It costs ₹500 at 6 p.m."]) and not loose("It costs ₹500 per month.", ["It costs ₹500 p.m."])


@pytest.mark.parametrize("text", ["a" * 20000, "a-" * 10000, "wort " * 4000, "9" * 20000, "`" * 20000])
def test_a_long_text_is_told_apart_quickly(text):
    began = time.process_time()
    foreign(text)
    assert time.process_time() - began < 1
