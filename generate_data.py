"""
Generates a realistic synthetic Vendor Performance & Procurement dataset.
Includes deliberate patterns (chronic late vendors, price creep, defect-prone
vendors) and deliberate data quality issues (nulls, dupes, inconsistent text)
so the cleaning step has real work to do.
"""
import numpy as np
import pandas as pd
from faker import Faker
import random

fake = Faker()
Faker.seed(42)
random.seed(42)
np.random.seed(42)

OUT = "/home/claude/vendor_project/data"

CATEGORIES = ["Raw Materials", "Packaging", "Electronics", "MRO", "Logistics", "Office Supplies"]
COUNTRIES = ["USA", "Mexico", "China", "Germany", "India", "Vietnam", "Poland", "Brazil", "Canada", "South Korea"]

N_SUPPLIERS = 60
N_PRODUCTS = 45
N_POS = 3200
START_DATE = pd.Timestamp("2023-06-01")
END_DATE = pd.Timestamp("2025-06-30")

# ---------------------------------------------------------------------------
# 1. SUPPLIERS  -- each gets a hidden "reliability profile" that drives
#    downstream delivery / quality / pricing behavior
# ---------------------------------------------------------------------------
supplier_rows = []
for i in range(1, N_SUPPLIERS + 1):
    sid = f"SUP{i:03d}"
    name = fake.company()
    category = random.choice(CATEGORIES)
    country = random.choice(COUNTRIES)
    onboard = fake.date_between(start_date="-6y", end_date="-1y")
    tier = np.random.choice(["Strategic", "Preferred", "Transactional"], p=[0.15, 0.35, 0.5])

    # Hidden performance profile (used to generate behavior, not stored directly)
    on_time_rate = np.clip(np.random.beta(6, 2), 0.35, 0.99)       # most decent, some bad
    defect_rate = np.clip(np.random.beta(1.5, 25), 0.0, 0.35)       # mostly low, some spiky
    price_creep_annual = np.random.normal(0.03, 0.05)               # avg 3%/yr drift, some negative
    base_unit_cost = np.random.uniform(5, 500)

    supplier_rows.append(dict(
        supplier_id=sid, supplier_name=name, category=category, country=country,
        onboarding_date=onboard, tier=tier,
        _on_time_rate=on_time_rate, _defect_rate=defect_rate,
        _price_creep=price_creep_annual, _base_cost=base_unit_cost
    ))

suppliers_full = pd.DataFrame(supplier_rows)
suppliers_public = suppliers_full.drop(columns=[c for c in suppliers_full.columns if c.startswith("_")])

# Inject dirty duplicates / inconsistent naming for cleaning exercise (Python step)
dirty_suppliers = suppliers_public.copy()
dupe_idx = np.random.choice(dirty_suppliers.index, 5, replace=False)
dupes = dirty_suppliers.loc[dupe_idx].copy()
dupes["supplier_name"] = dupes["supplier_name"].str.upper() + "  "  # inconsistent casing/whitespace
dirty_suppliers = pd.concat([dirty_suppliers, dupes], ignore_index=True)
# a few nulls in country
null_idx = np.random.choice(dirty_suppliers.index, 4, replace=False)
dirty_suppliers.loc[null_idx, "country"] = None

# ---------------------------------------------------------------------------
# 2. PRODUCTS
# ---------------------------------------------------------------------------
product_rows = []
for i in range(1, N_PRODUCTS + 1):
    pid = f"PRD{i:03d}"
    category = random.choice(CATEGORIES)
    product_rows.append(dict(
        product_id=pid,
        product_name=f"{fake.word().capitalize()} {category.split()[0]} {random.choice(['A','B','C','X','Pro'])}",
        category=category,
        target_unit_cost=round(np.random.uniform(5, 500), 2)
    ))
products = pd.DataFrame(product_rows)

# map each product to 3-6 eligible suppliers (same category, for realism).
# ~40% of products are "concentrated" -- one primary supplier gets most of the
# volume (realistic single-source risk for the backup-supplier analysis).
product_suppliers = {}
product_supplier_weights = {}
for _, p in products.iterrows():
    eligible = suppliers_full[suppliers_full.category == p.category].supplier_id.tolist()
    if len(eligible) < 3:
        eligible = suppliers_full.supplier_id.sample(4, random_state=1).tolist()
    chosen = random.sample(eligible, k=min(len(eligible), random.randint(3, 6)))
    product_suppliers[p.product_id] = chosen

    if random.random() < 0.4 and len(chosen) >= 2:
        primary_weight = np.random.uniform(0.6, 0.85)
        rest = chosen[1:]
        weights = [primary_weight] + [(1 - primary_weight) / len(rest)] * len(rest)
    else:
        weights = [1 / len(chosen)] * len(chosen)
    product_supplier_weights[p.product_id] = weights

# ---------------------------------------------------------------------------
# 3. PURCHASE ORDERS + LINES + DELIVERIES + INVOICES + QUALITY INSPECTIONS
# ---------------------------------------------------------------------------
po_rows, line_rows, delivery_rows, invoice_rows, quality_rows = [], [], [], [], []
line_ctr = 1

date_range_days = (END_DATE - START_DATE).days

for po_num in range(1, N_POS + 1):
    po_id = f"PO{po_num:05d}"
    prod = products.sample(1).iloc[0]
    elig = product_suppliers[prod.product_id]
    weights = product_supplier_weights[prod.product_id]
    sup_id = np.random.choice(elig, p=weights)
    sup = suppliers_full.set_index("supplier_id").loc[sup_id]

    order_date = START_DATE + pd.Timedelta(days=random.randint(0, date_range_days))
    lead_time_std = random.choice([7, 10, 14, 21, 30])
    expected_delivery = order_date + pd.Timedelta(days=lead_time_std)

    qty = random.randint(50, 2000)

    # price = base cost * (1 + creep * years since supplier onboarded) * noise
    years_elapsed = (order_date - pd.Timestamp(sup.onboarding_date)).days / 365
    price = sup._base_cost * (1 + sup._price_creep * max(years_elapsed, 0)) * np.random.normal(1, 0.04)
    price = max(price, 0.5)

    po_rows.append(dict(po_id=po_id, supplier_id=sup_id, order_date=order_date.date(),
                         expected_delivery_date=expected_delivery.date(),
                         payment_terms_days=random.choice([15, 30, 45, 60])))

    line_id = f"LN{line_ctr:05d}"; line_ctr += 1
    line_rows.append(dict(po_line_id=line_id, po_id=po_id, product_id=prod.product_id,
                           qty_ordered=qty, unit_price=round(price, 2)))

    # --- delivery behavior driven by hidden on_time_rate ---
    is_on_time = np.random.random() < sup._on_time_rate
    if is_on_time:
        delay_days = random.randint(-2, 0)
    else:
        delay_days = random.randint(1, 25)
    actual_delivery = expected_delivery + pd.Timedelta(days=delay_days)

    # some POs not yet delivered (open) if order was recent
    is_delivered = actual_delivery <= END_DATE and random.random() > 0.03
    if is_delivered:
        qty_delivered = qty if random.random() > 0.05 else int(qty * np.random.uniform(0.7, 0.99))
        defect_qty = int(qty_delivered * np.clip(np.random.normal(sup._defect_rate, sup._defect_rate * 0.5 + 0.01), 0, 1))
        qty_accepted = qty_delivered - defect_qty

        delivery_rows.append(dict(delivery_id=f"DLV{po_num:05d}", po_id=po_id,
                                   actual_delivery_date=actual_delivery.date(),
                                   qty_delivered=qty_delivered, qty_accepted=qty_accepted,
                                   qty_rejected=defect_qty))

        if defect_qty > 0:
            quality_rows.append(dict(inspection_id=f"QC{po_num:05d}", po_line_id=line_id,
                                      inspection_date=actual_delivery.date(),
                                      defect_qty=defect_qty,
                                      defect_type=random.choice(["Dimensional", "Cosmetic", "Functional",
                                                                  "Packaging Damage", "Wrong Spec"])))

        # invoice ~ generated a few days after delivery, occasionally missing (open liability)
        if random.random() > 0.04:
            invoice_date = actual_delivery + pd.Timedelta(days=random.randint(0, 5))
            amount = round(qty_delivered * price, 2)
            payment_date = invoice_date + pd.Timedelta(days=random.choice([15, 30, 45, 60]) + random.randint(-3, 10))
            invoice_rows.append(dict(invoice_id=f"INV{po_num:05d}", po_id=po_id,
                                      invoice_date=invoice_date.date(), invoice_amount=amount,
                                      payment_date=payment_date.date()))

po_df = pd.DataFrame(po_rows)
lines_df = pd.DataFrame(line_rows)
deliveries_df = pd.DataFrame(delivery_rows)
invoices_df = pd.DataFrame(invoice_rows)
quality_df = pd.DataFrame(quality_rows)

# Inject a few dirty rows into invoices (dupes + a negative amount typo) for cleaning demo
dirty_invoices = invoices_df.copy()
dupe_inv = dirty_invoices.sample(6, random_state=2)
dirty_invoices = pd.concat([dirty_invoices, dupe_inv], ignore_index=True)
typo_idx = dirty_invoices.sample(3, random_state=3).index
dirty_invoices.loc[typo_idx, "invoice_amount"] = dirty_invoices.loc[typo_idx, "invoice_amount"] * -1

# Save "raw" (dirty) versions for the Python cleaning step, and clean versions for SQL/PowerBI
suppliers_public.to_csv(f"{OUT}/clean_suppliers.csv", index=False)
dirty_suppliers.to_csv(f"{OUT}/raw_suppliers.csv", index=False)
products.to_csv(f"{OUT}/products.csv", index=False)
po_df.to_csv(f"{OUT}/purchase_orders.csv", index=False)
lines_df.to_csv(f"{OUT}/po_lines.csv", index=False)
deliveries_df.to_csv(f"{OUT}/deliveries.csv", index=False)
invoices_df.to_csv(f"{OUT}/clean_invoices.csv", index=False)
dirty_invoices.to_csv(f"{OUT}/raw_invoices.csv", index=False)
quality_df.to_csv(f"{OUT}/quality_inspections.csv", index=False)

print("Suppliers:", len(suppliers_public))
print("Products:", len(products))
print("Purchase Orders:", len(po_df))
print("PO Lines:", len(lines_df))
print("Deliveries:", len(deliveries_df))
print("Invoices (clean):", len(invoices_df))
print("Quality Inspections:", len(quality_df))
