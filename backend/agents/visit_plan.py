"""Build an appointment-specific plan from record data, without generating clinical advice."""
from datetime import datetime, timedelta
import json

from sqlalchemy import select

from backend.models import AgentAction, CareLink, User, VisitBrief
from backend.services import appointment_service
from backend.utils.language import current_lang


def local(en, ar, ur):
    return {"ar": ar, "ur": ur}.get(current_lang.get(), en)


def recipients(db, pid, scope):
    links = db.execute(select(CareLink, User).join(User, User.id == CareLink.caregiver_id)
                       .where(CareLink.patient_id == pid).order_by(User.id))
    return {user.id: user.name for link, user in links
            if scope in {s.strip() for s in link.scopes.split(",")}}


def build_brief(agent, focus):
    """Use measured values only. Missing measurements never count as normal."""
    lines, questions = [], []
    def read(tool):
        data, failed = agent._call_tool(tool, {})
        if failed:
            raise ValueError("Record check unavailable")
        return data

    meds = read("get_medicines")
    symptoms = read("get_symptoms")
    labs = read("get_labs")
    if meds["medicines"]:
        n, missed = len(meds["medicines"]), meds["missed_last_week"]
        lines.append(local(f"Active medicines: {n}. Missed doses in 7 days: {missed}.",
                           f"الأدوية الحالية: {n}. الجرعات الفائتة خلال 7 أيام: {missed}.",
                           f"موجودہ ادویات: {n}۔ سات دن میں چھوٹی ہوئی خوراکیں: {missed}۔"))
        if not meds["logged_last_week"]:
            lines[-1] = local(f"Active medicines: {n}. No dose logs in the last 7 days.",
                              f"الأدوية الحالية: {n}. لا توجد جرعات مسجلة خلال 7 أيام.",
                              f"موجودہ ادویات: {n}۔ سات دن میں کوئی خوراک ریکارڈ نہیں ہوئی۔")
        if missed:
            questions.append(local("How can I make my medicine routine easier?",
                                   "كيف أسهّل الالتزام بأدويتي؟", "دوائیں وقت پر لینا کیسے آسان بناؤں؟"))
    ratings = [s for s in symptoms if s["pain"] is not None]
    if ratings:
        points = [ratings[-1], ratings[0]] if len(ratings) > 1 else ratings
        lines.append(local("Pain scores", "درجات الألم", "درد کی شدت") + " — " +
                     " → ".join(f"{s['pain']}/10 ({s['when'][:10]})" for s in points))
    # A recovery concern changes what the agent investigates next.
    if ratings or focus == "recovery" or "rehab" in (agent.patient.conditions or "").lower():
        sessions = read("get_rehab_progress")["total_sessions"]
        if sessions:
            lines.append(local(f"Rehab sessions recorded: {sessions}.", f"جلسات التأهيل المسجلة: {sessions}.",
                               f"بحالی کے ریکارڈ شدہ سیشن: {sessions}۔"))
        questions.append(local("What should I track during recovery?", "ما الذي أتابعه خلال التعافي؟",
                               "صحت یابی کے دوران کیا نوٹ کروں؟"))
    latest = {}
    for lab in labs:
        latest.setdefault(lab["test"], lab)
    flagged = [f"{r['test']} ({r['status']}, {r['date']})" for r in latest.values() if r["status"] != "normal"]
    if flagged:
        lines.append(local("Lab flags", "نتائج تستحق المراجعة", "لیب کی نشان زدہ رپورٹس") + " — " + ", ".join(flagged[:3]))
        questions.append(local("Which results need a follow-up?", "أي نتائج تحتاج إلى متابعة؟",
                               "کن نتائج پر دوبارہ بات کرنی ہے؟"))
    if focus == "medicines" and meds["medicines"]:
        lines.append(", ".join(m["name"] for m in meds["medicines"][:8]))
        questions.insert(0, local("Can we review my medicine schedule?", "هل نراجع مواعيد أدويتي؟",
                                  "کیا ہم دواؤں کے اوقات دیکھ سکتے ہیں؟"))
    if focus == "recovery" and len(ratings) >= 6:
        stats, _ = agent.team.read("analytics")
        previous, recent = stats["previous_three_mean"], stats["latest_three_mean"]
        lines.append(local(f"Mean pain, previous three logs vs latest three: {previous} → {recent}/10.",
                           f"متوسط الألم لثلاثة سجلات سابقة ثم أحدث ثلاثة: {previous} ← {recent}/10.",
                           f"پہلے اور حالیہ تین اندراجات میں اوسط درد: {previous} → {recent}/10۔"))
    if not questions:
        questions.append(local("What should I follow up on next?", "ما الخطوة التالية للمتابعة؟",
                               "اگلی ملاقات تک کیا دیکھنا ہے؟"))
    return lines, questions[:3]


def prepare_visit(agent, focus="overview"):
    db, pid = agent.db, agent.patient.id
    if focus not in ("overview", "medicines", "recovery"):
        raise ValueError("Unknown visit focus")
    _, failed = agent._call_tool("get_appointments", {})
    if failed:
        raise ValueError("Unable to check visits")
    visits = appointment_service.list_appointments(db, pid, upcoming_only=True)
    plan = {"focus": focus, "visit": None}
    if not visits:
        # Don't draft or send a handoff against a visit that doesn't exist yet.
        day = datetime.utcnow() + timedelta(days=2)
        while day.weekday() >= 5:
            day += timedelta(days=1)
        slot = day.replace(hour=10, minute=0, second=0, microsecond=0).isoformat(timespec="minutes")
        agent._propose("appointment", {"department": "General", "datetime": slot, "reason": "Follow-up"},
                       extra={"visit_focus": focus})
        plan["state"] = "needs_visit"
        agent.plan = plan
        return plan

    appt = visits[0]
    stamp = appt.scheduled_for.isoformat()
    plan["visit"] = {"id": appt.id, "when": stamp, "department": appt.department, "video": appt.is_video}
    plan["state"] = "existing"
    shared = db.get(VisitBrief, appt.id)
    carers = recipients(db, pid, "appointments")
    plan["carers"] = list(carers.values())
    anchor = {"appointment_id": appt.id, "scheduled_for": stamp, "visit_focus": focus}
    prior = db.scalars(select(AgentAction).where(
        AgentAction.patient_id == pid, AgentAction.kind.in_(["visit_brief", "visit_reminder"]),
    ).order_by(AgentAction.id.desc())).all()
    by_kind = {}
    for action in prior:
        details = json.loads(action.payload)
        if details.get("appointment_id") == appt.id and details.get("scheduled_for") == stamp:
            by_kind.setdefault(action.kind, action)

    if shared:
        plan["state"] = "seen" if shared.seen_at else "shared"
        agent.include_action(db.get(AgentAction, shared.action_id))
    else:
        facts, questions = build_brief(agent, focus)
        content = "\n".join(facts + questions)
        old = by_kind.get("visit_brief")
        if old and old.status == "declined":
            plan["brief_declined"] = True
        else:
            agent.save_draft("visit_brief", {**anchor, "text": content, "department": appt.department},
                             "Share a visit brief with the care team", "For the doctor’s appointment queue")
    previous = by_kind.get("visit_reminder")
    if previous and previous.status == "done":
        agent.include_action(previous)
    elif carers and not (previous and previous.status == "declined"):
        time = appt.scheduled_for.strftime("%d %b %Y, %H:%M")
        msg = local(f"My visit is on {time}. Can you help me remember it?",
                    f"موعدي في {time}. هل يمكنك تذكيري به؟",
                    f"میری ملاقات {time} کو ہے۔ کیا آپ مجھے یاد دلا سکتے ہیں؟")
        agent.save_draft("visit_reminder", {**anchor, "message": msg, "recipient_ids": list(carers),
                                          "recipients": list(carers.values())},
                         "Ask family for a reminder", "Only the visit time is included")
    else:
        plan["reminder_declined"] = bool(carers)
    agent.plan = plan
    return plan
