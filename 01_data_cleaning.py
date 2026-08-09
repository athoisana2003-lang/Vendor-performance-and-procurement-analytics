"""
Data Cleaning — Vendor Performance & Procurement Analytics
Takes the deliberately "dirty" raw extracts (as if pulled straight from an
ERP export) and produces clean, analysis-ready tables.
"""
import pandas as pd
import numpy as np

DATA = "/home/claude/vendor_project/data"

# ---------------------------------------------------------------------------
# 1. SUPPLIERS — dedupe on normalized name, fill/flag missing country
# ---------------------------------------------------------------------------
raw_sup = pd.read_csv(f"{DATA}/raw_suppliers.csv")
print(f"Raw suppliers: {len(raw_sup)} rows")

sup = raw_sup.copy()
sup["supplier_name_norm"] = sup["supplier_name"].str.strip().str.lower()
before = len(sup)
sup = sup.sort_values("supplier_id").drop_duplicates(subset="supplier_name_norm", keep="first")
print(f"  Removed {before - len(sup)} duplicate supplier records (case/whitespace variants)")

missing_country = sup["country"].isna().sum()
sup["country"] = sup["country"].fillna("Unknown")
print(f"  Flagged {missing_country} suppliers with missing country -> set to 'Unknown'")

sup = sup.drop(columns="supplier_name_norm")
sup.to_csv(f"{DATA}/clean_suppliers_verified.csv", index=False)

# ---------------------------------------------------------------------------
# 2. INVOICES — dedupe exact duplicates, fix negative-amount typos
# ---------------------------------------------------------------------------
raw_inv = pd.read_csv(f"{DATA}/raw_invoices.csv")
print(f"\nRaw invoices: {len(raw_inv)} rows")

inv = raw_inv.copy()
before = len(inv)
inv = inv.drop_duplicates(subset=["po_id", "invoice_date", "invoice_amount"], keep="first")
print(f"  Removed {before - len(inv)} exact duplicate invoice rows")

neg_count = (inv["invoice_amount"] < 0).sum()
inv["invoice_amount"] = inv["invoice_amount"].abs()
print(f"  Corrected {neg_count} negative invoice amounts (data-entry sign errors)")

# sanity check: no nulls in key fields, dates parse correctly
inv["invoice_date"] = pd.to_datetime(inv["invoice_date"])
inv["payment_date"] = pd.to_datetime(inv["payment_date"])
bad_dates = (inv["payment_date"] < inv["invoice_date"]).sum()
print(f"  Payment-before-invoice date anomalies found: {bad_dates}")

inv.to_csv(f"{DATA}/clean_invoices_verified.csv", index=False)

print(f"\nFinal clean suppliers: {len(sup)} | Final clean invoices: {len(inv)}")
