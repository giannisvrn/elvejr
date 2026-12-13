-- One row per charge, period and Danish hour of day. valid_from and valid_to
-- are Danish local time; valid_to is null while a period is open.
select
    owner,
    code,
    note,
    is_tax,
    valid_from,
    coalesce(valid_to, timestamp '2100-01-01') as valid_to,
    hour::integer as hour_dk,
    price_dkk_kwh
from {{ source('public', 'tariffs') }}
