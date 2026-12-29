// Matching and label placement, kept apart from React so they can be tested alone.

// "Métro Mont-Royal" and "metro mont royal" become the same text.
export const plain = (text) =>
  text
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, " ")
    .trim();

// Stations whose name holds every word typed. Names that start with the search come first.
export function searchStations(stations, query, limit = 6) {
  const wanted = plain(query);
  if (!wanted) return [];
  const words = wanted.split(" ");
  return stations
    .map((s) => ({ s, name: plain(s.name) }))
    .filter(({ name }) => words.every((w) => name.includes(w)))
    .sort(
      (a, b) =>
        b.name.startsWith(wanted) - a.name.startsWith(wanted) || a.name.localeCompare(b.name),
    )
    .slice(0, limit)
    .map(({ s }) => s);
}

const CHAR_PX = 6.6;
const LINE_PX = 34;
const DOT_PX = 10;

// Choose labels that do not overlap. Items are {id, x, y, text}; earlier items win.
export function placeLabels(items) {
  const taken = [];
  return items.filter(({ x, y, text }) => {
    const half = (Math.max(text.length, 8) * CHAR_PX) / 2 + 4;
    const box = { left: x - half, right: x + half, top: y + DOT_PX, bottom: y + DOT_PX + LINE_PX };
    const free = taken.every(
      (t) => box.right < t.left || box.left > t.right || box.bottom < t.top || box.top > t.bottom,
    );
    if (free) taken.push(box);
    return free;
  });
}
