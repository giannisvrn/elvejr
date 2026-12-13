-- Observed weather at Copenhagen Airport per hour: means of the 10-minute
-- readings, precipitation summed.
select
    date_trunc('hour', ts_utc) as ts_utc,
    station,
    avg(value) filter (where parameter = 'temp_dry') as temperature_c,
    avg(value) filter (where parameter = 'wind_speed') as wind_speed_ms,
    avg(value) filter (where parameter = 'cloud_cover') as cloud_cover_pct,
    avg(value) filter (where parameter = 'humidity') as humidity_pct,
    avg(value) filter (where parameter = 'pressure_at_sea') as pressure_hpa,
    sum(value) filter (where parameter = 'precip_past10min') as precip_mm,
    count(*) filter (where parameter = 'temp_dry') as n_readings
from {{ ref('stg_weather_obs') }}
group by all
