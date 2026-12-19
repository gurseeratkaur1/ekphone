"""Shared school records used by the scheduling request."""

from typing import Annotated, Literal, get_args

from pydantic import Field, StrictInt

from .common import Id, LocalDate, Record, SlotId


SchoolId = Annotated[Id, Field(max_length=64)]
Subject = Literal["ENGLISH", "HINDI", "MATHS", "ENVIRONMENTAL_STUDIES"]
SUBJECTS = get_args(Subject)


class SchoolScope(Record):
    school_id: SchoolId
    copy_id: SchoolId


class Block(Record):
    slot_id: SlotId
    start_minute: StrictInt
    live_end_minute: StrictInt
    reserved_end_minute: StrictInt


class Pupil(Record):
    child_id: SchoolId
    household_id: SchoolId
    section_id: SchoolId
    joined_on: LocalDate
