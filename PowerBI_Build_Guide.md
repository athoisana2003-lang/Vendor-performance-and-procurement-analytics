# Power BI Build Guide — Vendor Performance & Procurement Analytics

## 1. Import the data
1. Power BI Desktop → **Get Data → Text/CSV**, import every file in `/powerbi`:
   - Dimensions: `dim_suppliers`, `dim_products`, `dim_date`
   - Facts: `fact_purchase_orders`, `fact_po_lines`, `fact_deliveries`, `fact_invoices`, `fact_quality_inspections`, `fact_vendor_scorecard`
2. In Power Query, confirm date columns are typed as `Date` (not text) — Power BI usually infers this, but verify `order_date`, `expected_delivery_date`, `actual_delivery_date`, `invoice_date`, `payment_date`.

## 2. Build the model (star schema)
Go to **Model view** and create these relationships (drag field to field):

| From | To | Cardinality |
|---|---|---|
| `fact_purchase_orders[supplier_id]` | `dim_suppliers[supplier_id]` | Many-to-one |
| `fact_po_lines[po_id]` | `fact_purchase_orders[po_id]` | Many-to-one |
| `fact_po_lines[product_id]` | `dim_products[product_id]` | Many-to-one |
| `fact_deliveries[po_id]` | `fact_purchase_orders[po_id]` | Many-to-one |
| `fact_invoices[po_id]` | `fact_purchase_orders[po_id]` | Many-to-one |
| `fact_quality_inspections[po_line_id]` | `fact_po_lines[po_line_id]` | Many-to-one |
| `fact_purchase_orders[order_date]` | `dim_date[date]` | Many-to-one |
| `fact_vendor_scorecard[supplier_id]` | `dim_suppliers[supplier_id]` | One-to-one |

Right-click `dim_date` → **Mark as Date Table** (pick the `date` column) so time-intelligence DAX works.

## 3. Add the measures
Paste the DAX from `DAX_measures.md` into a new `_Measures` table (Modeling → New Table → `_Measures = {("temp", 0)}`, then delete the temp column and add each measure).

## 4. Report pages — suggested layout

**Page 1 — Executive Overview**
- KPI cards across the top: Total Spend, On-Time Delivery %, Defect Rate %, Total Orders
- Line chart: Monthly Spend vs. On-Time % (dual axis) — use `dim_date[year_month]` on the axis
- Bar chart: Spend by Category
- Slicers: Date range, Category, Tier

**Page 2 — Vendor Scorecard**
- Table/matrix from `fact_vendor_scorecard`: Supplier, Category, Total Spend, On-Time %, Defect Rate %, Composite Score — with conditional formatting (see thresholds in DAX doc)
- Bar chart: Top 10 / Bottom 10 vendors by Composite Score
- Scatter chart: On-Time % (x) vs. Defect Rate % (y), bubble size = Total Spend — instantly shows who's both slow *and* defective

**Page 3 — Cost & Savings**
- Table: Cost Savings Opportunity $ by supplier (sorted descending)
- Bar chart: Avg Unit Price vs. Category Best Price, by supplier
- Card: Total addressable savings (`SUM(Cost Savings Opportunity $)`)

**Page 4 — Risk / Sourcing**
- Table: products with thin/concentrated sourcing (from the SQL "backup supplier" query — import that result as its own table, or replicate the logic in Power Query)
- Map or bar chart: spend/orders by country (sourcing concentration by geography)

## 5. Polish
- Use a consistent color: green/amber/red only for performance status, one accent color (e.g. blue) for spend.
- Add a tooltip page showing PO-level detail on hover over a vendor bar.
- Publish, then set a scheduled refresh if this connects to a live ERP extract instead of static CSVs.
