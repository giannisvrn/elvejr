-- DMI 10-minute observations at Copenhagen Airport, long format.
select ts_utc, station, parameter, value
from {{ source('public', 'weather_obs') }}
