import { useState } from "react";

import { searchStations } from "./search.js";
import { STATUSES } from "./statuses.js";

export default function Search({ stations, onPick }) {
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const found = searchStations(stations, query);
  const showList = open && query.trim() !== "";

  const pick = (station) => {
    setQuery(station.name);
    setOpen(false);
    onPick(station);
  };

  const onKeyDown = (e) => {
    if (e.key === "Escape") setOpen(false);
    if (!showList || !found.length) return;
    if (e.key === "Enter") pick(found[active]);
    const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (step) {
      e.preventDefault();
      setActive((active + step + found.length) % found.length);
    }
  };

  return (
    <div className="search">
      <input
        type="search"
        role="combobox"
        aria-label="Find a station"
        aria-expanded={showList}
        aria-controls="search-results"
        aria-activedescendant={showList && found.length ? `result-${found[active].id}` : undefined}
        placeholder="Find a station"
        autoComplete="off"
        value={query}
        onChange={(e) => {
          setQuery(e.target.value);
          setActive(0);
          setOpen(true);
        }}
        onFocus={(e) => {
          e.target.select();
          setOpen(true);
        }}
        onBlur={() => setOpen(false)}
        onKeyDown={onKeyDown}
      />
      {showList && (
        <ul id="search-results" role="listbox">
          {found.map((s, i) => (
            <li
              key={s.id}
              id={`result-${s.id}`}
              role="option"
              aria-selected={i === active}
              onMouseDown={(e) => e.preventDefault() /* keep focus, or the list closes before the click */}
              onMouseEnter={() => setActive(i)}
              onClick={() => pick(s)}
            >
              <span>{s.name}</span>
              <small>{s.status === "ok" ? `${s.bikes} ${s.bikes === 1 ? "bike" : "bikes"}` : STATUSES[s.status].label}</small>
            </li>
          ))}
          {!found.length && <li className="none">No open station has that name. Many close for winter.</li>}
        </ul>
      )}
    </div>
  );
}
