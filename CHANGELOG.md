# Changelog

All notable changes to `eia` are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions
follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

First public release. Changes since the initial import:

### Added

- Annual Form 860 plant data (`Form860`, CLI `plant_inventory`) and annual
  Form 861 service territories (`Form861Territory`, `service_territory`),
  retail sales (`Form861Sales`, `retail_sales`), and balancing authorities
  (`Form861BA`, `balancing_authorities`), with the `--sector` and
  `--utility` CLI filters (#53).
- CLI subcommands `generation_monthly` (Form 923) and `region_fuel_hourly`
  (Form 930 fuel mix) (#34).
- Plant-level Form 923 data and `Form930Fuel` (#1).
- `eia.__version__`, read from the installed package metadata (#22).
- Documentation deployed with GitHub Pages (#26, #41), `DESIGN.md` (#24),
  and a Claude Code skill (#2).

- Months before 2019 are read from the EIA-930 six-month balance files on
  the Hourly Electric Grid Monitor (#50): `Form930` (demand, net generation,
  interchange) now starts in July 2015 and `Form930Fuel` in July 2018. No
  API key is needed for those months; regions are summed from their
  balancing authorities, and both classes share one download and cache of
  each file.
- Test coverage measured in CI and published with the documentation at
  https://www.eudoxys.com/eia/coverage/, with a Coverage badge in the
  README (#58).

### Changed

- CI (#20): pylint must score 10.00 (`--fail-under 10`); pylint and the
  offline tests run on Python 3.11, 3.12 and 3.13 with
  `actions/setup-python@v7`; the tests that download from EIA run weekly
  and on demand (with the `EIA_API_KEY` secret) instead of on every push;
  Form 923 is tested offline on reduced copies of real EIA files in
  `eia/_test/data/`. The tests are no longer installed with the package.

- Form 930 data start in January 2019 for both `Form930` and `Form930Fuel`,
  the first month the EIA API v2 serves (previously July 2015 and July
  2018, which returned empty frames); earlier years raise `ValueError` (#48).
  Earlier months are now read from the six-month files instead (#50, above).
- The test suite uses `pytest` (#21). Tests are split by module under
  `eia/_test/test_*.py` (moved from `tests/`, #20), run offline by default against small synthetic EIA
  workbooks and API responses, and the tests that download data from EIA
  are marked `network` (run them with `pytest -m network`).
- **Breaking:** consistent public API across all forms (#19). Every form
  takes `Form(year, month=None, *, <filters>, raw=False, refresh=False)`;
  filters and options are keyword-only, and Form 930 takes
  `respondent=` instead of a leading `region`/`respondent` argument
  (`Form930(2020, 8, respondent="CAL")`). Every frame is indexed by a UTC
  `timestamp` (beginning of the month or hour) followed by its natural keys,
  and all column names are lower-case with a unit suffix (e.g., Form 860m
  `NAMEPLATE_MW` → `nameplate_mw`, Form 930 `load_MW` → `load_mw`,
  `NG_MW` → `ng_mw`). The `date` column/index level is now `timestamp`.
- `HS861m` is renamed `Form861mSales` (module `eia.form861msales`) (#19).
- `raw=True` is supported by every form, including `Form923`, `Form930`,
  and `Form930Fuel` (#19); `Form861m` accepts `month=None` for a whole year.
- Pandas operations on a form return plain `pandas.DataFrame` objects (#19).
- CLI: `-r/--respondent` is the primary name of the Form 930 option
  (`--region` still works), and `.xlsx` output writes UTC timestamps without
  a time zone (#19).
- Downloaded data are cached in the user cache folder instead of inside the
  installed package (#36).
- Uniform network handling, published-month bounds, and refreshable Form 930
  reference data (#38).
- Invalid arguments raise exceptions instead of failing `assert` checks (#37).
- `pyproject.toml` metadata uses PEP 621 author fields and a PEP 639 license
  expression (#22).
- Usage demos moved from the modules' `__main__` blocks to `examples/`;
  Form 861m and Form 923 share one download helper, and `eia.cli` no longer
  imports the `eia` package (#23).

### Deprecated

- `HS861m` (and `eia.hs861m`) remain as a compatibility class with the
  former interface (`date` index level, `state`-only index for a single
  month, positional `refresh` and `raw`) and issue a `DeprecationWarning`;
  use `Form861mSales` instead (#19).

### Fixed

- CLI `bulk_generation` uses Form 860m (#28), `region_hourly` works (#29),
  and output formats and error reporting are handled correctly (#35).
- `customer_demand` (HS861m) year and month handling (#30).
- `raw=True` on the Form 861m sales table applies the `year` and `month`
  selection (#27).
- Corrupt Form 860m cache files are reported instead of raising
  `UnboundLocalError` (#31).
- `Form860m(..., raw=True)` returns integer columns such as `Plant ID` as
  EIA's original text (`"10"`, not `"10.0"`). The Form 860m cache version
  is now 2, so existing Form 860m caches are ignored and the workbooks are
  downloaded again (#47).
- Form 861m keeps its cache when a month is missing and tries both URLs (#32).
- `Form923` reads the current data year: a missing archive file, which EIA
  redirects to an HTML page with HTTP status 200, is skipped instead of
  raising `BadZipFile`, and the workbook is found when it is named after
  the latest month published (e.g. `M_09`) instead of `M_12`.
  `eia.base.download_first()` has a `zip_only` option for this, also used
  by Form 861m and the annual Form 860 and 861 readers (#55).
- `Form923` raises `ValueError` for a month EIA has not published yet,
  including with `raw=True`, instead of returning an empty table. For a
  year in progress, `month=None` returns only the published months (#55).
- Form 930 API key lookup works on Windows and never leaks the key (#39).
- Form 930 UTC timestamps (#1).
- README and docstrings match the package behaviour (#40, #25).

### Removed

- Unused `pytz` dependency (#33).
- `Form923.FORM923_URL` (use `Form923.FORM923_URLS`) (#23).

[Unreleased]: https://github.com/eudoxys/eia/commits/main
