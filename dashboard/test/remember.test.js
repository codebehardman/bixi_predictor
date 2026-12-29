import assert from "node:assert/strict";
import test from "node:test";

import { remember } from "../src/browser/remember.js";

test("an answer is loaded once per key, also when there is no key", async () => {
  let loads = 0;
  const get = remember(async (key) => `${key} ${++loads}`);
  assert.equal(await get(), "undefined 1");
  assert.equal(await get(), "undefined 1");
  assert.equal(await get(5), "5 2");
});

test("a failure is not remembered", async () => {
  let loads = 0;
  const get = remember(async () => {
    if (++loads === 1) throw new Error("no network");
    return "fine";
  });
  await assert.rejects(get());
  assert.equal(await get(), "fine");
});
