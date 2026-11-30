"""
LA Grocery Access - data pipeline
Raw files -> cleaned star schema in DuckDB -> quality checks -> access metrics.

Run from the grocery_project folder:
    pip install duckdb
    python pipeline.py

Outputs:
    grocery.duckdb               the database with all 5 tables
    output/fact_tract_snapshot.csv   one row per tract (for stats + Tableau)
    output/fact_store.csv            one row per active store (for the Tableau map)
"""
from pathlib import Path
import duckdb

HERE = Path(__file__).resolve().parent
OUT = HERE / "output"
OUT.mkdir(exist_ok=True)

SNAP_FILE = HERE / "Historical SNAP Retailer Locator Data 2005-2025.csv"
GAZ_FILE = HERE / "2026_gaz_tracts_06.txt"
ACS = {
    "pop":     HERE / "LA County Population/ACSDT5Y2024.B01003-Data.csv",
    "income":  HERE / "Median Income/ACSDT5Y2024.B19013-Data.csv",
    "vehicle": HERE / "Households by vehicles/ACSDT5Y2024.B08201-Data.csv",
    "snap":    HERE / "SNAP eligibility/ACSDT5Y2024.B22003-Data.csv",
    "tenure":  HERE / "Owners vs renters/ACSDT5Y2024.B25003-Data.csv",
}

# Store types that count as a "full grocery store" for access.
ACCESS_TYPES = ("Supermarket", "Super Store", "Large Grocery Store")
# Chains treated as "premium" for the Whole Foods Daily Shop segment.
PREMIUM_CHAINS = ("WHOLE FOODS", "EREWHON", "SPROUTS", "GELSONS", "BRISTOL FARMS", "TRADER JOES")
LOW_ACCESS_MILES = 1.0          # USDA urban threshold
LOW_DENSITY_PER_SQMI = 500      # below this we flag the tract as rural-ish

db_path = HERE / "grocery.duckdb"
db_path.unlink(missing_ok=True)          # rebuild from scratch every run
con = duckdb.connect(str(db_path))


def q(sql):
    return con.sql(sql)


def read_acs(path):
    # Census files have a 2nd header row ("Geography", ...) and a trailing comma.
    return (f"(select * from read_csv('{path}', all_varchar=true, header=true, "
            f"delim=',', quote='\"', null_padding=true) where GEO_ID <> 'Geography')")


# ---------------------------------------------------------------- 1. STAGING
print("1. Loading raw files ...")

# SNAP: California + LA County + still authorized (blank End Date)
q(f"""
create table stg_store_raw as
select
    cast("Record ID" as bigint)               as store_id,
    trim("Store Name")                        as store_name,
    trim("Store Type")                        as store_type,
    trim("City")                              as city,
    trim("Zip Code")                          as zip,
    cast("Latitude"  as double)               as lat,
    cast("Longitude" as double)               as lon,
    strptime(trim("Authorization Date"), '%m/%d/%Y')::date as auth_date
from read_csv('{SNAP_FILE}', all_varchar=true)
where "State" = 'CA'
  and upper(trim("County")) = 'LOS ANGELES'
  and nullif(trim("End Date"), '') is null
""")

# Some records say "LA County" but have coordinates elsewhere (e.g. a store with
# an LA ZIP code geocoded in Riverside). Keep them out, but log them.
IN_LA_BOX = "lat between 33.2 and 34.9 and lon between -119.0 and -117.6"
q(f"create table stg_store as select * from stg_store_raw where {IN_LA_BOX}")
q(f"create table dq_dropped_stores as select * from stg_store_raw where not ({IN_LA_BOX})")
dropped = con.execute("select store_name, city, zip, lat, lon from dq_dropped_stores").fetchall()
print(f"   dropped {len(dropped)} store(s) with coordinates outside LA County: {dropped}")

# Gazetteer: tract center points + land area for LA County (GEOID starts 06037)
q(f"""
create table stg_tract as
select GEOID as tract_id,
       cast(ALAND_SQMI as double) as land_sqmi,
       cast(INTPTLAT  as double)  as lat,
       cast(INTPTLONG as double)  as lon
from read_csv('{GAZ_FILE}', delim='|', all_varchar=true)
where GEOID like '06037%'
""")

# ACS: strip "1400000US" so GEO_ID becomes the 11-digit GEOID.
# Income uses '-' (no estimate) and '250,000+' (top-coded) -> NULL and 250000.
q(f"""
create table stg_acs as
select
    replace(p.GEO_ID, '1400000US', '')                         as tract_id,
    split_part(p.NAME, ';', 1)                                 as tract_name,
    cast(p.B01003_001E as integer)                             as population,
    case when i.B19013_001E = '250,000+' then 250000
         else try_cast(i.B19013_001E as integer) end           as median_income,
    i.B19013_001E = '250,000+'                                 as income_topcoded,
    cast(v.B08201_001E as integer)                             as households,
    cast(v.B08201_002E as integer)                             as hh_no_vehicle,
    cast(s.B22003_002E as integer)                             as hh_snap,
    cast(t.B25003_003E as integer)                             as hh_renter
from {read_acs(ACS['pop'])} p
join {read_acs(ACS['income'])}  i using (GEO_ID)
join {read_acs(ACS['vehicle'])} v using (GEO_ID)
join {read_acs(ACS['snap'])}    s using (GEO_ID)
join {read_acs(ACS['tenure'])}  t using (GEO_ID)
""")

# ---------------------------------------------------------------- 2. DIMENSIONS
print("2. Building dimensions ...")

access_list = ", ".join(f"'{t}'" for t in ACCESS_TYPES)
q(f"""
create table dim_store_type as
select row_number() over (order by store_type) as type_key,
       store_type                               as type_name,
       store_type in ({access_list})            as counts_toward_access
from (select distinct store_type from stg_store)
""")

# Chain = store name with numbers/punctuation removed, so "VONS 2118" -> "VONS".
q("""
create table stg_store_chain as
select store_id,
       trim(regexp_replace(regexp_replace(upper(store_name), '[^A-Z ]', '', 'g'), ' +', ' ', 'g')) as clean_name
from stg_store
""")
premium_case = " ".join(f"when clean_name like '%{c}%' then '{c}'" for c in PREMIUM_CHAINS)
q(f"""
create table stg_chain_map as
select store_id,
       case {premium_case}
            when clean_name like '%RALPHS%'      then 'RALPHS'
            when clean_name like '%VONS%'        then 'VONS'
            when clean_name like '%ALBERTSONS%'  then 'ALBERTSONS'
            when clean_name like '%PAVILIONS%'   then 'PAVILIONS'
            when clean_name like '%TARGET%'      then 'TARGET'
            when clean_name like '%WALMART%'     then 'WALMART'
            when clean_name like '%COSTCO%'      then 'COSTCO'
            when clean_name like '%SMART%FINAL%' then 'SMART & FINAL'
            when clean_name like '%FOOD%LESS%'   then 'FOOD 4 LESS'
            when clean_name like '%ALDI%'        then 'ALDI'
            when clean_name like '%STATER%'      then 'STATER BROS'
            when clean_name like '%SUPERIOR GROCER%' then 'SUPERIOR GROCERS'
            when clean_name like '%EL SUPER%'    then 'EL SUPER'
            when clean_name like '%VALLARTA%'    then 'VALLARTA'
            when clean_name like '%NORTHGATE%'   then 'NORTHGATE'
            when clean_name like '%GROCERY OUTLET%' then 'GROCERY OUTLET'
            when clean_name like '%MOTHERS NUTRITIONAL%' then 'MOTHERS NUTRITIONAL'
            else 'INDEPENDENT / OTHER' end as chain_name
from stg_store_chain
""")
premium_list = ", ".join(f"'{c}'" for c in PREMIUM_CHAINS)
q(f"""
create table dim_chain as
select row_number() over (order by chain_name) as chain_key,
       chain_name,
       chain_name in ({premium_list})            as is_premium,
       chain_name <> 'INDEPENDENT / OTHER'       as is_chain
from (select distinct chain_name from stg_chain_map)
""")

q("""
create table dim_tract as
select t.tract_id,
       a.tract_name,
       'Los Angeles' as county,
       t.lat, t.lon, t.land_sqmi
from stg_tract t
left join stg_acs a using (tract_id)
""")

# ---------------------------------------------------------------- 3. FACT_STORE
print("3. Building fact_store ...")

# Haversine distance in miles, written as a SQL macro (no spatial extension needed).
q("""
create macro miles(lat1, lon1, lat2, lon2) as
    2 * 3958.8 * asin(sqrt(
        pow(sin(radians(lat2 - lat1) / 2), 2) +
        cos(radians(lat1)) * cos(radians(lat2)) * pow(sin(radians(lon2 - lon1) / 2), 2)))
""")

# We have no tract boundaries, so each store is assigned to the tract whose
# center point is closest. Good enough for counting; noted as a limitation.
q("""
create table fact_store as
with d as (
    select s.store_id, t.tract_id,
           row_number() over (partition by s.store_id
                              order by miles(s.lat, s.lon, t.lat, t.lon)) as rk
    from stg_store s cross join dim_tract t
)
select s.store_id, s.store_name, d.tract_id, ty.type_key, c.chain_key,
       s.city, s.zip, s.lat, s.lon, s.auth_date
from stg_store s
join d               on d.store_id = s.store_id and d.rk = 1
join dim_store_type ty on ty.type_name = s.store_type
join stg_chain_map cm on cm.store_id = s.store_id
join dim_chain c      on c.chain_name = cm.chain_name
""")

# ---------------------------------------------------------------- 4. FACT_TRACT_SNAPSHOT
print("4. Computing access metrics ...")

q(f"""
create table fact_tract_snapshot as
with access_stores as (
    select f.*, c.is_premium
    from fact_store f
    join dim_store_type ty using (type_key)
    join dim_chain c using (chain_key)
    where ty.counts_toward_access
),
dist as (
    select t.tract_id,
           miles(t.lat, t.lon, s.lat, s.lon) as mi,
           s.is_premium
    from dim_tract t cross join access_stores s
),
agg as (
    select tract_id,
           min(mi)                                         as nearest_grocery_mi,
           count(*) filter (where mi <= 1)                 as grocery_within_1mi,
           min(mi) filter (where is_premium)               as nearest_premium_mi,
           count(*) filter (where mi <= 1 and is_premium)  as premium_within_1mi
    from dist group by tract_id
)
select t.tract_id,
       a.population,
       a.median_income,
       a.income_topcoded,
       a.households,
       round(100.0 * a.hh_no_vehicle / nullif(a.households, 0), 1) as pct_no_vehicle,
       round(100.0 * a.hh_snap       / nullif(a.households, 0), 1) as pct_snap,
       round(100.0 * a.hh_renter     / nullif(a.households, 0), 1) as pct_renter,
       round(a.population / nullif(t.land_sqmi, 0), 0)             as pop_density_sqmi,
       round(g.nearest_grocery_mi, 3)                              as nearest_grocery_mi,
       g.grocery_within_1mi,
       round(g.nearest_premium_mi, 3)                              as nearest_premium_mi,
       g.premium_within_1mi,
       g.nearest_grocery_mi > {LOW_ACCESS_MILES}                   as low_access,
       (a.population / nullif(t.land_sqmi, 0)) < {LOW_DENSITY_PER_SQMI} as low_density,
       a.population = 0 or a.households = 0                        as no_residents
from dim_tract t
join stg_acs a using (tract_id)
join agg g     using (tract_id)
""")

# ---------------------------------------------------------------- 5. QUALITY CHECKS
print("5. Running data quality checks ...\n")

checks = {
    "tract IDs are unique":
        "select count(*) = count(distinct tract_id) from dim_tract",
    "all tract IDs are 11 digits starting 06037":
        "select bool_and(tract_id like '06037%' and length(tract_id) = 11) from dim_tract",
    "every ACS tract matches a Gazetteer tract":
        "select count(*) = 0 from stg_acs a anti join stg_tract t using (tract_id)",
    "every Gazetteer tract has ACS data":
        "select count(*) = 0 from stg_tract t anti join stg_acs a using (tract_id)",
    "fact_tract_snapshot has one row per tract":
        "select (select count(*) from fact_tract_snapshot) = (select count(*) from dim_tract)",
    "every active store made it into fact_store (raw = kept + dropped)":
        """select (select count(*) from fact_store) + (select count(*) from dq_dropped_stores)
                = (select count(*) from stg_store_raw)""",
    "every store maps to a tract":
        "select count(*) = 0 from fact_store where tract_id is null",
    "no missing type/chain keys":
        "select count(*) = 0 from fact_store where type_key is null or chain_key is null",
    "store coordinates fall inside LA County's bounding box":
        "select bool_and(lat between 33.2 and 34.9 and lon between -119.0 and -117.6) from fact_store",
    "percentages are between 0 and 100":
        """select bool_and(coalesce(pct_no_vehicle,0) between 0 and 100
                       and coalesce(pct_snap,0) between 0 and 100
                       and coalesce(pct_renter,0) between 0 and 100) from fact_tract_snapshot""",
    "income is positive where present":
        "select bool_and(median_income > 0) from fact_tract_snapshot where median_income is not null",
}
all_ok = True
for name, sql in checks.items():
    ok = con.execute(sql).fetchall()[0][0]
    all_ok &= bool(ok)
    print(f"   [{'PASS' if ok else 'FAIL'}] {name}")

# ---------------------------------------------------------------- 6. SUMMARY + EXPORT
print("\n6. Summary")
print(q("""
select (select count(*) from dim_tract)                           as tracts,
       (select count(*) from fact_store)                          as active_stores,
       (select count(*) from fact_store join dim_store_type using (type_key)
         where counts_toward_access)                              as full_grocery_stores,
       count(*) filter (where median_income is null)              as tracts_missing_income,
       count(*) filter (where no_residents)                       as tracts_no_residents,
       count(*) filter (where low_access and not no_residents)    as low_access_tracts,
       round(median(nearest_grocery_mi), 2)                       as median_nearest_mi
from fact_tract_snapshot
"""))

q(f"copy fact_tract_snapshot to '{OUT / 'fact_tract_snapshot.csv'}' (header)")
q(f"""copy (select f.*, ty.type_name, ty.counts_toward_access, c.chain_name, c.is_premium
          from fact_store f join dim_store_type ty using (type_key) join dim_chain c using (chain_key))
     to '{OUT / 'fact_store.csv'}' (header)""")
print(f"Saved {db_path.name} and CSVs in output/")
print("ALL CHECKS PASSED" if all_ok else "SOME CHECKS FAILED - look above")
con.close()
