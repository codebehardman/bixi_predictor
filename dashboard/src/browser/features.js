// The same features as features/build.py, for one moment. test/parity.test.js checks them against Python.

const STEP_S = 600;
const TREND_STEPS = { 10: 1, 30: 3, 60: 6 }; // minutes back -> steps back
export const HISTORY_S = 7 * STEP_S;
const MIN_REPORTED_S = 1_577_836_800; // the feed uses 0 and 86400 for "never reported"
const SLOTS_PER_DAY = 144;

// Stations a rider can use, by id.
export function usableStations(feed) {
  return new Map(
    feed.data.stations
      .filter(
        (s) =>
          s.is_installed &&
          s.is_renting &&
          s.is_returning &&
          s.last_reported >= MIN_REPORTED_S &&
          s.num_bikes_available + s.num_docks_available > 0,
      )
      .map((s) => [
        s.station_id,
        {
          bikes: s.num_bikes_available,
          ebikes: s.num_ebikes_available,
          docks: s.num_docks_available,
          reported: s.last_reported,
        },
      ]),
  );
}

export function nearMontreal({ lat, lon }, { downtown, max_km }) {
  const north = (lat - downtown[0]) * 111.2;
  const east = (lon - downtown[1]) * 111.2 * Math.cos((downtown[0] * Math.PI) / 180);
  return Math.hypot(north, east) <= max_km;
}

const clock = new Intl.DateTimeFormat("en-CA", {
  timeZone: "America/Toronto",
  hourCycle: "h23",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
});

// Montreal's date and time, whatever the visitor's own time zone is.
export function montrealTime(seconds) {
  const p = Object.fromEntries(clock.formatToParts(seconds * 1000).map(({ type, value }) => [type, value]));
  const date = `${p.year}-${p.month}-${p.day}`;
  return {
    date,
    month: Number(p.month),
    hour: Number(p.hour),
    minute: Number(p.minute),
    weekday: (new Date(`${date}T00:00Z`).getUTCDay() + 6) % 7, // Monday is 0, as in pandas
  };
}

// The newest snapshot known `steps` steps before `now`, if it was less than one step old then.
function snapshotBefore(snapshots, now, steps) {
  const at = now - steps * STEP_S;
  return snapshots.findLast((s) => s.at <= at && s.at > at - STEP_S)?.stations;
}

// Rows of features for the newest snapshot: [{ id, row }].
// snapshots: [{ at, stations }], oldest first. weather: [temp_c, precip_mm, wind_kmh].
export function buildFeatures({ snapshots, places, weather, flow, info }) {
  const { at: now, stations } = snapshots.at(-1);
  const local = montrealTime(now);
  const angle = (2 * Math.PI * (local.hour + local.minute / 60)) / 24;
  const weekend = local.weekday >= 5;
  const slot = local.hour * 6 + Math.floor(local.minute / 10);
  const before = Object.fromEntries(
    Object.entries(TREND_STEPS).map(([minutes, steps]) => [minutes, snapshotBefore(snapshots, now, steps)]),
  );
  const flowIndex = new Map(info.flow_stations.map((id, i) => [id, i]));
  const usual = (kind, id) => {
    const i = flowIndex.get(id);
    if (i === undefined) return NaN;
    return flow[(((kind * flowIndex.size + i) * 2 + Number(weekend)) * SLOTS_PER_DAY) + slot];
  };

  const rows = [];
  for (const [id, s] of stations) {
    const place = places.get(id);
    if (!place) continue;
    const change = (minutes) => s.bikes - (before[minutes]?.get(id)?.bikes ?? NaN);
    const departures = usual(0, id);
    const arrivals = usual(1, id);
    const values = {
      bikes: s.bikes,
      ebikes: s.ebikes,
      docks: s.docks,
      bike_share: s.bikes / (s.bikes + s.docks),
      report_age_min: (now - s.reported) / 60,
      bikes_change_10: change(10),
      bikes_change_30: change(30),
      bikes_change_60: change(60),
      hour_sin: Math.sin(angle),
      hour_cos: Math.cos(angle),
      weekday: local.weekday,
      is_weekend: weekend,
      is_holiday: info.holidays.includes(local.date),
      temp_c: weather[0],
      precip_mm: weather[1],
      wind_kmh: weather[2],
      usual_departures_30: departures,
      usual_arrivals_30: arrivals,
      usual_net_30: arrivals - departures,
      lat: place.lat,
      lon: place.lon,
    };
    rows.push({ id, row: Float32Array.from(info.features, (name) => values[name]) });
  }
  return rows;
}

// The same rule as status() in api/main.py.
export function status({ bikes, docks, empty_in_30, full_in_30 }, warnAt) {
  if (bikes === 0) return "empty";
  if (docks === 0) return "full";
  const empty = empty_in_30 / warnAt.empty_in_30;
  const full = full_in_30 / warnAt.full_in_30;
  if (Math.max(empty, full) < 1) return "ok";
  return empty >= full ? "soon_empty" : "soon_full";
}
