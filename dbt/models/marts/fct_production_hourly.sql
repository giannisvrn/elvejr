-- Production mix and imports per hour and area, MWh. Settled data where it
-- exists; the hourly mean of the live 5-minute data for the last ~10 days that
-- aren't settled yet (MW averaged over an hour is MWh). `source` says which.
-- Live data has no hydro or unknown production, so other_mwh is 0 there.
with settled as (
    select
        ts_utc,
        price_area,
        offshore_wind_mwh,
        onshore_wind_mwh,
        solar_mwh,
        thermal_mwh,
        other_mwh,
        exchange_no_mwh + exchange_se_mwh + exchange_de_mwh + exchange_nl_mwh
            + exchange_gb_mwh + exchange_great_belt_mwh as net_import_mwh,
        gross_consumption_mwh,
        'settlement' as source
    from {{ ref('stg_production_settlement') }}
),

live as (
    select
        date_trunc('hour', ts_utc) as ts_utc,
        price_area,
        avg(offshore_wind_mw) as offshore_wind_mwh,
        avg(onshore_wind_mw) as onshore_wind_mwh,
        avg(solar_mw) as solar_mwh,
        avg(thermal_mw) as thermal_mwh,
        0.0 as other_mwh,
        avg(exchange_no_mw + exchange_se_mw + exchange_de_mw + exchange_nl_mw
            + exchange_gb_mw + exchange_great_belt_mw) as net_import_mwh,
        null::double as gross_consumption_mwh,
        'realtime' as source
    from {{ ref('stg_production_realtime') }}
    group by all
    -- Only whole hours: 12 readings.
    having count(*) = 12
)

select
    *,
    offshore_wind_mwh + onshore_wind_mwh as wind_mwh,
    offshore_wind_mwh + onshore_wind_mwh + solar_mwh + thermal_mwh + other_mwh as production_mwh
from (
    select * from settled
    union all
    select l.*
    from live as l
    anti join settled as s using (ts_utc, price_area)
)
