"""Pydantic request/response schemas."""
from __future__ import annotations

from datetime import datetime, date

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from backend.models import AppointmentStatus, UserRole


# ---------- Auth / Users ----------
class UserCreate(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    email: EmailStr
    password: str = Field(max_length=128)
    role: UserRole = UserRole.patient
    date_of_birth: date | None = None
    conditions: str | None = Field(default=None, max_length=500)
    accessibility_needs: str | None = Field(default=None, max_length=500)
    # Needed only to open a doctor account (see PROVIDER_INVITE_CODE).
    invite_code: str | None = Field(default=None, max_length=64)
    # Item 22: the person read and accepted what is stored, who sees it and
    # which AI services are used.
    consent: bool = Field(default=False, validate_default=True)

    @field_validator("consent")
    @classmethod
    def must_consent(cls, v: bool) -> bool:
        if v is not True:
            raise ValueError("Please read and accept how Sanadi uses your information.")
        return v

    @field_validator("password")
    @classmethod
    def strong_enough(cls, v: str, info) -> str:
        from backend.services.auth_security import password_problems
        problems = password_problems(v, str(info.data.get("email") or ""), info.data.get("name") or "")
        if problems:
            raise ValueError(problems[0])
        return v

    @field_validator("name")
    @classmethod
    def clean_name(cls, v: str) -> str:
        v = " ".join(v.split())
        if any(ch in v for ch in "<>{}"):
            raise ValueError("Please use letters only in your name.")
        return v


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str = Field(max_length=120)
    email: EmailStr
    role: UserRole
    conditions: str | None = None
    accessibility_needs: str | None = None


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(max_length=128)


class Token(BaseModel):
    """A sign-in result. When a second step is needed, access_token and user are
    empty and mfa_token (5 minutes, single purpose) carries the user forward."""
    access_token: str | None = None
    token_type: str = "bearer"
    user: UserOut | None = None
    mfa_required: bool = False
    mfa_token: str | None = None
    # The role must use an authenticator app and has not set one up yet.
    mfa_setup_required: bool = False


# ---------- Chat ----------
class ChatRequest(BaseModel):
    patient_id: int
    message: str = Field(max_length=4000)


class AgentContribution(BaseModel):
    agent: str
    content: str
    urgent: bool = False
    data: dict | None = None


class ChatResponse(BaseModel):
    reply: str
    emergency: bool = False
    agents_used: list[str] = []
    contributions: list[AgentContribution] = []


# ---------- Medications ----------
class MedicationCreate(BaseModel):
    patient_id: int
    name: str = Field(max_length=120)
    dosage: str = Field("", max_length=120)
    schedule: str = Field("", max_length=120)


class MedicationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str = Field(max_length=120)
    dosage: str = Field(max_length=120)
    schedule: str = Field(max_length=120)
    active: bool


class MedicationTake(BaseModel):
    medication_id: int
    taken: bool = True


# ---------- Appointments ----------
class AppointmentCreate(BaseModel):
    patient_id: int
    department: str = Field("General", max_length=120)
    reason: str = Field("", max_length=500)
    scheduled_for: datetime
    provider_id: int | None = None
    is_video: bool = False


class AppointmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    department: str = Field(max_length=120)
    reason: str = Field(max_length=500)
    scheduled_for: datetime
    status: AppointmentStatus
    is_video: bool = False


# ---------- Symptoms ----------
class SymptomCreate(BaseModel):
    patient_id: int
    description: str = Field(max_length=2000)
    pain_level: int | None = Field(default=None, ge=0, le=10)


class SymptomOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    description: str = Field(max_length=2000)
    pain_level: int | None
    logged_at: datetime


# ---------- Caregiver ----------
class CareLinkCreate(BaseModel):
    caregiver_id: int
    patient_id: int
    scopes: list[str] = Field(default_factory=list, max_length=10)


# ---------- Dashboards ----------
class PatientDashboard(BaseModel):
    patient: UserOut
    medications: list[MedicationOut]
    appointments: list[AppointmentOut]
    recent_symptoms: list[SymptomOut]
    adherence_rate: float


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    body: str
    urgent: bool
    read: bool
    created_at: datetime
