# Sanadi care team demo

## The 60-second pitch

“Sara is recovering from knee surgery. She wants to get ready for her next appointment. Sanad finds her existing visit and checks her medicine logs, pain scores, rehab sessions and lab flags. Sara can edit what the doctor sees. She can ask Omar for a reminder without sharing her clinical summary. Now watch what happens after she approves the brief.”

1. Sign in as **Sara**. Open **Care Coordinator**, select **Recovery**, then **Prepare my next visit**. Open **How the team worked**. Explain one handoff using the actual numbers on screen.
2. Change one line in the brief. Choose **Share brief**. Decline the separate family message with **Not now**. Show **Waiting for doctor**.
3. In a separate browser profile or private window, sign in as **Dr. Layla**. Open **Appointment Queue** and select **Acknowledge brief** on Sara’s visit. Reload the queue if it was already open.
4. On Sara’s screen choose **Check status**. Point to **Acknowledged**. This confirms receipt only. It does not mean the clinician has reviewed a treatment plan.

**Closing line** — “We can show who checked the record, what Sara approved, and what the doctor actually received.”

## Two questions for a live model

- “I keep missing my evening pills. Compare the last two weeks, check which medicines have a reference page and prepare questions for my next visit.”
- “Did my doctor acknowledge my brief? Check the record before answering.”

A second run can reuse a draft or show the current receipt. If the next visit changes before approval, the old preview fails. The coordinator rechecks the schedule and prepares a new plan for approval. With no upcoming visit, the first step is a proposed time. Once confirmed, the coordinator checks the updated schedule and prepares the handoff.

## Rehearsal on a Mac

Use the included **Sanadi-Demo.command** from the project folder. It reuses the project's Python environment and serves the prebuilt site at [the local demo](http://127.0.0.1:8188). The default mode uses local record checks with no AI keys. The demo database is temporary and resets on restart. Stop with Control+C.

For a normal clone, create a Python 3.12 or 3.13 virtual environment in `.venv`, install `requirements.txt`, then run `npm ci --prefix frontend` and `VERCEL=1 npm run build --prefix frontend`. To use configured model providers, run `./Sanadi-Demo.command --online` in Terminal. This can spend credits. The launcher uses a local project environment file or the original shifa checkout. Keep all secrets outside Git. Use synthetic records only.

## What actually runs

- A rules-based safety screen can interrupt a turn before any model call. Emergency notifications are simulated in-app messages. No ambulance is dispatched.
- The orchestrator selects read-only specialists by topic and record findings. Missed doses can trigger a family permission check. Pain history can trigger trend and rehab reviews. Flagged labs can trigger a scheduling check. A specialist failure is reported explicitly.
- The medication specialist compares two seven-day windows of recorded doses for active medicines. Missing data stays unknown. Library coverage is not a comprehensive interaction check.
- With credentials, Claude or Gemini can ask for additional specialist evidence, search the curated library, propose actions, and read back outcomes. The loop allows up to eight rounds per provider. Local visit preparation uses the same record tools without a generative model. Optional parallel model suggestions are off by default.
- Sanadi writes bookings and notifications to its own demo database. There is no hospital calendar, pharmacy, SMS or external health record connection. Provider accounts share the simulated queue. The queue shows the next 14 days.
- The 41-question scorecard was re-run on this version on 12 Dec 2026 (Gemini): 41/41 questions, 72/72 checks. It is shown at `/scorecard`. Run `python -m unittest discover -s backend/tests -t .` and `npm test --prefix frontend` for repeatable checks. The separate live-model evaluation uses credits and requires explicit configuration. These tests establish software behaviour only. Clinical review remains necessary.
