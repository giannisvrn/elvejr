-- Live 5-minute power, MW. Exchange is positive for imports. Bornholm's cable
-- to Sweden is left out: it belongs to DK2 but is reported on its own.
select
    ts_utc,
    PriceArea as price_area,
    OffshoreWindPower as offshore_wind_mw,
    OnshoreWindPower as onshore_wind_mw,
    SolarPower as solar_mw,
    coalesce(ProductionLt100MW, 0) + coalesce(ProductionGe100MW, 0) as thermal_mw,
    coalesce(ExchangeNorway, 0) as exchange_no_mw,
    coalesce(ExchangeSweden, 0) as exchange_se_mw,
    coalesce(ExchangeGermany, 0) as exchange_de_mw,
    coalesce(ExchangeNetherlands, 0) as exchange_nl_mw,
    coalesce(ExchangeGreatBritain, 0) as exchange_gb_mw,
    coalesce(ExchangeGreatBelt, 0) as exchange_great_belt_mw
from {{ source('public', 'production_realtime') }}
