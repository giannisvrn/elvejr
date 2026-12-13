-- CO2 intensity per hour and area. Uses the measured value when at least 12
-- of the hour's 5-minute readings exist (or there is no forecast), and
-- Energinet's forecast otherwise.
with hourly as (
    select
        date_trunc('hour', ts_utc) as ts_utc,
        price_area,
        avg(co2_g_kwh) filter (where kind = 'actual') as actual_g_kwh,
        count(*) filter (where kind = 'actual') as n_actual,
        avg(co2_g_kwh) filter (where kind = 'forecast') as forecast_g_kwh
    from {{ ref('stg_co2') }}
    group by all
)

select
    ts_utc,
    price_area,
    case
        when n_actual >= 12 or forecast_g_kwh is null then actual_g_kwh else forecast_g_kwh
    end as co2_g_kwh,
    case when n_actual >= 12 or forecast_g_kwh is null then 'actual' else 'forecast' end as kind,
    n_actual,
    actual_g_kwh,
    forecast_g_kwh
from hourly
where coalesce(actual_g_kwh, forecast_g_kwh) is not null
