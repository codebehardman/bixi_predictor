// The JavaScript features and trees must give the answers Python gave (written by models/export_web.py).
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { gunzipSync } from "node:zlib";

import { buildFeatures, montrealTime, nearMontreal, status, usableStations } from "../src/browser/features.js";
import { predict, readTrees } from "../src/browser/model.js";

const file = (name) => new URL(`../public/model/${name}`, import.meta.url);
const unzip = (name) => new Uint8Array(gunzipSync(readFileSync(file(name)))).buffer;
const info = JSON.parse(readFileSync(file("info.json")));
const models = ["empty_in_30", "full_in_30"].map((t) => readTrees(unzip(`${t}.bin.gz`)));
const cases = JSON.parse(readFileSync(new URL("parity.json", import.meta.url)));

for (const { feeds, stations, weather, expected } of cases) {
  const at = feeds.at(-1).last_updated;
  test(`same features and chances as Python at ${new Date(at * 1000).toISOString()}`, () => {
    const rows = buildFeatures({
      snapshots: feeds.map((f) => ({ at: f.last_updated, stations: usableStations(f) })),
      places: new Map(stations.map((s) => [s.station_id, s])),
      weather,
      flow: new Float32Array(unzip(`flow-${montrealTime(at).month}.bin.gz`)),
      info,
    });
    assert.deepEqual(rows.map((r) => r.id).sort(), Object.keys(expected).sort());
    for (const { id, row } of rows) {
      const { features, chances } = expected[id];
      info.features.forEach((name, i) => {
        const want = features[i] ?? NaN;
        const same = Object.is(row[i], want) || Math.abs(row[i] - want) <= 1e-6;
        assert.ok(same, `${name} of station ${id}: ${row[i]}, Python has ${want}`);
      });
      models.forEach((model, i) => {
        const got = predict(model, row);
        assert.ok(Math.abs(got - chances[i]) < 1e-5, `chance ${i} of station ${id}: ${got}, Python has ${chances[i]}`);
      });
    }
  });
}

test("Montreal's clock is used in summer and winter", () => {
  const at = (iso) => montrealTime(Date.parse(iso) / 1000);
  assert.deepEqual(at("2026-07-05T03:15Z"), { date: "2026-07-04", month: 7, hour: 23, minute: 15, weekday: 5 });
  assert.deepEqual(at("2027-01-01T05:00Z"), { date: "2027-01-01", month: 1, hour: 0, minute: 0, weekday: 4 });
});

test("stations far from Montreal are left out", () => {
  assert.ok(nearMontreal({ lat: 45.55, lon: -73.6 }, info));
  assert.ok(!nearMontreal({ lat: 45.4, lon: -71.9 }, info)); // Sherbrooke
  assert.ok(!nearMontreal({ lat: 0, lon: 0 }, info)); // BIXI test entry
});

test("status follows the same rule as the API", () => {
  const warnAt = { empty_in_30: 0.2, full_in_30: 0.1 };
  const is = (bikes, docks, empty_in_30, full_in_30) => status({ bikes, docks, empty_in_30, full_in_30 }, warnAt);
  assert.equal(is(0, 5, 0.9, 0), "empty");
  assert.equal(is(5, 0, 0, 0.9), "full");
  assert.equal(is(2, 5, 0.3, 0.05), "soon_empty");
  assert.equal(is(2, 5, 0.3, 0.2), "soon_full"); // further past its own warning level
  assert.equal(is(5, 5, 0.1, 0.05), "ok");
});
