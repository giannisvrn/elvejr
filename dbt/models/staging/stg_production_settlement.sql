-- Settled hourly energy, MWh. Exchange is positive for imports, so
-- production + exchange = gross consumption (which includes grid losses).
select
    ts_utc,
    PriceArea as price_area,
    coalesce(OffshoreWindLt100MW_MWh, 0) + coalesce(OffshoreWindGe100MW_MWh, 0) as offshore_wind_mwh,
    coalesce(OnshoreWindLt50kW_MWh, 0) + coalesce(OnshoreWindGe50kW_MWh, 0) as onshore_wind_mwh,
    coalesce(SolarPowerLt10kW_MWh, 0) + coalesce(SolarPowerGe10Lt40kW_MWh, 0)
        + coalesce(SolarPowerGe40kW_MWh, 0) + coalesce(SolarPowerSelfConMWh, 0) as solar_mwh,
    coalesce(CentralPowerMWh, 0) + coalesce(LocalPowerMWh, 0) + coalesce(CommercialPowerMWh, 0)
        + coalesce(LocalPowerSelfConMWh, 0) as thermal_mwh,
    coalesce(HydroPowerMWh, 0) + coalesce(UnknownProdMWh, 0) as other_mwh,
    coalesce(ExchangeNO_MWh, 0) as exchange_no_mwh,
    coalesce(ExchangeSE_MWh, 0) as exchange_se_mwh,
    coalesce(ExchangeGE_MWh, 0) as exchange_de_mwh,
    coalesce(ExchangeNL_MWh, 0) as exchange_nl_mwh,
    coalesce(ExchangeGB_MWh, 0) as exchange_gb_mwh,
    coalesce(ExchangeGreatBelt_MWh, 0) as exchange_great_belt_mwh,
    GrossConsumptionMWh as gross_consumption_mwh,
    PowerToHeatMWh as power_to_heat_mwh
from {{ source('public', 'production_settlement') }}
