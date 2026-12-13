-- CO2 intensity every 5 minutes: kind is 'actual' (measured) or 'forecast'.
select ts_utc, price_area, kind, co2_g_kwh
from {{ source('public', 'co2') }}
