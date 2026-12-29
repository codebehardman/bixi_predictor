// Keep the answer for a key. A failure is forgotten, so the next call tries again.
export function remember(load) {
  let kept = null;
  return (key) => {
    if (!kept || kept.key !== key) {
      const mine = { key, value: load(key) };
      mine.value.catch(() => {
        if (kept === mine) kept = null;
      });
      kept = mine;
    }
    return kept.value;
  };
}
