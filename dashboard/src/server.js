// The map's data from the API.

async function getJson(url) {
  const reply = await fetch(url);
  if (!reply.ok) throw new Error(reply.status);
  return reply.json();
}

export const getStations = () => getJson("/stations");
export const getStation = (id) => getJson(`/stations/${encodeURIComponent(id)}`);
