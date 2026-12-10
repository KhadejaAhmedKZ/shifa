// Health Library: the frontend copy matches the backend library, every topic has a
// sensible category, and search finds what people type.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { CATEGORIES, categoryOf, orgOf, searchTopics } from "../src/data/libraryCategories.js";

const root = path.resolve(import.meta.dirname, "..");
const front = JSON.parse(fs.readFileSync(path.join(root, "src/data/healthLibrary.json"), "utf8")).entries;
const back = JSON.parse(fs.readFileSync(path.join(root, "../backend/data/medical_guidance.json"), "utf8")).entries;
const byId = Object.fromEntries(front.map((e) => [e.id, e]));

test("frontend library is an exact copy of the backend library", () => {
  assert.deepEqual(front, back, "run the copy step: backend/data/medical_guidance.json -> frontend/src/data/healthLibrary.json");
});

test("library is big and every video is a real YouTube id", () => {
  assert.ok(front.length >= 50);
  const vids = new Set(front.flatMap((e) => (e.videos || []).map((v) => v.id)));
  assert.ok(vids.size >= 50);
  for (const id of vids) assert.match(id, /^[A-Za-z0-9_-]{11}$/);
  for (const e of front) assert.match(e.source, /^https:\/\//);
});

test("topics land in the right category", () => {
  const expect = { "nhs-stroke": "emergency", "nhs-sepsis": "emergency", "nhs-af": "heart", "nhs-angina": "heart",
    "nhs-hypo": "diabetes", "nhs-warfarin": "medicines", "nhs-dementia": "mind", "nhs-gout": "move",
    "nhs-glaucoma": "senses", "nhs-copd": "lungs", "nhs-eatwell": "everyday" };
  for (const [id, cat] of Object.entries(expect)) assert.equal(categoryOf(byId[id]).id, cat, id);
  const ids = new Set(CATEGORIES.map((c) => c.id));
  for (const e of front) assert.ok(ids.has(categoryOf(e).id));
});

test("search ranks the obvious topic first", () => {
  assert.equal(searchTopics(front, "warfarin")[0].id, "nhs-warfarin");
  assert.equal(searchTopics(front, "Stroke")[0].id, "nhs-stroke");
  assert.equal(searchTopics(front, "").length, front.length);
  assert.equal(searchTopics(front, "zzzz").length, 0);
});

test("organisation badges", () => {
  assert.equal(orgOf(byId["nhs-af"]).name, "NHS");
  assert.equal(orgOf(byId["who-healthy-diet"]).name, "WHO");
});
