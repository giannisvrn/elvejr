-- Energinet's own wind and solar forecasts, MWh per hour. One row per hour,
-- area and type; the columns are the forecast made at different times.
select
    ts_utc,
    PriceArea as price_area,
    case ForecastType
        when 'Offshore Wind' then 'offshore_wind'
        when 'Onshore Wind' then 'onshore_wind'
        when 'Solar' then 'solar'
    end as forecast_type,
    ForecastDayAhead as day_ahead_mwh,
    ForecastIntraday as intraday_mwh,
    Forecast5Hour as five_hour_mwh,
    Forecast1Hour as one_hour_mwh,
    ForecastCurrent as current_mwh,
    strptime(TimestampUTC, '%Y-%m-%dT%H:%M:%S')::timestamptz as updated_utc
from {{ source('public', 'wind_solar_forecast') }}
