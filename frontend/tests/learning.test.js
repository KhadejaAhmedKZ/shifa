// Learning Hub: people only see their own role's courses, best matches first,
// and every picture / video a lesson points at really exists.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { COURSES, coursesFor } from "../src/data/courses.js";

const PUBLIC = path.resolve(import.meta.dirname, "../public");
const fileFor = (url) => path.join(PUBLIC, url.replace(/^\//, ""));

test("patients never see clinician or carer courses", () => {
  for (const role of ["patient", "caregiver", "provider"]) {
    const list = coursesFor({ role, conditions: "" });
    assert.ok(list.length >= 3, `${role} has courses`);
    assert.ok(list.every((c) => c.audience === role), `${role} only sees ${role} courses`);
  }
});

test("courses that match your conditions come first", () => {
  assert.equal(coursesFor({ role: "patient", conditions: "Type 2 diabetes" })[0].id, "pat-diabetes");
  assert.equal(coursesFor({ role: "patient", conditions: "Knee replacement rehab" })[0].id, "pat-knee");
});

test("every cover, lesson image and video file exists", () => {
  const missing = [];
  for (const c of COURSES) {
    for (const url of [c.cover, ...c.lessons.flatMap((l) => [l.image, l.video])].filter(Boolean)) {
      if (!fs.existsSync(fileFor(url))) missing.push(`${c.id}: ${url}`);
    }
  }
  assert.deepEqual(missing, []);
});

test("every knowledge check has a valid answer and an explanation", () => {
  for (const c of COURSES) for (const l of c.lessons) {
    if (!l.check) continue;
    assert.ok(l.check.answer >= 0 && l.check.answer < l.check.options.length, `${c.id}: ${l.title}`);
    assert.ok(l.check.why, `${c.id}: ${l.title} explains the answer`);
  }
});

test("body map figures exist for both sexes and sides", () => {
  for (const f of ["female-front", "female-back", "male-front", "male-back"]) {
    assert.ok(fs.existsSync(path.join(PUBLIC, "body", `${f}.webp`)), f);
  }
});
