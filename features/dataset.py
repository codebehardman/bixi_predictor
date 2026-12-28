"""Phase 3.3: write the full training table, features and labels, to data/model/dataset.parquet.

Run:  python -m features.dataset      (after features.grid and sql/flow.sql)

Works one week at a time to stay within memory.
"""

from __future__ import annotations

import pathlib

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from features.build import FEATURES, HORIZON_STEPS, STEP, TARGETS, UsualFlow, add_features, add_labels
from features.grid import GRID
from ingest.db import connect

DATASET = pathlib.Path("data/model/dataset.parquet")
HISTORY = pd.Timedelta(hours=1)


def read_table(conn, query: str) -> pd.DataFrame:
    with conn.cursor() as cur:
        cur.execute(query)
        return pd.DataFrame(cur.fetchall(), columns=[c.name for c in cur.description])


def load_context(months: list[int] | None = None) -> tuple[pd.DataFrame, pd.DataFrame, UsualFlow]:
    """Stations, weather and usual flow: everything add_features needs besides station states.

    The live service asks for the flow of the current month only, which is much smaller.
    """
    which = f"WHERE month IN ({', '.join(str(int(m)) for m in months)})" if months else ""
    with connect() as conn:
        stations = read_table(conn, "SELECT station_id, lat, lon FROM stations")
        weather = read_table(conn, "SELECT observed_at, temp_c, precip_mm, wind_kmh FROM weather_hourly")
        flow = read_table(
            conn, f"SELECT station_id, month, weekend, slot, departures, arrivals FROM station_flow {which}"
        )
    weather["observed_at"] = pd.to_datetime(weather["observed_at"], utc=True)
    return stations, weather, UsualFlow(flow)


def main() -> None:
    grid = pd.read_parquet(GRID)
    context = load_context()
    columns = ["at", "station_id", *FEATURES, *TARGETS]
    writer, rows = None, 0
    for start in pd.date_range(grid["at"].min(), grid["at"].max(), freq="7D"):
        end = start + pd.Timedelta(days=7)
        near = grid[(grid["at"] >= start - HISTORY) & (grid["at"] < end + HORIZON_STEPS * STEP)]
        week = add_labels(add_features(near, *context))
        week = week.loc[(week["at"] >= start) & (week["at"] < end), columns]
        table = pa.Table.from_pandas(week, preserve_index=False)
        writer = writer or pq.ParquetWriter(DATASET, table.schema)
        writer.write_table(table)
        rows += len(week)
    writer.close()
    print(f"{rows:,} rows")


if __name__ == "__main__":
    main()
