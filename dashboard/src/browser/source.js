// The map's data without a server: live feeds from BIXI and Open-Meteo, and the model run on this page.
// It gives the same answers as src/server.js, which asks the API.

import { buildFeatures, HISTORY_S, montrealTime, nearMontreal, status, usableStations } from "./features.js";
import { gunzip, predict, readTrees } from "./model.js";
import { remember } from "./remember.js";

const FEED = "https://gbfs.velobixi.com/gbfs/en";
const WEATHER = "https://archive-api.open-meteo.com/v1/archive"; // the source the model was trained on
const FIELDS = ["temperature_2m", "precipitation", "wind_speed_10m"];
const MODEL = `${import.meta.env.BASE_URL}model`;
const HOUR_MS = 3_600_000;
const NO_WEATHER = [NaN, NaN, NaN]; // the model accepts unknown values

const snapshots = []; // what this tab has seen; the trends grow more complete during the first hour
const history = new Map();
let latest = new Map();

async function getJson(url) {
  const reply = await fetch(url, { signal: AbortSignal.timeout(15_000) });
  if (!reply.ok) throw new Error(`${url}: ${reply.status}`);
  return reply.json();
}

const getModel = remember(async () => {
  const [info, empty, full] = await Promise.all([
    getJson(`${MODEL}/info.json`),
    ...["empty_in_30", "full_in_30"].map(async (t) => readTrees(await gunzip(await fetch(`${MODEL}/${t}.bin.gz`)))),
  ]);
  return { info, empty, full };
});

const getFlow = remember(async (month) => new Float32Array(await gunzip(await fetch(`${MODEL}/flow-${month}.bin.gz`))));

// Asked again each hour, because stations open, close and move.
const getPlaces = remember(async () => {
  const [{ info }, feed] = await Promise.all([getModel(), getJson(`${FEED}/station_information.json`)]);
  return new Map(feed.data.stations.filter((s) => nearMontreal(s, info)).map((s) => [s.station_id, s]));
});

const getWeather = remember(async (hour) => {
  const [latitude, longitude] = (await getModel()).info.downtown;
  const time = new Date(hour * HOUR_MS).toISOString();
  const day = time.slice(0, 10);
  const query = new URLSearchParams({
    latitude,
    longitude,
    start_date: day,
    end_date: day,
    hourly: FIELDS.join(","),
    timezone: "UTC",
  });
  const { hourly } = await getJson(`${WEATHER}?${query}`);
  const i = hourly.time.indexOf(time.slice(0, 16));
  return FIELDS.map((field) => hourly[field][i] ?? NaN);
});

export async function getStations() {
  const { info, empty, full } = await getModel();
  const feed = await getJson(`${FEED}/station_status.json`);
  const at = feed.last_updated;
  const hour = Math.floor((at * 1000) / HOUR_MS);
  const [places, flow, weather] = await Promise.all([
    getPlaces(hour),
    getFlow(montrealTime(at).month),
    getWeather(hour).catch(() => NO_WEATHER),
  ]);

  if (!(snapshots.at(-1)?.at >= at)) snapshots.push({ at, stations: usableStations(feed) });
  while (snapshots[0].at <= at - HISTORY_S) snapshots.shift();

  const newest = snapshots.at(-1);
  const predictedAt = new Date(newest.at * 1000).toISOString();
  const stations = buildFeatures({ snapshots, places, weather, flow, info }).map(({ id, row }) => {
    const { bikes, ebikes, docks } = newest.stations.get(id);
    const { name, lat, lon } = places.get(id);
    const now = { bikes, ebikes, docks, empty_in_30: predict(empty, row), full_in_30: predict(full, row) };
    const seen = history.get(id) ?? [];
    if (seen.at(-1)?.at !== predictedAt) history.set(id, [...seen.slice(-180), { at: predictedAt, ...now }]);
    return { id, name, lat, lon, ...now, status: status(now, info.warn_at) };
  });
  latest = new Map(stations.map((s) => [s.id, s]));
  return { predicted_at: predictedAt, model_version: info.version, stations };
}

export async function getStation(id) {
  const now = latest.get(id) ?? null;
  const seen = history.get(id) ?? [];
  if (now) return { id, name: now.name, now, history: seen };
  const place = (await getPlaces(Math.floor(Date.now() / HOUR_MS))).get(id);
  if (!place) throw new Error("unknown station");
  return { id, name: place.name, now: null, history: seen };
}
