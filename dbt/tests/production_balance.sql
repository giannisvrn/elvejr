-- Settled hours must balance: production + net imports = gross consumption.
-- Allows 1% (or 5 MWh) for rounding in Energinet's figures.
select *
from {{ ref('fct_production_hourly') }}
where source = 'settlement'
  and abs(production_mwh + net_import_mwh - gross_consumption_mwh)
      > greatest(5, 0.01 * gross_consumption_mwh)
