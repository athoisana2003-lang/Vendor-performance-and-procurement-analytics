"""
KPI Computation & Trend Analysis — Vendor Performance & Procurement Analytics
Reads clean data, computes the same KPI set as the SQL layer (for
cross-validation) plus month-over-month trends, and saves chart images +
a vendor scorecard CSV that feeds Power BI / the dashboard.
"""
import pandas as pd
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker

DATA = "/home/claude/vendor_project/data"
OUT_CHARTS = "/home/claude/vendor_project/python/charts"
import os
os.makedirs(OUT_CHARTS, exist_ok=True)

plt.rcParams.update({
    "figure.facecolor": "white", "axes.facecolor": "white",
    "axes.edgecolor": "#333333", "axes.grid": True, "grid.alpha": 0.25,
    "font.size": 10,
})
PALETTE = ["#2563eb", "#f97316", "#16a34a", "#dc2626", "#7c3aed", "#0891b2"]

# ---------------------------------------------------------------------------
# LOAD
# ---------------------------------------------------------------------------
suppliers = pd.read_csv(f"{DATA}/clean_suppliers_verified.csv")
products = pd.read_csv(f"{DATA}/products.csv")
po = pd.read_csv(f"{DATA}/purchase_orders.csv", parse_dates=["order_date", "expected_delivery_date"])
lines = pd.read_csv(f"{DATA}/po_lines.csv")
deliveries = pd.read_csv(f"{DATA}/deliveries.csv", parse_dates=["actual_delivery_date"])
invoices = pd.read_csv(f"{DATA}/clean_invoices_verified.csv", parse_dates=["invoice_date", "payment_date"])
quality = pd.read_csv(f"{DATA}/quality_inspections.csv")

# ---------------------------------------------------------------------------
# KPI 1: On-time delivery %
# ---------------------------------------------------------------------------
d = deliveries.merge(po[["po_id", "supplier_id", "expected_delivery_date"]], on="po_id")
d["on_time"] = d["actual_delivery_date"] <= d["expected_delivery_date"]
d["days_late"] = (d["actual_delivery_date"] - d["expected_delivery_date"]).dt.days

otd = d.groupby("supplier_id").agg(
    orders_delivered=("po_id", "count"),
    on_time_pct=("on_time", lambda x: round(100 * x.mean(), 1)),
    avg_days_late=("days_late", lambda x: round(x.mean(), 1)),
).reset_index()

# ---------------------------------------------------------------------------
# KPI 2: Spend
# ---------------------------------------------------------------------------
line_val = lines.merge(po[["po_id", "supplier_id", "order_date"]], on="po_id")
line_val["line_spend"] = line_val["qty_ordered"] * line_val["unit_price"]

spend = line_val.groupby("supplier_id").agg(
    total_orders=("po_id", "nunique"),
    total_spend=("line_spend", "sum"),
    avg_unit_price=("unit_price", "mean"),
).reset_index()

# ---------------------------------------------------------------------------
# KPI 3: Defect / quality rate
# ---------------------------------------------------------------------------
qual = deliveries.merge(po[["po_id", "supplier_id"]], on="po_id")
quality_rate = qual.groupby("supplier_id").agg(
    total_delivered=("qty_delivered", "sum"),
    total_rejected=("qty_rejected", "sum"),
).reset_index()
quality_rate["defect_rate_pct"] = round(100 * quality_rate.total_rejected / quality_rate.total_delivered, 2)

# ---------------------------------------------------------------------------
# VENDOR SCORECARD (cross-check against SQL v_vendor_scorecard)
# ---------------------------------------------------------------------------
scorecard = (suppliers.merge(spend, on="supplier_id")
                       .merge(otd, on="supplier_id", how="left")
                       .merge(quality_rate[["supplier_id", "defect_rate_pct"]], on="supplier_id", how="left"))
scorecard["defect_rate_pct"] = scorecard["defect_rate_pct"].fillna(0)
scorecard["on_time_pct"] = scorecard["on_time_pct"].fillna(0)

# cost competitiveness index vs category's cheapest average price
cat_best = line_val.groupby(line_val.merge(products[["product_id", "category"]], left_index=False,
                                            right_index=False, on=None) if False else None) if False else None
line_val_cat = lines.merge(products[["product_id", "category"]], on="product_id")
cat_avg_by_supplier = line_val_cat.merge(po[["po_id", "supplier_id"]], on="po_id") \
    .groupby(["supplier_id", "category"])["unit_price"].mean().reset_index()
cat_best_price = line_val_cat.groupby("category")["unit_price"].min().reset_index() \
    .rename(columns={"unit_price": "category_best_price"})
cost_idx = cat_avg_by_supplier.merge(cat_best_price, on="category")
cost_idx["cost_competitiveness_idx"] = round(100 * cost_idx.category_best_price / cost_idx.unit_price, 1)
scorecard = scorecard.merge(cost_idx[["supplier_id", "cost_competitiveness_idx"]], on="supplier_id", how="left")
scorecard["cost_competitiveness_idx"] = scorecard["cost_competitiveness_idx"].fillna(scorecard["cost_competitiveness_idx"].median())

scorecard["composite_score"] = round(
    0.40 * scorecard.on_time_pct +
    0.35 * (100 - scorecard.defect_rate_pct * 5).clip(lower=0) +
    0.25 * scorecard.cost_competitiveness_idx.clip(upper=100), 1)

scorecard = scorecard.sort_values("composite_score", ascending=False)
scorecard.to_csv(f"{DATA}/vendor_scorecard.csv", index=False)
print("Vendor scorecard saved:", scorecard.shape)
print(scorecard[["supplier_name","category","total_spend","on_time_pct","defect_rate_pct","composite_score"]].head(5))

# ---------------------------------------------------------------------------
# TREND: Monthly spend + on-time %
# ---------------------------------------------------------------------------
line_val["order_month"] = line_val["order_date"].dt.to_period("M").astype(str)
monthly_spend = line_val.groupby("order_month")["line_spend"].sum().reset_index()

d["order_month"] = d["expected_delivery_date"].dt.to_period("M").astype(str)  # approx by expected month
monthly_otd = d.groupby("order_month")["on_time"].mean().reset_index()
monthly_otd["on_time_pct"] = monthly_otd["on_time"] * 100

trend = monthly_spend.merge(monthly_otd[["order_month", "on_time_pct"]], on="order_month", how="left")
trend.to_csv(f"{DATA}/monthly_trend.csv", index=False)

# ---------------------------------------------------------------------------
# ANOMALY DETECTION (bonus): flag suppliers with price z-score > 2 within category
# ---------------------------------------------------------------------------
line_val_cat["z"] = line_val_cat.groupby("category")["unit_price"].transform(lambda x: (x - x.mean()) / x.std())
price_anomalies = line_val_cat[line_val_cat["z"].abs() > 2.5].merge(
    po[["po_id", "supplier_id", "order_date"]], on="po_id").merge(
    suppliers[["supplier_id", "supplier_name"]], on="supplier_id")
price_anomalies[["po_id","supplier_name","category","unit_price","z","order_date"]].sort_values(
    "z", ascending=False).to_csv(f"{DATA}/price_anomalies.csv", index=False)
print(f"\nPrice anomalies flagged (|z|>2.5): {len(price_anomalies)}")

# ---------------------------------------------------------------------------
# CHARTS
# ---------------------------------------------------------------------------
# 1. Monthly spend trend
fig, ax1 = plt.subplots(figsize=(9, 4.5))
ax1.plot(trend.order_month, trend.line_spend / 1e6, color=PALETTE[0], marker="o", ms=3, lw=2, label="Spend ($M)")
ax1.set_ylabel("Monthly Spend ($M)", color=PALETTE[0])
ax1.tick_params(axis="x", rotation=60, labelsize=7)
ax1.tick_params(axis="y", labelcolor=PALETTE[0])
ax2 = ax1.twinx()
ax2.plot(trend.order_month, trend.on_time_pct, color=PALETTE[1], marker="s", ms=3, lw=2, label="On-Time %")
ax2.set_ylabel("On-Time Delivery %", color=PALETTE[1])
ax2.tick_params(axis="y", labelcolor=PALETTE[1])
ax2.set_ylim(0, 100)
plt.title("Monthly Procurement Spend vs. On-Time Delivery %")
fig.tight_layout()
fig.savefig(f"{OUT_CHARTS}/monthly_trend.png", dpi=150)
plt.close(fig)

# 2. Top/bottom 10 vendors by composite score
fig, ax = plt.subplots(figsize=(8, 6))
top_bottom = pd.concat([scorecard.head(10), scorecard.tail(10)]).sort_values("composite_score")
colors = [PALETTE[2] if s >= scorecard.composite_score.median() else PALETTE[3] for s in top_bottom.composite_score]
ax.barh(top_bottom.supplier_name, top_bottom.composite_score, color=colors)
ax.set_xlabel("Composite Vendor Score (0-100)")
ax.set_title("Top 10 vs. Bottom 10 Vendors by Composite Score")
fig.tight_layout()
fig.savefig(f"{OUT_CHARTS}/vendor_ranking.png", dpi=150)
plt.close(fig)

# 3. Spend by category
fig, ax = plt.subplots(figsize=(7, 4.5))
cat_spend = line_val_cat.merge(po[["po_id","supplier_id"]], on="po_id").groupby("category").apply(
    lambda g: (g.qty_ordered * g.unit_price).sum(), include_groups=False).sort_values(ascending=False)
ax.bar(cat_spend.index, cat_spend.values / 1e6, color=PALETTE[:len(cat_spend)])
ax.set_ylabel("Total Spend ($M)")
ax.set_title("Procurement Spend by Category")
plt.xticks(rotation=25, ha="right")
fig.tight_layout()
fig.savefig(f"{OUT_CHARTS}/spend_by_category.png", dpi=150)
plt.close(fig)

# 4. Defect rate distribution
fig, ax = plt.subplots(figsize=(7, 4.5))
ax.hist(scorecard.defect_rate_pct, bins=20, color=PALETTE[4], edgecolor="white")
ax.axvline(scorecard.defect_rate_pct.median(), color=PALETTE[3], linestyle="--", label=f"Median: {scorecard.defect_rate_pct.median():.1f}%")
ax.set_xlabel("Defect Rate (%)"); ax.set_ylabel("Number of Suppliers")
ax.set_title("Distribution of Supplier Defect Rates")
ax.legend()
fig.tight_layout()
fig.savefig(f"{OUT_CHARTS}/defect_distribution.png", dpi=150)
plt.close(fig)

print("\nCharts saved to", OUT_CHARTS)
print("Files:", os.listdir(OUT_CHARTS))
