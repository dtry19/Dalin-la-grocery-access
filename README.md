# LA Grocery Access & Delivery Opportunity

**Question:** Which Los Angeles County neighborhoods have the biggest grocery access gaps, and are they better served by same-day grocery delivery or by a new small-format store?

🚧 Work in progress. Findings, the Tableau dashboard and limitations are coming soon.

## What's here so far
| File | What it does |
|---|---|
| `01_explore_clean.ipynb` | Step-by-step SQL exploration and cleaning of the raw data, with notes on each decision |
| `pipeline.py` | Reproducible pipeline: raw files → 5-table star schema in DuckDB → data quality checks → tract-level access metrics |

## Data sources (free and public)
- **USDA SNAP Retailer Locator, historical data** (as of Dec 31, 2025): https://www.fna.usda.gov/snap/retailer-locator/data
- **Census ACS 5-year estimates, 2020–2024**, tables B01003, B19013, B08201, B22003 and B25003, for LA County census tracts: https://data.census.gov
- **Census Gazetteer file, census tracts** (2026, California): https://www.census.gov/geographies/reference-files/time-series/geo/gazetteer-files.html

The raw files aren't stored in this repo. Download them into the project folder, then run:

```bash
pip install duckdb
python pipeline.py
```
