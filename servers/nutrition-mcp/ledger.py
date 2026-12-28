"""All nutrient values are for the stated amount, never implicitly per 100 g."""

from datetime import date
from typing import Annotated, Literal, Self
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

Amount = Annotated[float, Field(ge=0, le=1e8, allow_inf_nan=False)]
Positive = Annotated[float, Field(gt=0, le=1e8, allow_inf_nan=False)]
Key = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")]
Nutrient = Annotated[str, Field(pattern=r"^(kcal|[a-z][a-z0-9_]{0,40}_(g|mg|mcg))$")]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Item(Strict):
    food: str = Field(min_length=1, max_length=150)
    quantity: Positive
    unit: str = Field(min_length=1, max_length=30)
    nutrients: dict[Nutrient, Amount] = Field(max_length=100)
    source: Literal["label", "estimate", "database", "unknown", "batch"]
    batch_key: Key | None = None
    incomplete: list[Nutrient] = Field(default_factory=list, max_length=100)


class Entry(Strict):
    key: Key
    revision: int = Field(ge=1, le=2147483647)
    when: AwareDatetime
    status: Literal["planned", "eaten", "batch"]
    items: list[Item] = Field(min_length=1, max_length=100)
    yield_g: Positive | None = None
    note: str = Field(default="", max_length=500)

    @model_validator(mode="after")
    def check(self) -> Self:
        if (self.status == "batch") != (self.yield_g is not None):
            raise ValueError("Only batches require cooked yield_g")
        for i in self.items:
            if (i.source == "batch") != (i.batch_key is not None) or (
                i.batch_key and (i.unit != "g" or self.status == "batch")
            ):
                raise ValueError("Batch references must be meal portions in grams")
        return self


def advance(old: Entry | None, new: Entry) -> bool:
    if old == new:
        return False
    if new.revision != (old.revision + 1 if old else 1):
        raise ValueError("Revision conflict. Read the current entry before correcting.")
    if old and (
        old.status == "batch"
        or new.status == "batch"
        or (old.status == "eaten" and new.status == "planned")
    ):
        raise ValueError("Cannot change batch or revert consumption to a plan")
    return True


def totals(items, keys=()):
    names = set(keys).union(
        *(i.nutrients.keys() for i in items), *(i.incomplete for i in items)
    )
    partial = sorted(
        k
        for k in names
        if any(k not in i.nutrients or k in i.incomplete for i in items)
    )
    return {
        k: round(sum(i.nutrients.get(k, 0) for i in items), 6)
        for k in names
        if any(k in i.nutrients for i in items)
    }, partial


def portion(batch: Entry, grams: Positive, used: Amount):
    if not batch.yield_g or not 0 < grams <= batch.yield_g - used + 1e-8:
        raise ValueError("Check batch and available grams")
    ratio = grams / batch.yield_g
    values, partial = totals(batch.items)
    return {
        "nutrients": {k: round(v * ratio, 6) for k, v in values.items()},
        "incomplete": partial,
        "left_g": round(batch.yield_g - used - grams, 6),
        "ingredients": [
            {
                "food": i.food,
                "quantity": round(i.quantity * ratio, 6),
                "unit": i.unit,
                "source": i.source,
            }
            for i in batch.items
        ],
    }


def summary(
    entries: list[Entry], day: date, zone: str, targets: dict[Nutrient, Amount]
):
    tz = ZoneInfo(zone)
    meals = [
        e
        for e in entries
        if e.status != "batch" and e.when.astimezone(tz).date() == day
    ]
    items = [i for e in meals if e.status == "eaten" for i in e.items]
    values, partial = totals(items, targets)
    return {
        "entries": [e.model_dump(mode="json") for e in meals],
        "totals": values,
        "incomplete": partial,
        "remaining": {
            k: None if k in partial else round(v - values.get(k, 0), 6)
            for k, v in targets.items()
        },
    }
