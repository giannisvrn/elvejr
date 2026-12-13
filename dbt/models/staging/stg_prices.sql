-- Spot prices, hourly before 2025-10-01 and quarter-hourly after.
select
    ts_utc,
    price_area,
    resolution_min::integer as resolution_min,
    price_eur_mwh,
    price_dkk_mwh,
    source
from {{ source('private', 'prices') }}
