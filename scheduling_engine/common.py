"""Shared ID, slot, date and JSON validation for EkPhone."""

from datetime import date as Date
from typing import Annotated

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, StrictInt
from pydantic.alias_generators import to_camel


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, alias_generator=to_camel)


Id = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]+$")]
Count = Annotated[StrictInt, Field(ge=0)]
SLOT_STARTS = (540, 585, 630, 675, 720, 795, 840, 885, 930, 975)
SLOT_IDS = tuple(f"S{i:02d}" for i in range(1, 11))
SlotId = Annotated[str, Field(pattern=r"^S(0[1-9]|10)$")]


def local_date(value: object) -> Date:
    if type(value) is Date:
        return value
    if isinstance(value, str):
        parsed = Date.fromisoformat(value)
        if parsed.isoformat() == value:
            return parsed
    raise ValueError("expected a local date in YYYY-MM-DD format")


LocalDate = Annotated[Date, BeforeValidator(local_date)]


def sorted_unique(values: tuple) -> tuple:
    if len(set(values)) != len(values):
        raise ValueError("duplicate entry")
    return tuple(sorted(values))


SlotSet = Annotated[tuple[SlotId, ...], AfterValidator(sorted_unique)]


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key {key}")
        result[key] = value
    return result
