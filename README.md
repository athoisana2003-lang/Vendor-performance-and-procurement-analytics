# Vendor Performance & Procurement Analytics

A portfolio project demonstrating SQL, Python, and BI-dashboard skills on a
realistic procurement dataset: 60 suppliers, 45 products, 3,200 purchase
orders, deliveries, invoices, and quality inspections across a 2-year window.

## Project structure

```
data/                    Raw + cleaned CSVs, SQLite database
  ├─ raw_suppliers.csv / raw_invoices.csv      "dirty" ERP-style extracts
  ├─ clean_suppliers_verified.csv / clean_invoices_verified.csv
  ├─ purchase_orders.csv, po_lines.csv, deliveries.csv,
  │  clean_invoices.csv, quality_inspections.csv, products.csv
  ├─ vendor_scorecard.csv          composite scorecard (Python-computed)
  ├─ monthly_trend.csv             spend & on-time trend by month
  ├─ price_anomalies.csv           z-score price outliers
  └─ vendor_procurement.db         SQLite DB with all tables loaded

sql/
  └─ vendor_analysis.sql           9 annotated queries: on-time %, spend,
                                    defect rate, vendor scorecard (composite
                                    score), top/bottom rankings, cost savings
                                    opportunities, backup-supplier risk,
                                    monthly trend, payment terms/DPO

python/
  ├─ generate_data.py              synthetic data generator (reproducible, seeded)
  ├─ 01_data_cleaning.py           dedup, null handling, sign-error fixes
  ├─ 02_kpi_trend_analysis.py      KPI computation, trend, anomaly detection, charts
  └─ charts/                       4 PNG charts (trend, ranking, category spend, defects)

powerbi/
  ├─ dim_suppliers.csv, dim_products.csv, dim_date.csv     (dimension tables)
  ├─ fact_purchase_orders.csv, fact_po_lines.csv,
  │  fact_deliveries.csv, fact_invoices.csv,
  │  fact_quality_inspections.csv, fact_vendor_scorecard.csv  (fact tables)
  ├─ DAX_measures.md               all DAX measures (on-time %, defect rate,
  │                                 cost savings, composite score, time intelligence)
  └─ PowerBI_Build_Guide.md        step-by-step: import → model → measures → report pages

dashboard/
  └─ index.html                   interactive standalone dashboard (no install needed)
```

## How the pieces connect

1. **`generate_data.py`** creates a realistic dataset with hidden "reliability
   profiles" per supplier (on-time rate, defect rate, price-creep trend) so
   the downstream analysis has genuine signal to find — plus deliberately
   dirty duplicate/null records to clean.
2. **SQL** (`vendor_analysis.sql`) is the analytical core: joins across POs,
   deliveries, invoices, and quality data to build the vendor scorecard and
   answer the four business questions directly in query form.
3. **Python** cross-validates the SQL logic independently (KPI numbers match),
   adds trend analysis and anomaly detection, and exports chart images.
4. **Power BI** layer: the same data reshaped into a proper star schema
   (dimension + fact tables) with DAX measures replicating the SQL/Python
   logic, plus a build guide — ready to import into Power BI Desktop.
5. **Dashboard** (`dashboard/index.html`): an interactive, dependency-free
   version of the same scorecard/trend/ranking visuals you can open in any
   browser right now — useful for demoing the project without Power BI
   installed.

## Answers to the four business questions

| Question | Where to look |
|---|---|
| Which vendors should receive more business? | Top 10 in vendor scorecard / ranking chart (high composite score, high on-time %, low defects) |
| Which vendors need improvement? | Bottom 10 in scorecard — flagged red if composite score < 55 |
| Where can procurement save money? | `Cost Savings Opportunities` table — suppliers priced above category benchmark |
| Which products need a backup supplier? | `Concentration Risk` table — thin sourcing + underperforming primary supplier |

## Notes on the data

This is **synthetic data**, generated with fixed random seeds for
reproducibility. It's built to contain realistic patterns (a handful of
chronically late vendors, a few with rising defect rates, some single-sourced
products) so the analysis surfaces genuine findings rather than noise —
appropriate for a portfolio/interview project, not for production use.
