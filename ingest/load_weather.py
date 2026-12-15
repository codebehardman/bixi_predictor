"""Phase 2.2: hourly Montreal weather from Open-Meteo into weather_hourly.

Archive API (free, no key): https://archive-api.open-meteo.com/v1/archive
  params: latitude=45.5019, longitude=-73.5674, start_date, end_date,
          hourly=temperature_2m,precipitation,wind_speed_10m, timezone=UTC

TODO(you): fetch, map to (observed_at, temp_c, precip_mm, wind_kmh),
insert with ON CONFLICT (observed_at) DO NOTHING so reruns are safe.
"""


def main() -> None:
    raise NotImplementedError("Phase 2.2: write the weather loader")  # TODO(you)


if __name__ == "__main__":
    main()
