from datetime import date

import pytest

from ledger import Entry, advance, portion, summary

day = date(2026, 1, 2)


def meal(**changes):
    return Entry.model_validate(
        dict(
            {
                "key": "bowl",
                "revision": 1,
                "status": "planned",
                "when": "2026-01-03T03:00:00Z",
                "items": [
                    {
                        "food": "rice",
                        "quantity": 100,
                        "unit": "g",
                        "nutrients": {"kcal": 120, "carb_g": 28},
                        "source": "label",
                    },
                    {
                        "food": "juice",
                        "quantity": 4,
                        "unit": "oz",
                        "nutrients": {"kcal": 55},
                        "source": "estimate",
                    },
                ],
            },
            **changes,
        )
    )


def test_day():
    plan = meal()
    assert summary([plan], day, "America/Chicago", {})["totals"] == {}
    eaten = meal(revision=2, status="eaten", items=plan.items[:1])
    assert advance(plan, eaten)
    result = summary([eaten], day, "America/Chicago", {"kcal": 200, "fat_g": 50})
    assert result["remaining"] == {"kcal": 80, "fat_g": None}
    assert not advance(eaten, eaten)
    with pytest.raises(ValueError):
        advance(eaten, meal(revision=2, status="eaten"))
    assert summary([eaten], day, "UTC", {})["totals"] == {}


def test_partial():
    report = summary(
        [meal(status="eaten")],
        day,
        "America/Chicago",
        {"carb_g": 100},
    )
    assert report["remaining"]["carb_g"] is None
    assert report["totals"]["kcal"] == 175


def test_batch():
    batch = meal(status="batch", yield_g=250)
    part = portion(batch, 100, 0)
    assert part["nutrients"]["kcal"] == 70
    assert part["left_g"] == 150
    assert part["ingredients"][0]["quantity"] == 40
    with pytest.raises(ValueError):
        portion(batch, 200, 100)


@pytest.mark.parametrize(
    "changes",
    [
        {"yield_g": 0},
        {"when": "2026-01-02"},
        {"items": []},
        {"revision": 0},
        {"status": "batch"},
    ],
)
def test_invalid(changes):
    with pytest.raises(ValueError):
        meal(**changes)
