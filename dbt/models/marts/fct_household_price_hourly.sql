-- What a kWh costs a household in the Radius grid area (Copenhagen, DK2) each
-- hour, in kroner: spot price, Radius's hourly grid tariff (DT_C_01),
-- Energinet's transmission and system tariffs (40000, 41000) and electricity
-- tax (EA-001), plus 25% VAT on all of it.
--
-- Left out: the supplier's own markup and subscription, which differ by
-- supplier, and Radius's rådighedstarif (DT_C_03), which only customers with
-- their own production pay.
with hours as (
    select
        ts_utc,
        timezone('Europe/Copenhagen', ts_utc) as ts_dk,
        spot_dkk_kwh
    from {{ ref('fct_prices_hourly') }}
    where price_area = 'DK2'
),

charges as (
    select
        h.ts_utc,
        sum(t.price_dkk_kwh) filter (where t.code = 'DT_C_01') as grid_tariff_dkk_kwh,
        sum(t.price_dkk_kwh) filter (where t.code in ('40000', '41000')) as energinet_tariff_dkk_kwh,
        sum(t.price_dkk_kwh) filter (where t.code = 'EA-001') as electricity_tax_dkk_kwh,
        count(*) as n_charges
    from hours as h
    inner join {{ ref('stg_tariffs') }} as t
        on h.ts_dk >= t.valid_from
        and h.ts_dk < t.valid_to
        and hour(h.ts_dk) = t.hour_dk
    where t.code in ('DT_C_01', '40000', '41000', 'EA-001')
    group by h.ts_utc
)

select
    h.ts_utc,
    h.ts_dk,
    h.spot_dkk_kwh,
    c.grid_tariff_dkk_kwh,
    c.energinet_tariff_dkk_kwh,
    c.electricity_tax_dkk_kwh,
    h.spot_dkk_kwh + c.grid_tariff_dkk_kwh + c.energinet_tariff_dkk_kwh
        + c.electricity_tax_dkk_kwh as before_vat_dkk_kwh,
    1.25 * (h.spot_dkk_kwh + c.grid_tariff_dkk_kwh + c.energinet_tariff_dkk_kwh
        + c.electricity_tax_dkk_kwh) as total_dkk_kwh,
    c.n_charges
from hours as h
left join charges as c using (ts_utc)
