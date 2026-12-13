-- Latest weather forecast per hour and point (lead 0), one column per
-- variable. Past hours hold the forecast made closest to them.
select
    ts_utc,
    point,
    max(value) filter (where variable = 'temperature_2m') as temperature_c,
    max(value) filter (where variable = 'wind_speed_100m') as wind_speed_100m_ms,
    max(value) filter (where variable = 'shortwave_radiation') as shortwave_w_m2,
    max(value) filter (where variable = 'cloud_cover') as cloud_cover_pct
from {{ ref('stg_weather_forecast') }}
where lead_days = 0
group by all
