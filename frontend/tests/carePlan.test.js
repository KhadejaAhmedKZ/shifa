import test from "node:test";
import assert from "node:assert/strict";
import { partitionActions, statusLabel } from "../src/utils/carePlan.js";
const draft = { id: 7, status: "pending" };
const shared = { ...draft, status: "done", tracking: "shared" };
test("old plan previews give way to the server's actual decision", () => {
  const {current, waiting, history} = partitionActions([draft, draft], [shared, { ...draft, id: 8 }]);
  assert.deepEqual(current, [shared]);
  assert.deepEqual(waiting.map(a => a.id), [8]);
  assert.equal(history.length, 0);
});
test("delivery, acknowledgement and clinical resolution stay distinct", () => {
  assert.equal(statusLabel(shared), "Waiting for doctor");
  assert.equal(statusLabel({...shared, tracking:"acknowledged"}), "Acknowledged");
  assert.equal(statusLabel({...shared, tracking:"resolved"}), "Reviewed");
  assert.equal(statusLabel({...shared, tracking:"unverified"}), "Unable to verify");
});
test("unsuccessful and declined actions are never marked done", () => {
  assert.equal(statusLabel({...draft, status:"failed"}), "Not completed");
  assert.equal(statusLabel({...draft, status:"declined"}), "Declined");
});
test("decision history survives reopening even without a current plan", () => {
  assert.deepEqual(partitionActions([], [shared, draft]), {current:[], waiting:[draft], history:[shared]});
});
