// Color says which problem; a filled dot means now, a ring means in 30 minutes.
const EMPTY = "#d9480f";
const FULL = "#1c5fc4";
const now = (color) => ({ radius: 6, fillColor: color, fillOpacity: 1, color: "#ffffff", weight: 1.5 });
const soon = (color) => ({ radius: 6.5, fillColor: "#ffffff", fillOpacity: 1, color, weight: 3.5 });

export const STATUSES = {
  soon_empty: { label: "May run out of bikes", marker: soon(EMPTY) },
  empty: { label: "No bikes now", marker: now(EMPTY) },
  soon_full: { label: "May run out of docks", marker: soon(FULL) },
  full: { label: "No docks now", marker: now(FULL) },
  ok: {
    label: "Fine",
    marker: { radius: 4.5, fillColor: "#5f6b66", fillOpacity: 0.85, color: "#ffffff", weight: 1 },
  },
};
