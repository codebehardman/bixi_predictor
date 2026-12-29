import assert from "node:assert/strict";
import test from "node:test";

import { placeLabels, plain, searchStations } from "../src/search.js";

const stations = [
  { id: "1", name: "Métro Mont-Royal (Utilités publiques / Rivard)" },
  { id: "2", name: "du Mont-Royal / Clark" },
  { id: "3", name: "Clark / Ontario" },
];
const ids = (query) => searchStations(stations, query).map((s) => s.id);

test("search ignores accents, case and punctuation", () => {
  assert.equal(plain("Métro Mont-Royal"), "metro mont royal");
  assert.deepEqual(ids("METRO mont royal"), ["1"]);
});

test("search finds words in any order, and puts names that start with it first", () => {
  assert.deepEqual(ids("ontario clark"), ["3"]);
  assert.deepEqual(ids("clark"), ["3", "2"]);
});

test("an empty or unknown search finds nothing", () => {
  assert.deepEqual(ids("  "), []);
  assert.deepEqual(ids("-"), []);
  assert.deepEqual(ids("vancouver"), []);
});

test("labels that would overlap are left out, and the first one wins", () => {
  const label = (id, x, y) => ({ id, x, y, text: "Clark / Ontario" });
  const kept = placeLabels([label("a", 100, 100), label("b", 140, 105), label("c", 400, 100), label("d", 100, 200)]);
  assert.deepEqual(kept.map((k) => k.id), ["a", "c", "d"]);
});
