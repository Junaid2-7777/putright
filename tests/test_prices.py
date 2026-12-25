"""The price table: a sum needs a price for everything a run uses, with the page and the day it is from."""
import json
from datetime import date
from pathlib import Path

ROOT = Path(__file__).parents[1]
PRICES = json.loads((ROOT / "data" / "prices.json").read_text(encoding="utf-8"))
WRITER, SECOND = "deepseek-v4.1-flash-1017", "glm-5.3-flash"  # by name and not from the settings, where an operator may have put another one
KINDS = {"input", "cached_input", "output"}


def test_every_model_that_is_used_has_a_price_a_page_and_a_day():
    chosen = (ROOT / "src/putright/settings.py").read_text(encoding="utf-8")
    assert f'"{WRITER}"' in chosen and f'"{SECOND}"' in chosen
    assert set(PRICES["per_million_tokens"]) == {WRITER, SECOND} == set(PRICES["makers"])
    assert all(set(one) == KINDS and all(price > 0 for price in one.values()) for one in PRICES["per_million_tokens"].values())
    assert PRICES["per_evaluation_in_the_cloud"] > 0
    for named in (PRICES, PRICES["evaluation"], *PRICES["makers"].values()):
        assert named["source"].startswith("https://") and date.fromisoformat(named["date"])


def test_a_credit_is_a_dollar_only_as_long_as_the_makers_ask_the_same():
    """The provider names credits and no money. The note rests on this comparison, so whoever changes one side has to look at the other."""
    makers = PRICES["makers"]
    assert PRICES["per_million_tokens"] == {WRITER: makers[WRITER]["peak"], SECOND: makers[SECOND]["list"]}
