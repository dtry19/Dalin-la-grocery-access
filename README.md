# LA Grocery Access & Delivery Opportunity

**Question:** Which Los Angeles County neighborhoods have the biggest grocery access gaps, and are they better served by same-day grocery delivery or by a new small-format store?

**Answer:** Start with delivery. About 82,000 car-free households live more than ½ mile from a full grocery store. They are spread across many neighborhoods, which suits delivery better than a few new stores.

**[View the interactive Tableau dashboard](https://public.tableau.com/app/profile/dalin.try/viz/LAGroceryAccessandDeliveryOpportunity/1OpportunityMap)**

## Key findings

Based on 2,412 census tracts and 1,305 full grocery stores.

1. **Distance alone points to wealthy suburbs.** 19.9% of high-income tracts are more than 1 mile from a full grocery store, compared with 2.4% of low-income tracts (chi-squared = 161.8, p < .001).
2. **People far from stores usually have cars.** In low-access tracts, 4.1% of households have no car, compared with 9.6% elsewhere (Welch t = -15.7, p < .001).
3. **Density predicts nearby stores; income doesn't.** Once density and renter share are held constant, income has no significant effect on store count (p = 0.67, R² = 0.38).
4. **Counting car-free households changes the picture.** Low-income tracts hold the largest share (38%) of the car-free households living more than ½ mile from a store.

## Recommendation

| Option | Candidate tracts | Where to start |
|---|---|---|
| Same-day delivery | 94 | South LA (ZIP codes 90044, 90059, 90061) |
| Whole Foods Daily Shop | 69 | Marina del Rey (90292) |

Tracts are ranked by an opportunity score from 0 to 100, built from percentile ranks:

`score = 100 × (0.4 × distance + 0.4 × share without a car + 0.2 × density)`

With equal weights, 8 of the top 10 delivery tracts stay the same. When distance gets most of the weight, 6 of 10 do, so the ranking depends on treating car access as a major factor.

## How it works

1. **Clean:** filter 21,906 LA County SNAP retailer records to 6,123 active stores, then join them with Census data for 2,498 tracts.
2. **Model:** build a 5-table star schema in DuckDB (`fact_tract_snapshot`, `fact_store`, `dim_tract`, `dim_store_type`, `dim_chain`).
3. **Check:** run 11 data quality checks on keys, row counts, coordinates and value ranges.
4. **Measure:** calculate the straight-line distance from each tract's center to the nearest full grocery store in SQL.
5. **Analyze:** run a chi-squared test, a Welch t-test and a regression, then score and segment the tracts.

| File | What it does |
|---|---|
| `01_explore_clean.ipynb` | Explores and cleans the raw data, with notes on each decision |
| `pipeline.py` | Turns the raw files into the star schema, quality checks and access metrics |
| `02_stats_score.ipynb` | Runs the statistical tests, opportunity score, segments and sensitivity check |

## Data decisions

- **Full grocery store** means a supermarket, super store or large grocery store. Convenience stores don't count.
- **Left out of the analysis:** 86 of 2,498 tracts, because they have no residents, are rural (under 500 people per square mile) or have no income data.
- **Income:** `-` is treated as missing, and `250,000+` is set to 250,000 and flagged.
- **One store dropped:** its ZIP code was in LA County, but its coordinates were in Riverside.

## Limitations

- Distances are straight lines from the tract's center, not real walking routes, so actual trips are longer.
- The store list only includes stores that accept SNAP, as of Dec 31, 2025.
- Neighborhood names are approximate. They come from the nearest SNAP store's city and ZIP code.
- The analysis uses no Amazon order, delivery zone or cost data, so it is a starting point, not a business case.
- The results show correlation, not causation.

## Data sources

- [USDA SNAP Retailer Locator, historical data](https://www.fna.usda.gov/snap/retailer-locator/data) (as of Dec 31, 2025)
- [Census ACS 5-year estimates, 2020–2024](https://data.census.gov): tables B01003, B19013, B08201, B22003 and B25003
- [Census Gazetteer, census tracts](https://www.census.gov/geographies/reference-files/time-series/geo/gazetteer-files.html) (2026, California)

## Run it yourself

The raw files aren't stored in this repo. Download them from the sources above into the project folder, using the file and folder names listed at the top of `pipeline.py`. Then run:

```bash
pip install duckdb pandas numpy scipy statsmodels jupyter
python pipeline.py
jupyter notebook 02_stats_score.ipynb
```

**Tools:** SQL (DuckDB), Python (pandas, SciPy, statsmodels), Tableau

*Independent student project. Not affiliated with Amazon or Whole Foods Market.*
