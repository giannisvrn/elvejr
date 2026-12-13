-- Open-Meteo forecasts at four points, long format. lead_days 0 is the latest
-- run; lead_days n is what the forecast said n days before the hour.
select ts_utc, point, variable, lead_days::integer as lead_days, value
from {{ source('public', 'weather_forecast') }}
