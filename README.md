# Day Ahead Optimizer

![Supports aarch64 Architecture][aarch64-shield] ![Supports amd64 Architecture][amd64-shield]

[aarch64-shield]: https://img.shields.io/badge/aarch64-yes-green.svg
[amd64-shield]: https://img.shields.io/badge/amd64-yes-green.svg

## About this fork

This fork of [corneel27/day-ahead](https://github.com/corneel27/day-ahead) adds fixes and
features that were for various reasons not accepted upstream (for example, due to use of LLM). 

This fork is entirely LLM-driven: I provide the requirements, even in great detail, but then 
the code is written, reviewed and merged with the help of large language models.

**This fork, in this branch `dev`, follows upstream `main` and no feature is 
(currently) missing or so different to require changes for the user.** 

In addition, it provides the extras listed below.

### Features not in upstream

| Feature | Purpose |
| --- | --- |
| Calculation chart on demand | Saves the chart data after each run and draws the PNG only when it is opened in the web UI; `dao` -> `graphics` -> `generate_png` restores the old behaviour. |
| Production bonus | Configurable bonus on feed-in (for example the Zonneplan Zonnebonus), from upstream PR 878, which is not merged there yet. |
| Mixed weather models | Without a configured `meteo` -> `model`, uses harmonie, and fetches gfs for the hours after harmonie only when price prediction extends the planning horizon beyond harmonie's 40 hours, so the extended hours also get weather data. A configured model is always used. |
| Configuration reload | Every process picks up a changed `options.yaml` or `secrets.yaml` without a restart, so the dashboard and the API use the same settings as the calculation. |
| Legacy API at the optimiser interval | `/api/report/...` returns quarter-hour values when the optimiser runs at `15min`, and hourly values in the part with predicted prices where the optimiser calculates per hour. Energy fields are average power in kW per interval, so quarters and hours are comparable; each record carries `interval_minutes`. Only the hourly part of the prognoses is merged to hours: the quarter-hour solar forecast beyond it keeps its resolution. |
| Report data pushed to Home Assistant | `report` -> `ha_sensors` maps report fields (da, consumption, production, bat_in, bat_out, base, pv_ac, soc, ...) to HA entities. Each entity's state is the value of the current interval and its `data` attribute holds today and tomorrow as `/api/report/<field>/vandaag_en_morgen` does, so REST sensors polling the API are no longer needed. Energy series are in kW, every entity gets a `last_update` attribute, an entity used twice is rejected, and `include_price_prediction` extends the series to the predicted prices. |
| Calculation chart as stepped areas | The energy-balance and battery charts of the calculation PNG fill each series as a stepped area, so intervals join up without gaps; gridlines every 6 hours are drawn over the areas, and the time axis runs exactly from the first to the last interval. |
| Same irradiance for ML and DAO solar predictions | Both predictors are fed the same measured/forecast irradiance, so their results can be compared. |
| Release workflows | The version is typed once in `dao/config.yaml`, the image is built for a single architecture when that is all you need, and a manually given release tag that matches no `config.yaml` is written into it instead of stopping the build. |
| Faster saving of the prognoses | The calculated prognoses are saved in two batched queries instead of row by row (0.2-0.3 s instead of 1.3-2.9 s), and the ML libraries are imported only when an ML solar prediction is used. |
| Development setup | `run_dev.sh` detects and repairs a broken virtual environment; the Vite dev server works from another machine, behind a proxy and with several network addresses; troubleshooting notes in `DEVELOP.md`. |
| Known loads | `known_loads` lists Home Assistant entities that hold a forecast of a load DAO does not control (an air conditioner, an appliance run that is already planned) as entries with a start, a duration in minutes and a power in W. DAO aligns the entries to its intervals by energy, plans them on top of the baseload and shows them as "Bekende lasten" in the calculation chart. The calculated baseload subtracts these loads from the history: from the statistics of an optional energy entity (which needs a `state_class`), or otherwise from the forecasts DAO stores at each run. A negative hourly baseload counts as zero. See `SETTINGS.md`. |

### Fixes not in upstream

| Fix | Purpose |
| --- | --- |
| Battery value at the end of the horizon | Averages the DC-to-AC efficiency over the power axis, not over table rows. The impact on prediction is basically none, but at least it has a physical basis, while averaging on bare table rows has none. |
| Network loss | Scheduled tasks are killed after 30 minutes (upstream: 10 minutes) through the shared task queue, and MySQL and PostgreSQL connections get driver timeouts and keepalives, so a lost connection no longer blocks the scheduler until a restart. The HTTP timeouts (10 s for Home Assistant, 60 s for the others) are upstream too. |
| Report API errors | `/api/report/...` answers with a JSON reason: 503 when Home Assistant or the database cannot be reached, 500 otherwise, instead of Flask's HTML error page. |
| Daylight saving time in reports | The report API no longer fails on the day DST ends, and the repeated 02:00 hour stays a separate row instead of being added to the first one; hourly rows are grouped by their UTC start. |
| Consolidate task | Runs to the end and saves the hourly cost and profit, continues after the last consolidated hour, stores local hours instead of hours shifted by the UTC offset, and keeps both repeated hours at the end of DST. |
| Predicted quarter-hour prices | Sources that predict per quarter (epexpredictor, energypriceforecast_eu, jeroen_nl) no longer return each predicted slot up to four times; only hourly predictions are interpolated. |
| Stale prognoses after an interval change | After switching `optimize` -> `interval` between `15min` and `1hour`, saving a calculation removes the rows of the other resolution within its span, so hourly sums in reports and charts no longer count old quarter-hour rows next to new hourly ones (up to 1.75x). The partial first hour of the run is converted, not dropped. Prices and meteo are saved as before; hours mixed before this fix stay as they are. |
| Hourly prediction tail at `15min` | With `optimize` -> `interval: 15min` and price prediction, each hourly step of the predicted tail counts as an hour, not a quarter, for EV charging time and machine runs; quarter hours in the tail are assigned to the hour they fall in. |
| Missing machine plan entities | When a machine's `entity_calculated_start` or `entity_calculated_end` does not exist in Home Assistant or holds no valid date and time, the optimisation logs a warning and plans the machine as if it had no previous plan, instead of failing. A failed write of the calculated times is logged as a warning too; when the start time cannot be written, the end time is not written either, and a stored end that is not after the stored start is replaced by start plus program length. These entities must be `input_datetime` helpers with date and time, because the plan is written with `set_datetime` and read back on the next run to avoid planning a machine twice. |
| Machine windows with a date | `entity_start_window` and `entity_end_window` may hold a date and time (an `input_datetime` with date and time, or a `datetime` entity) as well as a time of day. A window with a date is used as it is, so it can lie more than a day ahead, up to the end of the planning horizon; a time of day next to a date is taken relative to that date, and times only still repeat every day. An unreadable window (for example `unavailable`) skips that machine with an error in the log instead of failing the optimisation. |
| Machine instant start | Once the run started by `entity_instant_start` is planned and its start written, DAO turns the entity off, so no new run is planned as soon as this one has ended. The entity must be an `input_boolean` or a `switch`. |
| Machine program of a running plan | The optional `entity_calculated_program` (an `input_text`, or an `input_select`/`select` with the program names) stores the program of each new plan next to its calculated start and end. While that run is going on, its remaining consumption follows the stored program, so the program selector can be set back to `off` or to the next run's program without changing it. Without the entity, the program selected at each optimisation is used. |
| Machine program length | The settings documentation describes the `power` list of a program as one value per 15 minutes, as the optimiser uses it, instead of one value per hour. |
| Solar report without ML | The Solar page of the web UI lists every configured solar installation, not only those with `ml_prediction: true`. For installations without ML prediction it fills the radiation, measured production and DAO prognosis columns and leaves the ML column empty; an installation without `entities_sensors` shows no measured production instead of failing, and installations with the same name get numbered entries instead of hiding each other. |
| Prices task before a whole hour | A prices task that the scheduler starts a few seconds before its whole hour fetches the range of that hour, so the 12:00 run also asks for tomorrow's prices and the 00:00 run starts on the new day. |
| Task exit codes | A failed optimisation or price prediction exits with code 1, `day_ahead.py` stops at the first failed task, and `/api/run/` answers 500 when the task fails. |
| Cancelled tasks | A task cancelled in the web UI stays reported as "cancelled" instead of "error" (upstream PR 836, not merged there yet). |
| Concurrent report requests | Database tables are reflected thread safely, so parallel `/api/report` calls no longer fail on a half-reflected table (upstream PR 833, not merged there yet). |
| 15-minute prognose times | In 15-minute mode every quarter of the weather prognosis gets its unix time in seconds; with pandas 3 the time was 1000 times too small, so the solar calculation from irradiation used a wrong sun position. |
| Boiler hours for the heat pump | When the boiler heated by the heat pump needs more hours than the horizon holds (a very cold tank with a slow heating rate), the heat pump gets 0 hours instead of a negative number. |
| Urgent heat demand with a cold boiler | When `entity_hp_heat_demand` asks for heat now and the boiler heated by the heat pump also has to heat in the first hour, boiler heating counts as running time of the heat pump, so the boiler can go first instead of the optimisation finding no solution. |
| Battery table without pandas warnings | The energy table per battery is built in one step with fixed column types, so a calculation no longer prints three pandas deprecation warnings and does not fail with a pandas version that turns them into errors. |
| Smaller fixes | Empty-state page of the v2 chart view, `/v2/view-file` shows the log instead of an empty page, `.DS_Store` ignored. |


---

Day Ahead Optimizer (DAO) plant het gebruik van onder meer een thuisbatterij, warmtepomp, boiler en elektrische auto op basis van dynamische stroomprijzen, verwacht basisverbruik en verwachte zonneproductie. DAO gebruikt Home Assistant voor meetgegevens en het aansturen van apparaten. Je kunt DAO als Home Assistant-add-on of als afzonderlijke Docker-container draaien.

## Gebruik en installatie

- [Aan de slag](dao/docs/getting-started.md) voor installatie, basisconfiguratie en de eerste berekening.
- [Gebruikershandleiding](dao/DOCS.md) voor het dashboard, apparaten en integraties. Open **Documentation** in het DAO-dashboard voor de handleiding bij je geïnstalleerde versie.
- [Instellingenreferentie](SETTINGS.md) voor V3-configuratiesleutels en [voorbeeldconfiguratie](dao/data/options_example.yaml) voor een volledig YAML-voorbeeld.
- [GitHub-wiki](https://github.com/corneel27/day-ahead/wiki) voor aanvullende voorbeelden uit de community.

## Bijdragen

Bekijk de [instructies voor bijdragers](DEVELOP.md), meld problemen via [Issues](https://github.com/corneel27/day-ahead/issues) of stel een vraag via [Discussions](https://github.com/corneel27/day-ahead/discussions).
