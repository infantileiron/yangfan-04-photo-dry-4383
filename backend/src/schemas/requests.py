from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, StringConstraints
from typing import Annotated

from src.constants.workflow import Decision

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(Request):
    email: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    password: Annotated[str, StringConstraints(min_length=1, max_length=200)]


class Import(Request):
    name: Name
    csv: Annotated[str, StringConstraints(min_length=1, max_length=1_000_000)]


class RunRequest(Request):
    dataset_id: Annotated[str, StringConstraints(min_length=36, max_length=36)]
    label: Name
    parameter: FiniteFloat


class ReviewRequest(Request):
    decision: Decision
    samples: Annotated[list[Annotated[str, StringConstraints(min_length=1, max_length=120)]], Field(max_length=500)]
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=1000)]


SlotDate = Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}$")]
OrderKey = Annotated[str, StringConstraints(
    pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")]


class StripPlan(Request):
    sample_id: Annotated[str, StringConstraints(min_length=1, max_length=40)]
    condition: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
    booths: Annotated[list[Annotated[str, StringConstraints(min_length=1, max_length=20)]], Field(max_length=40)]


class PlanRequest(Request):
    run_id: Annotated[str, StringConstraints(min_length=36, max_length=36)]
    slot_date: SlotDate
    strips: Annotated[list[StripPlan], Field(min_length=1, max_length=60)] | None = None


class BookRequest(Request):
    key: OrderKey
    run_id: Annotated[str, StringConstraints(min_length=36, max_length=36)]
    slot_date: SlotDate
    team: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20)]
    strips: Annotated[list[StripPlan], Field(min_length=1, max_length=60)]


class SlotToggle(Request):
    is_open: bool
