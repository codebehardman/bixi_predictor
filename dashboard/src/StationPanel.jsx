import { useEffect, useState } from "react";

const time = (iso) =>
  new Date(iso).toLocaleTimeString("en-CA", { hour: "numeric", minute: "2-digit", timeZone: "America/Toronto" });
const percent = (p) => (p > 0 && p < 0.01 ? "under 1%" : `${Math.round(p * 100)}%`);

export default function StationPanel({ id, updated, onClose }) {
  const [station, setStation] = useState(null);
  const [failed, setFailed] = useState(false);

  // Runs again when the map gets new predictions.
  useEffect(() => {
    let current = true; // ignore a slow reply for a station that is no longer selected
    setStation((s) => (s?.id === id ? s : null));
    setFailed(false);
    fetch(`/stations/${encodeURIComponent(id)}`)
      .then((r) => (r.ok ? r.json() : Promise.reject(r.status)))
      .then((s) => current && setStation(s))
      .catch(() => current && setFailed(true));
    return () => {
      current = false;
    };
  }, [id, updated]);

  return (
    <section className="card station" aria-live="polite">
      <button className="close" onClick={onClose} aria-label="Close station">
        ×
      </button>
      {!station && <p>{failed ? "Can't load this station. Try again in a minute." : "Loading station…"}</p>}
      {station && (
        <>
          <h2>{station.name}</h2>
          {station.now ? <Now now={station.now} /> : <p className="warning">No live data for this station.</p>}
          <BikesChart rows={station.history} />
        </>
      )}
    </section>
  );
}

function Now({ now }) {
  return (
    <>
      <p>
        <b>{now.bikes}</b> {now.bikes === 1 ? "bike" : "bikes"} ({now.ebikes} electric), <b>{now.docks}</b> free{" "}
        {now.docks === 1 ? "dock" : "docks"}
      </p>
      <h3>Chance in 30 minutes</h3>
      <dl>
        <dt>No bikes</dt>
        <dd>{percent(now.empty_in_30)}</dd>
        <dt>No docks</dt>
        <dd>{percent(now.full_in_30)}</dd>
      </dl>
    </>
  );
}

function BikesChart({ rows }) {
  if (rows.length < 2) return null;
  const [W, H] = [240, 56];
  const start = new Date(rows[0].at);
  const span = new Date(rows.at(-1).at) - start;
  const top = Math.max(...rows.map((r) => r.bikes), 1);
  const x = (r) => ((new Date(r.at) - start) / span) * W;
  const y = (r) => H - (r.bikes / top) * H;
  // A step line: the count holds until the next report.
  const path = rows.map((r, i) => (i ? `H${x(r)}V${y(r)}` : `M${x(r)},${y(r)}`)).join("");
  return (
    <figure>
      <figcaption>Bikes, highest {top}</figcaption>
      <svg viewBox={`-2 -2 ${W + 4} ${H + 4}`} role="img" aria-label={`Bikes since ${time(rows[0].at)}`}>
        <line x1="0" x2={W} y1={H} y2={H} />
        <path d={path} />
      </svg>
      <div className="axis">
        <span>{time(rows[0].at)}</span>
        <span>{time(rows.at(-1).at)}</span>
      </div>
    </figure>
  );
}
