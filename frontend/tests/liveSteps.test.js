// Unit tests for folding the care agent's live events into steps. Run with:  npm test
import test from "node:test";
import assert from "node:assert/strict";
import { reduceLive } from "../src/utils/liveSteps.js";

const play = (events) => events.reduce(reduceLive, { items: [] });

test("a running tool turns into a finished step", () => {
  const st = play([
    { type: "thinking", text: "Reading your question" },
    { type: "tool", state: "running", i: 0, icon: "💊", text: "Checking your medicines" },
  ]);
  assert.equal(st.items[0].done, false);
  assert.equal(st.thinking, null);
  const done = reduceLive(st, { type: "tool", state: "done", i: 0, step: { icon: "💊", title: "Checked your medicines", detail: "3 active", kind: "review" } });
  assert.deepEqual(done.items[0], { done: true, icon: "💊", text: "Checked your medicines", detail: "3 active", kind: "review" });
});

test("thinking shows between tool rounds and steps keep their order", () => {
  const st = play([
    { type: "tool", state: "running", i: 0, icon: "💊", text: "Checking" },
    { type: "tool", state: "done", i: 0, step: { icon: "💊", title: "A", detail: "", kind: "review" } },
    { type: "tool", state: "running", i: 1, icon: "📚", text: "Searching" },
    { type: "tool", state: "done", i: 1, step: { icon: "📚", title: "B", detail: "", kind: "evidence" } },
    { type: "thinking", text: "Reading what I found" },
  ]);
  assert.deepEqual(st.items.map((s) => s.text), ["A", "B"]);
  assert.equal(st.thinking, "Reading what I found");
});

test("unknown events change nothing", () => {
  const st = play([{ type: "tool", state: "running", i: 0, icon: "x", text: "y" }]);
  assert.equal(reduceLive(st, { type: "other" }), st);
});
