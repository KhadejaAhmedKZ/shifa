"""Database models for Sanadi AI.

The schema is intentionally small but covers the core entities the agents and
dashboards need: users (patient / caregiver / provider), care links, medications
and their logs, appointments, symptom check-ins, and conversation history.
"""
from __future__ import annotations

import enum
from datetime import datetime, date

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.database import Base
from backend.utils.crypto import EncryptedFloat, EncryptedText


class UserRole(str, enum.Enum):
    patient = "patient"
    caregiver = "caregiver"
    provider = "provider"


class AppointmentStatus(str, enum.Enum):
    scheduled = "scheduled"
    completed = "completed"
    cancelled = "cancelled"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    hashed_password: Mapped[str] = mapped_column(String(200))
    role: Mapped[UserRole] = mapped_column(Enum(UserRole), default=UserRole.patient)

    # Patient-facing profile fields (null for caregivers/providers)
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)
    conditions: Mapped[str | None] = mapped_column(EncryptedText("users.conditions"), nullable=True)  # comma list
    accessibility_needs: Mapped[str | None] = mapped_column(EncryptedText("users.accessibility_needs"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    medications: Mapped[list["Medication"]] = relationship(
        back_populates="patient", cascade="all, delete-orphan"
    )
    appointments: Mapped[list["Appointment"]] = relationship(
        back_populates="patient",
        cascade="all, delete-orphan",
        foreign_keys="Appointment.patient_id",
    )
    symptoms: Mapped[list["SymptomLog"]] = relationship(
        back_populates="patient", cascade="all, delete-orphan"
    )


class CareLink(Base):
    """Links a caregiver to a patient, gated by explicit permission scopes."""

    __tablename__ = "care_links"

    id: Mapped[int] = mapped_column(primary_key=True)
    caregiver_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    patient_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    # Comma-separated scopes the patient granted, e.g. "medications,appointments,safety"
    scopes: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class Medication(Base):
    __tablename__ = "medications"

    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    name: Mapped[str] = mapped_column(EncryptedText("medications.name"))
    dosage: Mapped[str] = mapped_column(EncryptedText("medications.dosage"), default="")
    schedule: Mapped[str] = mapped_column(String(120), default="")  # e.g. "08:00,20:00"
    active: Mapped[bool] = mapped_column(Boolean, default=True)

    patient: Mapped["User"] = relationship(back_populates="medications")
    logs: Mapped[list["MedicationLog"]] = relationship(
        back_populates="medication", cascade="all, delete-orphan"
    )


class MedicationLog(Base):
    __tablename__ = "medication_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    medication_id: Mapped[int] = mapped_column(ForeignKey("medications.id"))
    taken: Mapped[bool] = mapped_column(Boolean, default=False)
    scheduled_for: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    logged_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    medication: Mapped["Medication"] = relationship(back_populates="logs")


class Appointment(Base):
    __tablename__ = "appointments"

    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    provider_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    department: Mapped[str] = mapped_column(String(120), default="General")
    reason: Mapped[str] = mapped_column(EncryptedText("appointments.reason"), default="")
    scheduled_for: Mapped[datetime] = mapped_column(DateTime)
    status: Mapped[AppointmentStatus] = mapped_column(
        Enum(AppointmentStatus), default=AppointmentStatus.scheduled
    )
    is_video: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    patient: Mapped["User"] = relationship(
        back_populates="appointments", foreign_keys=[patient_id]
    )


class BodyAssessment(Base):
    """A body-map pain assessment — one region, one moment in time."""

    __tablename__ = "body_assessments"

    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    region: Mapped[str] = mapped_column(String(60))       # e.g. "Left Knee"
    side: Mapped[str] = mapped_column(String(10), default="front")  # front|back
    intensity: Mapped[int] = mapped_column(Integer, default=0)      # 0-10
    pain_type: Mapped[str] = mapped_column(String(30), default="")  # sharp|dull|burning|throbbing
    started: Mapped[str] = mapped_column(String(60), default="")    # e.g. "2 days ago"
    worse_with: Mapped[str] = mapped_column(EncryptedText("body_assessments.worse_with"), default="")
    swelling: Mapped[bool] = mapped_column(Boolean, default=False)
    redness: Mapped[bool] = mapped_column(Boolean, default=False)
    injury: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[str] = mapped_column(EncryptedText("body_assessments.notes"), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class LabResult(Base):
    """A lab test result — added by a provider, visible to the patient."""

    __tablename__ = "lab_results"

    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    test_name: Mapped[str] = mapped_column(EncryptedText("lab_results.test_name"))
    value: Mapped[str] = mapped_column(EncryptedText("lab_results.value"))
    unit: Mapped[str] = mapped_column(String(40), default="")
    reference_range: Mapped[str] = mapped_column(String(80), default="")
    status: Mapped[str] = mapped_column(String(20), default="normal")  # normal|high|low
    notes: Mapped[str] = mapped_column(EncryptedText("lab_results.notes"), default="")
    taken_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class SymptomLog(Base):
    __tablename__ = "symptom_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    description: Mapped[str] = mapped_column(EncryptedText("symptom_logs.description"))
    pain_level: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 0-10
    logged_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    patient: Mapped["User"] = relationship(back_populates="symptoms")


class Meal(Base):
    """A logged meal — typed or from a photo — with AI nutrition feedback."""

    __tablename__ = "meals"

    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(10), default="text")  # text | photo
    description: Mapped[str] = mapped_column(EncryptedText("meals.description"))
    ai_note: Mapped[str] = mapped_column(EncryptedText("meals.ai_note"), default="")
    flagged: Mapped[bool] = mapped_column(Boolean, default=False)  # concern for this patient
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class Message(Base):
    """Conversation history for the orchestrator's memory."""

    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    role: Mapped[str] = mapped_column(String(20))  # "user" | "assistant"
    content: Mapped[str] = mapped_column(EncryptedText("messages.content"))
    # JSON string of which agents contributed, for transparency / debugging
    agents_used: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class RehabSession(Base):
    """A completed VR physiotherapy session."""

    __tablename__ = "rehab_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    exercise: Mapped[str] = mapped_column(String(160))
    reps_completed: Mapped[int] = mapped_column(Integer, default=0)
    reps_target: Mapped[int] = mapped_column(Integer, default=0)
    difficulty: Mapped[str] = mapped_column(String(40), default="easy")
    pain_level: Mapped[int | None] = mapped_column(Integer, nullable=True)
    accuracy: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 0-100 motion accuracy
    points: Mapped[int] = mapped_column(Integer, default=0)
    completed_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class EscalationStatus(str, enum.Enum):
    open = "open"
    acknowledged = "acknowledged"
    resolved = "resolved"


class Escalation(Base):
    """A caregiver-raised urgent review request, triaged by providers."""

    __tablename__ = "escalations"

    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    raised_by: Mapped[int] = mapped_column(ForeignKey("users.id"))  # caregiver
    reason: Mapped[str] = mapped_column(EncryptedText("escalations.reason"))
    status: Mapped[EscalationStatus] = mapped_column(
        Enum(EscalationStatus), default=EscalationStatus.open
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class EmergencyEvent(Base):
    """A patient-safety event from AI Vision monitoring (fall, inactivity…)."""

    __tablename__ = "emergency_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    event_type: Mapped[str] = mapped_column(String(60))          # e.g. "possible_fall"
    status: Mapped[str] = mapped_column(String(24), default="detected")  # detected|confirmed_ok|help_needed|auto_escalated
    confidence: Mapped[int] = mapped_column(Integer, default=0)  # 0-100
    detail: Mapped[str] = mapped_column(EncryptedText("emergency_events.detail"), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(primary_key=True)
    recipient_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(EncryptedText("notifications.body"))
    urgent: Mapped[bool] = mapped_column(Boolean, default=False)
    read: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class BookingStatus(str, enum.Enum):
    requested = "requested"
    confirmed = "confirmed"
    completed = "completed"
    cancelled = "cancelled"


class ExternalBooking(Base):
    """A treatment / therapy / home-care booking with an out-of-hospital provider."""

    __tablename__ = "external_bookings"

    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    service_type: Mapped[str] = mapped_column(String(80))
    provider: Mapped[str] = mapped_column(String(160))
    location: Mapped[str] = mapped_column(String(200), default="")
    price: Mapped[str] = mapped_column(String(60), default="")
    scheduled_for: Mapped[datetime] = mapped_column(DateTime)
    status: Mapped[BookingStatus] = mapped_column(Enum(BookingStatus), default=BookingStatus.confirmed)
    notes: Mapped[str] = mapped_column(EncryptedText("external_bookings.notes"), default="")
    appointment_id: Mapped[int | None] = mapped_column(ForeignKey("appointments.id"), nullable=True)
    created_by: Mapped[str] = mapped_column(String(24), default="patient")  # patient | caregiver
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class DeliveryStatus(str, enum.Enum):
    requested = "requested"
    confirmed = "confirmed"
    dispatched = "dispatched"
    out_for_delivery = "out_for_delivery"
    delivered = "delivered"
    cancelled = "cancelled"


class MedicationDelivery(Base):
    """A home-delivery request for a prescribed medication."""

    __tablename__ = "medication_deliveries"

    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    medication_id: Mapped[int | None] = mapped_column(ForeignKey("medications.id"), nullable=True)
    medication_name: Mapped[str] = mapped_column(EncryptedText("medication_deliveries.medication_name"))
    pharmacy: Mapped[str] = mapped_column(String(160), default="")
    address: Mapped[str] = mapped_column(EncryptedText("medication_deliveries.address"), default="")
    status: Mapped[DeliveryStatus] = mapped_column(Enum(DeliveryStatus), default=DeliveryStatus.requested)
    eta: Mapped[str] = mapped_column(String(80), default="")
    tracking_code: Mapped[str] = mapped_column(String(40), default="")
    created_by: Mapped[str] = mapped_column(String(24), default="patient")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class CheckIn(Base):
    """One Daily Check-in: camera wellness estimates + posture/movement summary.

    Only these numbers are stored. Video never leaves the device for posture,
    and is never stored for vitals.
    """

    __tablename__ = "checkins"

    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)

    # Wellness estimates (not medical measurements). Confidence is 0..1.
    heart_rate: Mapped[float | None] = mapped_column(EncryptedFloat("checkins.heart_rate"), nullable=True)
    heart_rate_conf: Mapped[float | None] = mapped_column(Float, nullable=True)
    respiratory_rate: Mapped[float | None] = mapped_column(EncryptedFloat("checkins.respiratory_rate"), nullable=True)
    respiratory_rate_conf: Mapped[float | None] = mapped_column(Float, nullable=True)
    hrv_sdnn: Mapped[float | None] = mapped_column(EncryptedFloat("checkins.hrv_sdnn"), nullable=True)
    hrv_conf: Mapped[float | None] = mapped_column(Float, nullable=True)
    source: Mapped[str] = mapped_column(String(40), default="vitallens")  # vitallens | pos-fallback | demo

    # Posture & movement (all computed on-device).
    posture_score: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 0-100, % of time upright
    sit_to_stand_reps: Mapped[int | None] = mapped_column(Integer, nullable=True)
    shoulder_roll_reps: Mapped[int | None] = mapped_column(Integer, nullable=True)

    drift_alerted: Mapped[bool] = mapped_column(Boolean, default=False)


class ExerciseSession(Base):
    """One camera-coached exercise session (numbers only — no frames stored)."""

    __tablename__ = "exercise_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    exercise: Mapped[str] = mapped_column(String(40))  # squat | curl | lunge
    reps: Mapped[int] = mapped_column(Integer, default=0)
    target_reps: Mapped[int] = mapped_column(Integer, default=0)
    duration_seconds: Mapped[int] = mapped_column(Integer, default=0)
    form_consistency: Mapped[int] = mapped_column(Integer, default=0)  # 0-100 coaching metric
    tracking_quality: Mapped[int] = mapped_column(Integer, default=0)  # 0-100
    partial_reps: Mapped[int] = mapped_column(Integer, default=0)
    too_fast: Mapped[int] = mapped_column(Integer, default=0)
    side: Mapped[str | None] = mapped_column(String(10), nullable=True)
    completed_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)



class CareInvite(Base):
    """A one-time code a patient creates so a family carer can link to them.

    Carers can no longer pick any patient: the patient decides who sees what.
    """

    __tablename__ = "care_invites"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(12), unique=True, index=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    scopes: Mapped[str] = mapped_column(String(300), default="")
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    used_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class AccessLog(Base):
    """Who (carer or doctor) opened a patient's record, and when.

    Shown to the patient on the Privacy page.
    """

    __tablename__ = "access_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    viewer_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    viewer_role: Mapped[str] = mapped_column(String(20))
    what: Mapped[str] = mapped_column(String(120))
    at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)


class AgentAction(Base):
    """A change the care agent proposed and the patient must approve first.

    Reading the record is free; booking, alerting or escalating waits here as
    ``pending`` until the patient confirms or declines it.
    """

    __tablename__ = "agent_actions"

    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    kind: Mapped[str] = mapped_column(String(40))
    payload: Mapped[str] = mapped_column(EncryptedText("agent_actions.payload"), default="{}")  # JSON
    summary: Mapped[str] = mapped_column(EncryptedText("agent_actions.summary"))
    why: Mapped[str] = mapped_column(EncryptedText("agent_actions.why"), default="")
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending|done|declined|failed
    result: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class AgentMemory(Base):
    """Things the patient told the care agent that it should remember (patient can delete)."""

    __tablename__ = "agent_memories"
    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    fact: Mapped[str] = mapped_column(EncryptedText("agent_memories.fact"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class VisitBrief(Base):
    """One patient-approved handoff per visit. Only a provider may acknowledge it."""
    __tablename__ = "visit_briefs"

    appointment_id: Mapped[int] = mapped_column(ForeignKey("appointments.id"), primary_key=True)
    action_id: Mapped[int] = mapped_column(ForeignKey("agent_actions.id"), unique=True)
    text: Mapped[str] = mapped_column(EncryptedText("visit_briefs.text"))
    shared_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    seen_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    seen_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)


# ---------------------------------------------------------------- sign-in security
# New tables only (users is unchanged), so backend/migrations.py can drop them
# again without touching any existing data.
class LoginThrottle(Base):
    """Failed sign-ins per account ("acct:<email>") and per network ("ip:<addr>").

    Kept in the database so a restart does not reset it."""
    __tablename__ = "login_throttle"

    key: Mapped[str] = mapped_column(String(260), primary_key=True)
    failures: Mapped[int] = mapped_column(Integer, default=0)
    last_failure: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class PasswordReset(Base):
    """Single-use reset token. Only its SHA-256 hash is stored."""
    __tablename__ = "password_resets"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class UserMFA(Base):
    """Authenticator-app (TOTP) settings. enabled stays false until a code is confirmed."""
    __tablename__ = "user_mfa"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    secret: Mapped[str] = mapped_column(EncryptedText("user_mfa.secret"))  # field-encrypted (item 18)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    last_step: Mapped[int] = mapped_column(Integer, default=0)  # blocks code replay
    enabled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class MFARecoveryCode(Base):
    """One-time recovery code, stored hashed."""
    __tablename__ = "mfa_recovery_codes"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    code_hash: Mapped[str] = mapped_column(String(64))
    used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class UserSession(Base):
    """One signed-in device. Access tokens name it (sid), so revoking it signs that
    device out at once. The refresh token rotates on every use; only hashes are kept."""
    __tablename__ = "user_sessions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    refresh_hash: Mapped[str] = mapped_column(String(64))
    prev_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    rotated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    last_used_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    revoked_reason: Mapped[str | None] = mapped_column(String(40), nullable=True)
    device: Mapped[str | None] = mapped_column(String(120), nullable=True)


class CareAssignment(Base):
    """A doctor who is part of this patient's care team (item 11).

    Doctors see only patients assigned to them, plus any emergency access.
    """

    __tablename__ = "care_assignments"
    __table_args__ = (UniqueConstraint("provider_id", "patient_id", name="uq_care_assignment"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    provider_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    created_by: Mapped[str] = mapped_column(String(40), default="admin")


class BreakGlassAccess(Base):
    """Emergency ("break-glass") access by a doctor outside their care team.

    Needs a written reason, expires after a few hours, is shown to the patient
    and sends them a notice.
    """

    __tablename__ = "break_glass_access"

    id: Mapped[int] = mapped_column(primary_key=True)
    provider_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    reason: Mapped[str] = mapped_column(EncryptedText("break_glass_access.reason"))
    opened_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Consent(Base):
    """What the person agreed to at sign-up (item 22). One row per version accepted."""

    __tablename__ = "consents"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    version: Mapped[str] = mapped_column(String(20))
    ai_providers: Mapped[str] = mapped_column(String(200))
    accepted_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class AuditEvent(Base):
    """Append-only security audit log (item 25). IDs and event names only:
    no health details, no names, no free text from users. Rows survive account
    deletion (no foreign keys), and the app can never update or delete them."""

    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    event: Mapped[str] = mapped_column(String(60), index=True)
    actor_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    subject_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    outcome: Mapped[str] = mapped_column(String(20), default="ok")
    detail: Mapped[str] = mapped_column(String(200), default="")
