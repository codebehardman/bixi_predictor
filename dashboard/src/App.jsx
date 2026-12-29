import { useCallback, useEffect, useState } from "react";
import { CircleMarker, MapContainer, TileLayer, ZoomControl } from "react-leaflet";

import { getStations } from "#source";

import Labels from "./Labels.jsx";
import Search from "./Search.jsx";
import StationPanel from "./StationPanel.jsx";
import { STATUSES } from "./statuses.js";

const MONTREAL = [45.515, -73.585];
const CLOSE_ZOOM = 16;
const RELOAD_MS = 60_000;
const STALE_MIN = 10;

export default function App() {
  const [data, setData] = useState(null);
  const [failed, setFailed] = useState(false);
  const [hidden, setHidden] = useState([]);
  const [selected, setSelected] = useState(null);
  const [now, setNow] = useState(Date.now());
  const [map, setMap] = useState(null);

  const load = useCallback(async () => {
    try {
      setData(await getStations());
      setFailed(false);
    } catch (error) {
      console.error(error);
      setFailed(true); // keep the last map on screen
    }
    setNow(Date.now());
  }, []);

  useEffect(() => {
    load();
    const timer = setInterval(load, RELOAD_MS);
    return () => clearInterval(timer);
  }, [load]);

  const stations = data?.stations ?? [];
  const toggle = (key) =>
    setHidden((h) => (h.includes(key) ? h.filter((k) => k !== key) : [...h, key]));

  // Quiet stations are drawn first, so the ones that need attention end up on top.
  const drawn = Object.keys(STATUSES)
    .reverse()
    .filter((key) => !hidden.includes(key))
    .flatMap((key) => stations.filter((s) => s.status === key));

  const find = (station) => {
    setHidden((h) => h.filter((k) => k !== station.status)); // or the station found could be invisible
    setSelected(station.id);
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    map?.flyTo([station.lat, station.lon], Math.max(map.getZoom(), CLOSE_ZOOM), { duration: 0.8, animate: !still });
  };

  const chosen = stations.find((s) => s.id === selected);

  return (
    <>
      <MapContainer ref={setMap} center={MONTREAL} zoom={13} preferCanvas zoomControl={false}>
        <ZoomControl position="topright" />
        <TileLayer
          url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
          maxZoom={19}
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> · Data: <a href="https://bixi.com/en/open-data">BIXI Montréal</a>, <a href="https://open-meteo.com">Open-Meteo</a> · <a href="https://github.com/codebehardman/bixi_predictor">Code</a>'
        />
        {drawn.map((s) => (
          <CircleMarker
            key={`${s.id}-${s.status}`}
            center={[s.lat, s.lon]}
            {...STATUSES[s.status].marker}
            eventHandlers={{ click: () => setSelected(s.id) }}
          />
        ))}
        {chosen && (
          <CircleMarker
            key={`chosen-${chosen.id}`}
            center={[chosen.lat, chosen.lon]}
            radius={13}
            color="#17211c"
            weight={2}
            fill={false}
            interactive={false}
          />
        )}
        {/* The ones that need attention get their label first when there is not room for all. */}
        <Labels stations={drawn.toReversed()} first={selected} />
      </MapContainer>

      <section className="card summary">
        <h1>BIXI in 30 minutes</h1>
        <Freshness data={data} failed={failed} now={now} />
        <Search stations={stations} onPick={find} />
        <ul className="legend">
          {Object.entries(STATUSES).map(([key, { label, marker }]) => (
            <li key={key}>
              <button aria-pressed={!hidden.includes(key)} onClick={() => toggle(key)}>
                <Dot marker={marker} />
                <span>{label}</span>
                <b>{stations.filter((s) => s.status === key).length}</b>
              </button>
            </li>
          ))}
        </ul>
      </section>

      {selected && (
        <StationPanel id={selected} updated={data?.predicted_at} onClose={() => setSelected(null)} />
      )}
    </>
  );
}

function Freshness({ data, failed, now }) {
  if (!data) return <p>{failed ? "Can't get live data. Trying again." : "Loading stations…"}</p>;
  if (!data.predicted_at) return <p className="warning">No predictions yet.</p>;
  const minutes = Math.max(0, Math.round((now - new Date(data.predicted_at)) / 60_000));
  if (failed || minutes >= STALE_MIN)
    return <p className="warning">Not live: this is from {minutes} minutes ago.</p>;
  return <p>{minutes < 1 ? "Updated just now" : `Updated ${minutes} min ago`}</p>;
}

function Dot({ marker }) {
  return (
    <svg width="20" height="20" viewBox="-10 -10 20 20" aria-hidden="true">
      <circle
        r={marker.radius}
        fill={marker.fillColor}
        fillOpacity={marker.fillOpacity}
        stroke={marker.color}
        strokeWidth={marker.weight}
      />
    </svg>
  );
}
