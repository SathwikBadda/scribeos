"""The clinical facts. An empty string always means "not said"; the app never fills it in."""
from typing import Literal

from pydantic import BaseModel, Field


class Line(BaseModel):
    id: str
    text: str
    speaker: str = ""          # speaker number from the speech service, or a pasted label
    start: float | None = None  # seconds into the recording
    end: float | None = None
    alt: str = ""              # what a second listen, without medicine hints, heard at the same moment


class Finding(BaseModel):
    text: str = Field(description="Short clinical English, e.g. 'Fever', 'Type 2 diabetes'")
    duration: str = Field(description="As said, in English, e.g. '3 days'. Empty if not said")
    status: Literal["present", "absent", "uncertain"]
    who: Literal["patient", "family"]
    lines: list[str]


class Allergy(BaseModel):
    substance: str
    status: Literal["present", "absent", "uncertain"]
    lines: list[str]


class Vital(BaseModel):
    name: str
    value: str = Field(description="Number and unit as said")
    lines: list[str]


class Diagnosis(BaseModel):
    text: str
    certainty: Literal["confirmed", "suspected"]
    lines: list[str]


class Medicine(BaseModel):
    name: str = Field(description="Brand or generic in Latin letters, without the strength")
    heard: str = Field(description="The medicine's name copied exactly as it appears in the cited line, same script")
    strength: str = Field(description="e.g. '650 mg'. Empty if not said")
    form: Literal["", "tablet", "capsule", "syrup", "injection", "drops", "inhaler", "ointment", "sachet"]
    frequency: str = Field(description="1-0-1 style if times of day are clear, else OD, BD, TDS, QID, HS, SOS or STAT. Empty if not said")
    food: Literal["", "before food", "after food", "with food"]
    duration: str = Field(description="e.g. '5 days'. Empty if not said")
    action: Literal["start", "continue", "change", "stop", "current"]
    lines: list[str]


class Item(BaseModel):
    text: str
    lines: list[str]


class FollowUp(BaseModel):
    text: str = Field(description="e.g. 'Review after 3 days'. Empty if not said")
    days: str = Field(description="Number of days as digits, only if said. Otherwise empty")
    lines: list[str]


class Facts(BaseModel):
    summary: list[Item] = Field(default=[], description="The visit retold in 3 to 6 short English sentences, in order")
    age: str
    sex: Literal["", "male", "female", "other"]
    complaints: list[Finding]
    history: list[Finding]
    allergies: list[Allergy]
    vitals: list[Vital]
    diagnoses: list[Diagnosis]
    medicines: list[Medicine]
    tests: list[Item]
    advice: list[Item]
    follow_up: FollowUp
    doctor_lines: list[str] = Field(description="Ids of every line spoken by the doctor")


class Issue(BaseModel):
    level: Literal["block", "check"]  # block = resolve before signing, check = worth a look
    code: str
    path: str                          # e.g. "medicines.0.frequency"
    message: str
    options: list[str] = []            # one-tap answers; the doctor chooses


class Change(BaseModel):
    """One edit from a spoken fix. Empty fields leave the current value alone."""
    index: int = Field(description="Position of the medicine being changed, or -1 to add a new one")
    remove: bool
    medicine: Medicine


class SpokenFix(BaseModel):
    medicine_changes: list[Change]
    add_tests: list[str]
    add_advice: list[str]
    follow_up_text: str
    follow_up_days: str
    not_understood: str = Field(description="What could not be applied, or empty")


class Verdict(BaseModel):
    claim: int
    verdict: Literal["supported", "contradicted", "unclear"]
    reason: str = Field(description="One short sentence. Empty if supported")


class Verdicts(BaseModel):
    verdicts: list[Verdict]
