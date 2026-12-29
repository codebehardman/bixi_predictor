import { useState } from "react";
import { Marker, useMap, useMapEvents } from "react-leaflet";
import { divIcon } from "leaflet";

import { placeLabels } from "./search.js";

const FROM_ZOOM = 15;

// Station names and counts, once the map is close enough to have room for them.
export default function Labels({ stations, first }) {
  const map = useMap();
  const [, redraw] = useState(0);
  useMapEvents({ moveend: () => redraw((n) => n + 1) });
  if (map.getZoom() < FROM_ZOOM) return null;

  const view = map.getBounds().pad(0.1);
  const items = stations
    .filter((s) => view.contains([s.lat, s.lon]))
    .map((s) => ({ ...map.latLngToContainerPoint([s.lat, s.lon]), id: s.id, text: s.name, station: s }))
    .sort((a, b) => (b.id === first) - (a.id === first));

  return placeLabels(items).map(({ id, station }) => (
    <Marker key={id} position={[station.lat, station.lon]} icon={icon(station)} interactive={false} keyboard={false} />
  ));
}

function icon({ name, bikes, docks }) {
  // Built as elements, not as HTML text, so a station name can never be read as code.
  const box = document.createElement("div");
  const title = box.appendChild(document.createElement("b"));
  title.textContent = name;
  const counts = box.appendChild(document.createElement("span"));
  counts.textContent = `${bikes} ${bikes === 1 ? "bike" : "bikes"} · ${docks} ${docks === 1 ? "dock" : "docks"}`;
  return divIcon({ className: "label", html: box, iconSize: [0, 0] });
}
