-- Spot price per hour and area. Since 2025-10-01 the market settles in
-- quarter-hours; the hourly price is their mean.
select
    date_trunc('hour', ts_utc) as ts_utc,
    price_area,
    avg(price_eur_mwh) as price_eur_mwh,
    avg(price_dkk_mwh) as price_dkk_mwh,
    avg(price_dkk_mwh) / 1000 as spot_dkk_kwh,
    count(*) as n_intervals
from {{ ref('stg_prices') }}
group by all
