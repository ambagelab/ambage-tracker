# ambage-tracker

[日本語](README.ja.md)

ambage-tracker is a command-line tool, written in Python, that retrieves and imports official trade statistics, converts them into one common table and compares the records of trading partners with each other. Knowledge specific to a commodity, such as national codes, their periods of validity and unit-value thresholds, is kept in configuration files, so that another commodity can be examined by adding configuration rather than by changing the code.

The tool was developed for Ambage Lab's Investigation No. 1. Version 0.1.1 was used for version 1.1 of the report:

> Ambage Lab (2026). “Hong Kong-origin” glass eels: reconciling official trade statistics across Japan, Hong Kong and North America. Version 1.1. Zenodo. https://doi.org/10.5281/zenodo.25520156

The report is also published on Ambage Lab's website in [English](https://ambagelab.com/investigations/hong-kong-origin-glass-eels/) and [Japanese](https://ambagelab.com/ja/investigations/hong-kong-origin-glass-eels/). The Zenodo record also holds the manifest of the retrieved files and the data behind each figure and table. Version 0.1.0 of the tool was used for version 1.0 of the report (https://doi.org/10.5281/zenodo.24906202).

## What the tool does

- Retrieves Hong Kong's trade statistics from the Census and Statistics Department's Trade-IDDS API, and US export statistics from the Census Bureau's International Trade API.
- Imports files downloaded by hand: Japan's Trade Statistics (CSV files from e-Stat) and Statistics Canada's Canadian International Merchandise Trade (CIMT) data (annual bulk files and files from the CIMT Web Application).
- Stores every retrieved or imported file unchanged, and records its retrieval time, source, size, SHA-256 hash and terms of use in a manifest (`data/raw/manifest.jsonl`).
- Converts each statistic into a common table with one row for each combination of reporter, partner, partner basis (origin, consignment or destination), flow, month and national code.
- Compares exporters' records with importers' records, checks the results against published figures and lists inconsistencies for further examination.

An inconsistency between two sets of statistics is not in itself evidence of illegal trade. Differences in definitions, timing, valuation and classification, and errors in recording, also produce inconsistencies.

## Requirements

- Python 3.10 or later
- [uv](https://docs.astral.sh/uv/), which installs the versions of the dependencies recorded in `uv.lock`
- For US statistics only: a Census Bureau API key, which can be requested free of charge (see the [Census Data API User Guide](https://www.census.gov/data/developers/guidance/api-user-guide.API_Key.html))

## Installation and tests

```sh
git clone https://github.com/ambagelab/ambage-tracker.git
cd ambage-tracker
uv sync --frozen --extra dev
uv run ambage check   # validates the configuration and lists the items not yet verified
uv run pytest         # the tests use small extracts in tests/fixtures and need no network access
```

## Reproducing Investigation No. 1

The commands below are run from the repository folder in bash or zsh. They retrieve the statistics used in the report and reproduce its tables and figures. The report uses statistics retrieved on 30 November and on 1 and 22 December 2026 (Japan Standard Time), and statistics retrieved later may include revisions. On 7 December 2026, we ran steps 2 to 4 with version 0.1.0 in a fresh environment, and confirmed that the data behind every table and figure in version 1.0 of the report were reproduced exactly. On 22 December 2026, we ran step 4 with version 0.1.1, and confirmed the same for version 1.1 of the report.

### 1. Statistics available through APIs

```sh
# Hong Kong: no key is needed. If the usage limit is reached, the tool waits and retries.
uv run ambage fetch-hk --code 03019210 --start 2015-01 --end 2026-10
uv run ambage fetch-hk --code 03019290 --start 2015-01 --end 2026-10
uv run ambage fetch-hk-annual --code 03019210 --start-year 2015 --end-year 2025 --ytd-through 2026-09,2026-10
uv run ambage fetch-hk-annual --code 03019210 --start-year 2015 --end-year 2025 --ytd-through 2026-09 --import-basis consignment
uv run ambage fetch-hk-routes --code 03019210 --start 2015-01 --end 2026-10
uv run ambage fetch-hk-routes --code 03019290 --start 2015-01 --end 2026-10

# United States: the key is read from the environment. The tool replaces the key
# with "REDACTED" in the URLs and parameters that it records.
export CENSUS_API_KEY="your key"
uv run ambage fetch-us --code 0301920000 --start 2015-01 --end 2026-10
```

### 2. Files downloaded by hand

Japan and Canada publish these statistics as files, which are downloaded in a web browser. The script `scripts/prepare_manual_files.py` extracts the rows for code 0301.92 from the downloaded files, and `ambage import-file` imports them.

**Japan (Ministry of Finance, Trade Statistics of Japan).** On e-Stat, the files are under 普通貿易統計 > 貿易統計_全国分 > 月次 > 品別国別表 > 輸出 (exports) or 輸入 (imports). For each year from 2015 to 2025, download the December file (January to December) of “１部 01-05類”, which includes chapter 3; for 2026, download the October file. The manifest in the Zenodo record lists the identifier (statInfId) and SHA-256 hash of each file used in the report.

```sh
mkdir -p data/manual/jp_customs
uv run python scripts/prepare_manual_files.py jp-estat <downloaded CSV files> data/manual/jp_customs
for y in {2015..2025}; do for flow in import export; do
  uv run ambage import-file --mapping config/imports/jp_customs.yaml \
    --file data/manual/jp_customs/jp_${flow}_${y}_030192.csv --period-from ${y}-01 --period-to ${y}-12
done; done
for flow in import export; do
  uv run ambage import-file --mapping config/imports/jp_customs.yaml \
    --file data/manual/jp_customs/jp_${flow}_2026_030192.csv --period-from 2026-01 --period-to 2026-10
done
```

**Canada (Statistics Canada, CIMT).**

- For 2023 to 2026, download the annual bulk files of total exports and domestic exports, `CIMT-CICM_Tot_Exp_YYYY.zip` and `CIMT-CICM_Dom_Exp_YYYY.zip` (for example, https://www150.statcan.gc.ca/n1/pub/71-607-x/2021004/zip/CIMT-CICM_Tot_Exp_2023.zip), into `data/manual/ca_cimt/`. `prepare_manual_files.py` sums the rows for code 0301.92 by month, code and destination, and derives re-exports as total exports minus domestic exports. The manifest in the Zenodo record lists the SHA-256 hashes of the bulk files used in the report.
- For 2015 to 2024, download total exports of code 0301.92.00 from the [CIMT Web Application](https://www150.statcan.gc.ca/n1/pub/71-607-x/71-607-x2021004-eng.htm) (Exports, then Data extraction, with the settings described at the top of `config/imports/ca_cimt_webapp.yaml`), and save the file as `data/manual/ca_cimt/cimt_webapp_total_exports_030192_2015-2024.csv`. Only the months up to December 2022 are imported, because the bulk files cover 2023 onwards.

```sh
for y in {2023..2026}; do
  uv run python scripts/prepare_manual_files.py ca-cimt \
    data/manual/ca_cimt/CIMT-CICM_Tot_Exp_${y}.zip data/manual/ca_cimt/CIMT-CICM_Dom_Exp_${y}.zip data/manual/ca_cimt
  uv run ambage import-file --mapping config/imports/ca_cimt.yaml \
    --file data/manual/ca_cimt/ca_exports_${y}_030192.csv
done
uv run ambage import-file --mapping config/imports/ca_cimt_webapp.yaml \
  --file data/manual/ca_cimt/cimt_webapp_total_exports_030192_2015-2024.csv --period-to 2022-12
```

### 3. The common table and the analysis

```sh
uv run ambage build
uv run ambage analyze --study eel_2026
```

The results are written to `outputs/eel_2026/` as CSV files and an Excel workbook. `validation.csv` compares the results with published figures (Table 2 of the report).

### 4. Tables and figures

The scripts in `scripts/` produce the tables and figures of the report from the outputs of step 3, each together with a CSV file of the data shown. The figure scripts need matplotlib and japanize-matplotlib, which are not dependencies of the tool; on Python 3.12 and later, japanize-matplotlib also needs setuptools.

```sh
py() { uv run --with matplotlib --with japanize-matplotlib --with setuptools python "$@"; }
mkdir -p figures
for s in us_hk_tables value_tables ca_hk_long hk_routes; do py scripts/eel_2026_$s.py . figures; done
py scripts/eel_2026_appendix_a_japan.py .   # prints the figures on Japanese-origin fry in Appendix A
for lang in ja en; do
  for s in fig1_flow fig2_japan fig3_hk_inout fig4_value appfig1_quantity; do
    py scripts/eel_2026_$s.py . figures $lang
  done
  py scripts/eel_2026_fig5.py figures $lang
done
```

The figure scripts write their data files when they run with `ja`. File names are in Japanese and column names in English; `columns_glossary.csv` in the Zenodo record explains each column in English and Japanese.

## Contents of the repository

| Folder | Contents |
|---|---|
| `src/ambage_tracker/` | The tool: a connector for each source, the common table, the analyses and the command-line interface |
| `config/` | Reporters (`reporters.yaml`), commodities (`commodities/`), studies (`studies/`) and definitions for importing files (`imports/`), with notes on what was checked and when |
| `reference/` | Annual average exchange rates (Federal Reserve, G.5A) and reference figures from the Fisheries Agency of Japan |
| `scripts/` | Scripts for the tables and figures of Investigation No. 1, and `prepare_manual_files.py` for files downloaded by hand |
| `tests/` | Automated tests, with small extracts of official statistics in `tests/fixtures/` |

The folders `data/` and `outputs/` are created when the tool runs and are not part of the repository.

## Sources and terms of use

| Source | How it is obtained | Terms of use |
|---|---|---|
| Japan: Ministry of Finance, Trade Statistics of Japan | CSV files downloaded from e-Stat | Government of Japan Standard Terms of Use (Version 2.0) |
| Hong Kong: Census and Statistics Department, Trade-IDDS | API | DATA.GOV.HK Terms and Conditions |
| Canada: Statistics Canada, CIMT | Annual bulk files and the CIMT Web Application, downloaded by hand | Statistics Canada Open Licence |
| United States: Census Bureau | International Trade API, with a key | Public domain (US Government work) |
| Exchange rates: Federal Reserve, G.5A | FRED series AEXCAUS and AEXHKUS, included in `reference/fx_annual_fed_g5a.csv` | Public domain (citation requested) |

The Canadian data are adapted from Statistics Canada, Canadian International Merchandise Trade (CIMT), 2015–2026. This does not constitute an endorsement by Statistics Canada of this product. Japan's data are processed by Ambage Lab from the Ministry of Finance's Trade Statistics of Japan, obtained through e-Stat. Hong Kong's data are from the Census and Statistics Department of the Government of the Hong Kong Special Administrative Region, made available through DATA.GOV.HK; the intellectual property rights in the data belong to the Government of the Hong Kong Special Administrative Region. Exchange rates are from the Board of Governors of the Federal Reserve System (US), retrieved from FRED, Federal Reserve Bank of St. Louis. This product uses the Census Bureau Data API but is not endorsed or certified by the Census Bureau.

The figures in `reference/jfa_eel_balance.csv` are cited from Fisheries Agency of Japan (2026), ウナギをめぐる状況と対策について [The current situation of eels and related measures], July 2026, and are used to check the results.

## Limitations

- The tool uses only statistics that the agencies publish. It does not sign in to websites or get past security checks such as CAPTCHAs; files from websites without an API are downloaded by hand.
- The connectors and import definitions follow the agencies' APIs and file formats as checked on the dates noted in `config/`. A change made by an agency may require a change in the configuration or the code.
- The quantities of eel fry recorded under codes that also cover adult eels are estimated from unit values. The thresholds are described in Appendix B of the report and set in `config/commodities/anguilla_glass_eel.yaml`.
- In version 0.1.1, most comments, messages and configuration notes are in Japanese. English versions are planned for a later version.

## Changes

- **0.1.1.** `fetch-hk-annual` can also retrieve Hong Kong's year-to-date import figures by country of consignment (`--import-basis consignment`), and `--ytd-through` accepts several months. The scripts for Tables 4 to 8 and Figure 4 use year-to-date figures for Hong Kong on both bases, including January–September 2026. A script prints the figures on Japanese-origin fry in Appendix A of the report. The title of Figure 5 states that the figure compares weights.
- **0.1.0.** First version.

## Licence

- The code and configuration are released under the MIT License (`LICENSE`).
- The extracts of official statistics in `tests/fixtures/` and the figures in `reference/` remain subject to the terms of use of their sources.
- The report, the manifest and the data behind each figure and table are published on Zenodo under the Creative Commons Attribution 4.0 International licence (CC BY 4.0).

## Citation

Please cite the report given at the top of this page. `CITATION.cff` contains the same information, and GitHub shows it under “Cite this repository”.

## Contact

Errors in the code, the configuration or the report can be reported to ambage.lab@gmail.com.
