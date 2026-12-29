// Runs the LightGBM model in the browser. The files come from models/export_web.py.

export async function gunzip(reply) {
  if (!reply.ok) throw new Error(`${reply.url}: ${reply.status}`);
  const file = await reply.arrayBuffer();
  const [first, second] = new Uint8Array(file);
  if (first !== 0x1f || second !== 0x8b) return file; // some servers send .gz files already unpacked
  return new Response(new Blob([file]).stream().pipeThrough(new DecompressionStream("gzip"))).arrayBuffer();
}

// The arrays lie one after the other, the widest types first.
export function readTrees(buffer) {
  // Each tree adds 4 bytes, each leaf 4, and each split 4 + 2 + 2 + 1 + 1. A tree has one more leaf than splits.
  const all = new Int32Array(buffer, 0, Math.floor(buffer.byteLength / 4));
  let trees = 0;
  let leaves = 0;
  while (4 * trees + 4 * leaves + 10 * (leaves - trees) < buffer.byteLength) leaves += all[trees++];
  const splits = leaves - trees;

  let at = 0;
  const next = (Type, length) => {
    const part = new Type(buffer, at, length);
    at += part.byteLength;
    return part;
  };
  return {
    numLeaves: next(Int32Array, trees),
    threshold: next(Float32Array, splits),
    leafValue: next(Float32Array, leaves),
    left: next(Int16Array, splits),
    right: next(Int16Array, splits),
    feature: next(Uint8Array, splits),
    decision: next(Uint8Array, splits),
  };
}

const DEFAULT_LEFT = 2;
const MISSING_NAN = 8;

// The chance for one row of features (a Float32Array; NaN means unknown).
export function predict(model, row) {
  const { numLeaves, threshold, leafValue, left, right, feature, decision } = model;
  let score = 0;
  let split = 0; // where this tree's splits and leaves begin
  let leaf = 0;
  for (const count of numLeaves) {
    let node = count > 1 ? 0 : -1;
    while (node >= 0) {
      const i = split + node;
      const value = row[feature[i]];
      let goLeft;
      if (Number.isNaN(value) && decision[i] & MISSING_NAN) goLeft = decision[i] & DEFAULT_LEFT;
      else goLeft = (Number.isNaN(value) ? 0 : value) <= threshold[i]; // LightGBM reads other unknowns as 0
      node = goLeft ? left[i] : right[i];
    }
    score += leafValue[leaf - node - 1]; // -1 is leaf 0, -2 is leaf 1, and so on
    split += count - 1;
    leaf += count;
  }
  return 1 / (1 + Math.exp(-score));
}
