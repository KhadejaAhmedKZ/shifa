// Learning Hub catalog — ALL course content is original demo material written
// for this prototype (no real CME programs or accreditations). Illustrations
// and clips in /public/learn were generated for Sanadi AI.
//
// Each person only sees courses for their own role. Patient courses are ordered
// by how well they match the person's conditions (`match` keywords).
//
// Lesson shape:
//   { title, body, image?, video?, tip?, activity?: "breathing" | "sit-to-stand",
//     check?: { q, options: [..], answer: index, why } }

const BASE = import.meta.env?.BASE_URL ?? "/";
const img = (name) => `${BASE}learn/${name}.webp`;
const vid = (name) => `${BASE}learn/${name}.mp4`;

export const COURSES = [
  // ---------------------------------------------------------------- patients
  {
    id: "pat-knee",
    audience: "patient",
    match: ["knee", "rehab", "surgery", "physio"],
    cover: img("knee-cover"),
    title: "Knee Recovery, Week by Week",
    blurb: "What's normal, what's progress, and when to call.",
    duration: "12 min",
    lessons: [
      {
        title: "A little ache is normal — sharp pain is not",
        image: img("knee-exercise"),
        body: "A mild ache during and after exercises means the tissue is adapting — that's progress. Sharp pain, new swelling, or warmth around the joint is different: stop and tell your care team.",
        check: {
          q: "After your exercises your knee feels warm and newly swollen. What should you do?",
          options: ["Push through — it's part of healing", "Stop and contact your care team", "Double the exercises tomorrow"],
          answer: 1,
          why: "Warmth and new swelling are warning signs, not normal soreness. A quick message to your care team is the right move.",
        },
      },
      {
        title: "Ten minutes a day beats one long session",
        body: "Short, daily practice rebuilds strength faster than one long session a week. Missing a day is fine; missing a week sets you back.",
        tip: "Tie your exercises to something you already do every day — after morning tea, or before Maghrib.",
        check: {
          q: "Which plan rebuilds strength best?",
          options: ["One hour every Friday", "Ten minutes every day", "Only when it feels stiff"],
          answer: 1,
          why: "Consistency matters more than intensity for recovery.",
        },
      },
      {
        title: "Measure what you can do",
        image: img("knee-stairs"),
        body: "Track what you can DO — stairs, walking distance, standing time — not just pain. Function often improves before pain fully fades, and that is real progress.",
        check: {
          q: "This week you climbed the stairs without stopping, but the knee still aches a little. Is that progress?",
          options: ["Yes — doing more is real progress", "No — progress means zero pain"],
          answer: 0,
          why: "Function usually improves first. Celebrate it, and keep logging both.",
        },
      },
    ],
  },
  {
    id: "pat-falls",
    audience: "patient",
    match: ["knee", "balance", "fall", "older", "osteo", "frail", "recovery"],
    cover: img("falls-cover"),
    title: "Strong & Steady: Preventing Falls",
    blurb: "Simple changes at home and one exercise that keeps you independent.",
    duration: "10 min",
    lessons: [
      {
        title: "Why falls matter as we age",
        body: "Falls are the most common cause of injury in older adults — and most are preventable. Strong legs, good light and a clear path do most of the work.",
        check: {
          q: "What helps prevent falls the most?",
          options: ["Staying in bed to rest", "Strong legs, good lighting and clear walkways", "Walking faster"],
          answer: 1,
          why: "Strength and a safe home together prevent most falls. Resting too much actually weakens the legs.",
        },
      },
      {
        title: "Make your home fall-safe",
        image: img("falls-home"),
        body: "Add night lights between the bedroom and bathroom, remove loose rugs or fix them with non-slip backing, keep cables out of walkways, and put a grab bar by the toilet and shower.",
        tip: "Walk your usual night-time route with the lights off (carefully, with someone nearby) — anything you'd trip on is the first thing to fix.",
        check: {
          q: "Which of these is a fall risk?",
          options: ["A night light in the hallway", "A loose rug by the bed", "A grab bar in the shower"],
          answer: 1,
          why: "Loose rugs are one of the most common trip hazards. Remove them or add a non-slip backing.",
        },
      },
      {
        title: "Your strength move: chair sit-to-stand",
        image: img("falls-sitstand"),
        video: vid("sit-to-stand"),
        activity: "sit-to-stand",
        body: "Standing up from a chair without using your hands is one of the best predictors of staying independent. Practise it slowly — your Daily Check-in can count your reps with the camera.",
        check: {
          q: "When you sit back down, you should…",
          options: ["Drop quickly into the chair", "Lower yourself slowly and with control"],
          answer: 1,
          why: "Lowering slowly builds strength and protects your joints.",
        },
      },
    ],
  },
  {
    id: "pat-checkin",
    audience: "patient",
    match: [],
    cover: img("checkin-cover"),
    title: "Your Daily Check-in, Explained",
    blurb: "How a 30-second camera scan spots changes early — and its limits.",
    duration: "6 min",
    lessons: [
      {
        title: "What the camera measures",
        body: "Tiny colour changes in your face with each heartbeat let the camera estimate your heart rate and breathing rate. It's a wellness estimate — not a medical device.",
        check: {
          q: "The Daily Check-in result is…",
          options: ["A medical diagnosis", "A wellness estimate to spot changes"],
          answer: 1,
          why: "It helps you and your care team notice changes early. Your doctor makes diagnoses.",
        },
      },
      {
        title: "Get a good reading",
        image: img("checkin-light"),
        body: "Face a window or a lamp, keep your whole face in view, and stay still without talking for 30 seconds. Light behind you is the most common reason for a retry.",
        check: {
          q: "Where should the light come from?",
          options: ["In front of you, onto your face", "Behind you, from a bright window"],
          answer: 0,
          why: "Light on your face gives the camera a clear signal. Light behind you makes your face too dark.",
        },
      },
      {
        title: "Your own usual is what matters",
        body: "Sanadi compares you with your own baseline, not with other people. A steady change over days — like resting heart rate creeping up — is what gets flagged to you and your care team.",
        check: {
          q: "Your heart rate today is 5 beats higher than yesterday, but your two-week trend is steady. Should you worry?",
          options: ["No — one reading varies; the trend is what matters", "Yes — call an ambulance"],
          answer: 0,
          why: "Single readings vary. Sanadi looks at trends over days before flagging anything.",
        },
      },
    ],
  },
  {
    id: "pat-diabetes",
    audience: "patient",
    match: ["diabetes", "sugar", "glucose", "a1c"],
    cover: img("diabetes-cover"),
    title: "Understanding Your Diabetes",
    blurb: "What your numbers mean and the daily choices that change them.",
    duration: "10 min",
    lessons: [
      {
        title: "HbA1c is a movie, not a photo",
        body: "HbA1c shows your average blood sugar over about three months. One bad day won't ruin it; steady habits shape it.",
        check: {
          q: "You had a sweet dessert at a family dinner yesterday. What happens to your HbA1c?",
          options: ["It's ruined for three months", "Very little — it reflects the long-term average"],
          answer: 1,
          why: "HbA1c is a three-month average. Habits matter more than one meal.",
        },
      },
      {
        title: "Build a balanced plate",
        image: img("diabetes-plate"),
        body: "Fill half your plate with vegetables, a quarter with protein like fish or chicken, and a quarter with whole grains like brown rice. Water instead of sugary drinks makes a big difference.",
        tip: "Dates are healthy, but count them — two or three, not a whole bowl.",
        check: {
          q: "What should fill half of your plate?",
          options: ["Rice or bread", "Vegetables", "Meat"],
          answer: 1,
          why: "Vegetables add fibre and nutrients with little effect on blood sugar.",
        },
      },
      {
        title: "Keep taking your medicine when you feel fine",
        body: "High blood sugar rarely hurts today — it does damage quietly over years. Feeling fine is the goal of the medicine, not a sign to stop it. Repeated dizziness or very unusual readings are worth a message today.",
        check: {
          q: "You feel completely fine. Should you skip your diabetes medicine?",
          options: ["Yes, I don't need it today", "No — it's protecting my future health"],
          answer: 1,
          why: "Diabetes damage is silent. Never stop medicine without talking to your doctor.",
        },
      },
    ],
  },
  {
    id: "pat-breathing",
    audience: "patient",
    match: ["stress", "anxiety", "breath", "lung", "asthma", "copd", "heart", "hypertension", "blood pressure"],
    cover: img("breathing-cover"),
    title: "Breathing & Calm",
    blurb: "A simple breathing habit that calms the body — and when it's not enough.",
    duration: "6 min",
    lessons: [
      {
        title: "Why slow breathing works",
        video: vid("breathing"),
        body: "Long, slow breaths out switch on the body's rest response — it's physiology, not a trick. A few minutes can lower tension and slow a racing heart.",
        check: {
          q: "Which part of the breath calms you most?",
          options: ["A long, slow breath out", "Quick breaths in"],
          answer: 0,
          why: "Long exhales activate the body's calming system.",
        },
      },
      {
        title: "Try it now",
        activity: "breathing",
        body: "Follow the circle: breathe in through your nose for 4, hold for 4, and breathe out slowly for 6. Three rounds is enough to feel the difference.",
      },
      {
        title: "Know the limits",
        body: "Breathing exercises help stress and mild breathlessness. Sudden severe shortness of breath, chest pain or blue lips are emergencies — call 999, don't practise.",
        check: {
          q: "You suddenly have chest pain and can't catch your breath. What do you do?",
          options: ["Try the breathing exercise", "Call 999 right away"],
          answer: 1,
          why: "These are emergency signs. Call for help immediately.",
        },
      },
    ],
  },

  // -------------------------------------------------------------- Primary Carers
  {
    id: "care-fundamentals",
    audience: "caregiver",
    match: [],
    cover: img("care-fundamentals"),
    title: "Safe Home Care Fundamentals",
    blurb: "The essentials of caring for a recovering family member at home.",
    duration: "15 min",
    lessons: [
      { title: "Preventing falls at home", image: img("falls-home"), body: "Most home injuries during recovery are falls: clear walking paths, night lights, non-slip mats, and keeping essentials within reach do more than constant supervision.",
        check: { q: "What prevents more falls?", options: ["Watching them every minute", "A safe, well-lit home with clear paths"], answer: 1, why: "Changing the environment protects them even when you're not there." } },
      { title: "Recognising genuine warning signs", body: "Know the difference between expected discomfort and red flags: new confusion, chest pain, one-sided weakness, or breathing difficulty always mean calling for help.",
        check: { q: "Which one is a red flag?", options: ["Mild tiredness after physio", "Sudden weakness on one side"], answer: 1, why: "Sudden one-sided weakness can be a stroke — call 999." } },
      { title: "Helping without taking over", body: "Recovery needs practice. Do things WITH them, not FOR them — independence is a health outcome, not just a preference." },
      { title: "Caring for the carer", body: "Burnout affects care. Schedule real breaks, accept help, and treat your own sleep and health as part of the care plan." },
    ],
  },
  {
    id: "care-dementia",
    audience: "caregiver",
    match: [],
    cover: img("care-dementia"),
    title: "Dementia Care Essentials",
    blurb: "Communication, routines and safety for memory-care families.",
    duration: "15 min",
    lessons: [
      { title: "Communicating past the memory gaps", body: "Short sentences, one question at a time, and joining their reality rather than correcting it reduce distress for everyone.",
        check: { q: "They say it's 1995 and they're waiting for their sister. You…", options: ["Correct them firmly", "Gently join in and redirect"], answer: 1, why: "Correcting causes distress; gentle redirection keeps them calm." } },
      { title: "The power of routine", body: "Consistent meal, walk and sleep times reduce confusion and agitation more reliably than any reminder app." },
      { title: "Wandering and safety", body: "Door alarms, an ID bracelet and a recent photo on hand are basic protections. Plan for wandering before it happens." },
      { title: "Difficult moments", body: "Agitation usually has a trigger: pain, hunger, noise or fear. Look for the unmet need first." },
    ],
  },
  {
    id: "care-meds",
    audience: "caregiver",
    match: [],
    cover: img("care-meds"),
    title: "Medication Safety at Home",
    blurb: "Organising, giving and tracking medicines without mistakes.",
    duration: "12 min",
    lessons: [
      { title: "The five rights", body: "Right person, right medicine, right dose, right time, right way. A weekly pill organiser filled once a week prevents most mix-ups." },
      { title: "Missed doses", body: "If a dose is missed, check the leaflet or ask the pharmacist — never double up unless told to.",
        check: { q: "A morning dose was missed and it's now evening. You should…", options: ["Give two doses now", "Check the leaflet or ask the pharmacist"], answer: 1, why: "Doubling up can be dangerous for many medicines." } },
      { title: "Side effects to report", body: "New dizziness, rash, confusion or stomach bleeding signs should be reported the same day." },
    ],
  },

  // --------------------------------------------------------------- clinicians
  {
    id: "prov-diabetes",
    audience: "provider",
    match: [],
    cover: img("prov-diabetes"),
    title: "Advanced Diabetes Management",
    blurb: "Glycaemic targets, adherence coaching and escalation criteria.",
    duration: "45 min",
    lessons: [
      { title: "Reading the whole picture", body: "A single HbA1c hides variability. Combine lab trends with day-by-day dose logs to tell a control problem from an adherence problem." },
      { title: "The adherence conversation that works", body: "Ask about barriers before results: cost, side effects, routine. Treating the reason beats repeating the instruction." },
      { title: "When to escalate therapy", body: "Persistent readings above target for 3+ months despite good adherence is a therapy problem. Review options systematically." },
      { title: "Using AI summaries responsibly", body: "AI pre-visit briefings save time but never replace review of source data. Verify every flagged value before acting." },
    ],
  },
  {
    id: "prov-telehealth",
    audience: "provider",
    match: [],
    cover: img("prov-telehealth"),
    title: "Telehealth Best Practices",
    blurb: "Running effective, safe and warm video consultations.",
    duration: "30 min",
    lessons: [
      { title: "Setting up the visit", body: "Confirm identity, location and a fallback phone number at the start of every video visit." },
      { title: "The remote examination", body: "You can see gait, breathing effort, the home environment and medication bottles on camera. Ask the patient to show, not just tell." },
      { title: "Knowing when video is not enough", body: "Chest pain, acute neurological signs, or anything needing palpation ends the video visit with a clear in-person or emergency plan." },
    ],
  },
  {
    id: "prov-ai",
    audience: "provider",
    match: [],
    cover: img("prov-ai"),
    title: "AI in Clinical Decision Support",
    blurb: "What AI triage can and cannot tell you — and how to stay in charge.",
    duration: "40 min",
    lessons: [
      { title: "Rule-based vs generative signals", body: "Risk scores computed from data are reproducible and auditable. Generative summaries are helpful but probabilistic." },
      { title: "Automation bias", body: "The most dangerous AI output is the plausible one. Check one source value per AI claim before acting." },
      { title: "Privacy boundaries", body: "AI should only see the minimum data needed. Ask: what leaves the device, what is retained, who can retrieve it?" },
      { title: "Explaining AI to patients", body: "Patients trust AI more when its role is explicit: 'A system flagged your trend; I reviewed it.'" },
    ],
  },
];

/** Courses for this person: only their role's courses, best matches first. */
export function coursesFor(user) {
  const role = user?.role || "patient";
  const conditions = (user?.conditions || "").toLowerCase();
  const score = (c) => c.match.filter((k) => conditions.includes(k)).length;
  return COURSES
    .filter((c) => c.audience === role)
    .map((c, i) => ({ ...c, score: score(c), order: i }))
    .sort((a, b) => b.score - a.score || a.order - b.order);
}
