import { test } from "node:test";
import assert from "node:assert/strict";
import { PASSWORD_MIN, PASSWORD_MAX, passwordHint, cleanCode } from "../src/utils/passwordRules.js";

test("matches the server's NIST length rule", () => {
  assert.equal(PASSWORD_MIN, 15);
  assert.equal(PASSWORD_MAX, 128);
  assert.match(passwordHint("short"), /at least 15/);
  assert.equal(passwordHint("a quiet walk at dawn"), "");
  assert.match(passwordHint("x".repeat(129)), /at most 128/);
});

test("authenticator codes keep six digits only", () => {
  assert.equal(cleanCode("12 34-56 78"), "123456");
  assert.equal(cleanCode("abc"), "");
});
