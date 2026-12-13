-- Every DK2 price hour gets a household price: no hour lost in the tariff join.
select p.ts_utc
from {{ ref('fct_prices_hourly') }} as p
anti join {{ ref('fct_household_price_hourly') }} as h using (ts_utc)
where p.price_area = 'DK2'
