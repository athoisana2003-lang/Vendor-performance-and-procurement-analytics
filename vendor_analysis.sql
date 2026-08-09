-- ============================================================================
-- VENDOR PERFORMANCE & PROCUREMENT ANALYTICS
-- SQL Analysis Layer  |  SQLite dialect (portable to Postgres/SQL Server with
-- minor date-function tweaks, noted inline)
-- ============================================================================

-- ----------------------------------------------------------------------------
-- 0. SCHEMA REFERENCE
-- ----------------------------------------------------------------------------
-- suppliers(supplier_id, supplier_name, category, country, onboarding_date, tier)
-- products(product_id, product_name, category, target_unit_cost)
-- purchase_orders(po_id, supplier_id, order_date, expected_delivery_date, payment_terms_days)
-- po_lines(po_line_id, po_id, product_id, qty_ordered, unit_price)
-- deliveries(delivery_id, po_id, actual_delivery_date, qty_delivered, qty_accepted, qty_rejected)
-- invoices(invoice_id, po_id, invoice_date, invoice_amount, payment_date)
-- quality_inspections(inspection_id, po_line_id, inspection_date, defect_qty, defect_type)


-- ----------------------------------------------------------------------------
-- 1. ON-TIME DELIVERY % BY SUPPLIER
-- ----------------------------------------------------------------------------
CREATE VIEW IF NOT EXISTS v_delivery_performance AS
SELECT
    po.supplier_id,
    COUNT(*)                                                              AS orders_delivered,
    SUM(CASE WHEN d.actual_delivery_date <= po.expected_delivery_date
             THEN 1 ELSE 0 END)                                           AS orders_on_time,
    ROUND(100.0 * SUM(CASE WHEN d.actual_delivery_date <= po.expected_delivery_date
                            THEN 1 ELSE 0 END) / COUNT(*), 1)             AS on_time_pct,
    ROUND(AVG(JULIANDAY(d.actual_delivery_date) - JULIANDAY(po.expected_delivery_date)), 1)
                                                                           AS avg_days_late  -- negative = early
FROM purchase_orders po
JOIN deliveries d ON d.po_id = po.po_id
GROUP BY po.supplier_id;


-- ----------------------------------------------------------------------------
-- 2. PROCUREMENT SPEND BY SUPPLIER / CATEGORY
-- ----------------------------------------------------------------------------
CREATE VIEW IF NOT EXISTS v_spend_by_supplier AS
SELECT
    s.supplier_id,
    s.supplier_name,
    s.category,
    s.country,
    s.tier,
    COUNT(DISTINCT po.po_id)             AS total_orders,
    SUM(pl.qty_ordered * pl.unit_price)  AS total_spend,
    ROUND(AVG(pl.unit_price), 2)         AS avg_unit_price
FROM suppliers s
JOIN purchase_orders po ON po.supplier_id = s.supplier_id
JOIN po_lines pl ON pl.po_id = po.po_id
GROUP BY s.supplier_id, s.supplier_name, s.category, s.country, s.tier;


-- ----------------------------------------------------------------------------
-- 3. DEFECT / QUALITY RATE BY SUPPLIER
-- ----------------------------------------------------------------------------
CREATE VIEW IF NOT EXISTS v_quality_performance AS
SELECT
    po.supplier_id,
    SUM(d.qty_delivered)                                     AS total_units_delivered,
    SUM(d.qty_rejected)                                       AS total_units_rejected,
    ROUND(100.0 * SUM(d.qty_rejected) / NULLIF(SUM(d.qty_delivered), 0), 2) AS defect_rate_pct
FROM purchase_orders po
JOIN deliveries d ON d.po_id = po.po_id
GROUP BY po.supplier_id;


-- ----------------------------------------------------------------------------
-- 4. VENDOR SCORECARD  (the core deliverable — feeds Power BI directly)
--    Weighted composite score: On-time 40% | Quality 35% | Cost competitiveness 25%
-- ----------------------------------------------------------------------------
CREATE VIEW IF NOT EXISTS v_vendor_scorecard AS
WITH cost_bench AS (
    -- cheapest average price observed per product category = competitive benchmark
    SELECT p.category, MIN(sub.avg_price) AS best_avg_price
    FROM (
        SELECT pr.category, pl.unit_price AS avg_price, po.supplier_id
        FROM po_lines pl
        JOIN products pr ON pr.product_id = pl.product_id
        JOIN purchase_orders po ON po.po_id = pl.po_id
    ) sub
    JOIN products p ON p.category = sub.category
    GROUP BY p.category
),
supplier_cost AS (
    SELECT s.supplier_id, s.category, AVG(pl.unit_price) AS supplier_avg_price
    FROM suppliers s
    JOIN purchase_orders po ON po.supplier_id = s.supplier_id
    JOIN po_lines pl ON pl.po_id = po.po_id
    GROUP BY s.supplier_id, s.category
)
SELECT
    s.supplier_id,
    s.supplier_name,
    s.category,
    s.country,
    s.tier,
    sp.total_orders,
    sp.total_spend,
    dp.on_time_pct,
    COALESCE(qp.defect_rate_pct, 0)                                        AS defect_rate_pct,
    ROUND(100.0 * cb.best_avg_price / sc.supplier_avg_price, 1)            AS cost_competitiveness_idx, -- 100 = at market best
    ROUND(
        0.40 * COALESCE(dp.on_time_pct, 0) +
        0.35 * MAX(100 - COALESCE(qp.defect_rate_pct, 0) * 5, 0)  -- amplify defect penalty, floor at 0
      + 0.25 * MIN(100.0 * cb.best_avg_price / sc.supplier_avg_price, 100)  -- SQLite: MIN/MAX(a,b) = elementwise
    , 1)                                                                    AS composite_score
FROM suppliers s
JOIN v_spend_by_supplier sp        ON sp.supplier_id = s.supplier_id
LEFT JOIN v_delivery_performance dp ON dp.supplier_id = s.supplier_id
LEFT JOIN v_quality_performance qp  ON qp.supplier_id = s.supplier_id
LEFT JOIN supplier_cost sc          ON sc.supplier_id = s.supplier_id
LEFT JOIN cost_bench cb             ON cb.category = s.category
ORDER BY composite_score DESC;


-- ----------------------------------------------------------------------------
-- 5. VENDOR RANKINGS — Top / Bottom performers (for "who gets more/less business")
-- ----------------------------------------------------------------------------
-- Top 10 vendors by composite score (candidates for more allocation)
SELECT supplier_name, category, total_spend, on_time_pct, defect_rate_pct, composite_score
FROM v_vendor_scorecard
ORDER BY composite_score DESC
LIMIT 10;

-- Bottom 10 vendors by composite score (candidates for improvement plans / exit)
SELECT supplier_name, category, total_spend, on_time_pct, defect_rate_pct, composite_score
FROM v_vendor_scorecard
ORDER BY composite_score ASC
LIMIT 10;


-- ----------------------------------------------------------------------------
-- 6. COST SAVINGS OPPORTUNITIES
--    Where a supplier's avg price is above the category's best-observed price,
--    and there's enough volume for the gap to matter.
-- ----------------------------------------------------------------------------
WITH cost_bench AS (
    SELECT pr.category, MIN(pl.unit_price) AS best_price
    FROM po_lines pl JOIN products pr ON pr.product_id = pl.product_id
    GROUP BY pr.category
)
SELECT
    s.supplier_id, s.supplier_name, s.category,
    ROUND(AVG(pl.unit_price), 2)              AS supplier_avg_price,
    cb.best_price,
    SUM(pl.qty_ordered)                       AS total_qty,
    ROUND((AVG(pl.unit_price) - cb.best_price) * SUM(pl.qty_ordered), 0) AS est_savings_if_matched_best
FROM suppliers s
JOIN purchase_orders po ON po.supplier_id = s.supplier_id
JOIN po_lines pl ON pl.po_id = po.po_id
JOIN cost_bench cb ON cb.category = s.category
GROUP BY s.supplier_id, s.supplier_name, s.category, cb.best_price
HAVING est_savings_if_matched_best > 0
ORDER BY est_savings_if_matched_best DESC
LIMIT 15;


-- ----------------------------------------------------------------------------
-- 7. PRODUCTS THAT NEED A BACKUP SUPPLIER
--    Single-sourced (or dominated by one supplier) AND that supplier has
--    below-median reliability -> concentration risk.
-- ----------------------------------------------------------------------------
WITH product_supplier_qty AS (
    SELECT
        pl.product_id,
        po.supplier_id,
        SUM(pl.qty_ordered) AS qty_from_supplier
    FROM po_lines pl JOIN purchase_orders po ON po.po_id = pl.po_id
    GROUP BY pl.product_id, po.supplier_id
),
product_supplier_counts AS (
    SELECT product_id, COUNT(DISTINCT supplier_id) AS n_suppliers
    FROM product_supplier_qty GROUP BY product_id
),
product_supplier_mix AS (
    SELECT q.*, c.n_suppliers
    FROM product_supplier_qty q
    JOIN product_supplier_counts c ON c.product_id = q.product_id
),
product_totals AS (
    SELECT product_id, SUM(qty_from_supplier) AS total_qty
    FROM product_supplier_mix GROUP BY product_id
)
SELECT
    p.product_name, p.category,
    psm.supplier_id, s.supplier_name,
    ROUND(100.0 * psm.qty_from_supplier / pt.total_qty, 1) AS pct_of_product_volume,
    psm.n_suppliers,
    dp.on_time_pct, qp.defect_rate_pct
FROM product_supplier_mix psm
JOIN product_totals pt ON pt.product_id = psm.product_id
JOIN products p ON p.product_id = psm.product_id
JOIN suppliers s ON s.supplier_id = psm.supplier_id
LEFT JOIN v_delivery_performance dp ON dp.supplier_id = psm.supplier_id
LEFT JOIN v_quality_performance qp ON qp.supplier_id = psm.supplier_id
WHERE psm.n_suppliers <= 3                                   -- thinly sourced
  AND 100.0 * psm.qty_from_supplier / pt.total_qty > 55       -- one supplier dominates volume
  AND (dp.on_time_pct < 87 OR qp.defect_rate_pct > 2.5)       -- and that supplier is risky
ORDER BY pct_of_product_volume DESC;


-- ----------------------------------------------------------------------------
-- 8. MONTHLY SPEND & ON-TIME TREND (feeds Power BI trend line / Python matplotlib)
-- ----------------------------------------------------------------------------
SELECT
    STRFTIME('%Y-%m', po.order_date)      AS order_month,
    SUM(pl.qty_ordered * pl.unit_price)   AS monthly_spend,
    COUNT(DISTINCT po.po_id)              AS po_count
FROM purchase_orders po
JOIN po_lines pl ON pl.po_id = po.po_id
GROUP BY order_month
ORDER BY order_month;


-- ----------------------------------------------------------------------------
-- 9. PAYMENT TERMS / DAYS PAYABLE OUTSTANDING (cash-flow angle, bonus for interviews)
-- ----------------------------------------------------------------------------
SELECT
    s.supplier_id, s.supplier_name,
    ROUND(AVG(JULIANDAY(i.payment_date) - JULIANDAY(i.invoice_date)), 1) AS avg_days_to_pay,
    po.payment_terms_days
FROM invoices i
JOIN purchase_orders po ON po.po_id = i.po_id
JOIN suppliers s ON s.supplier_id = po.supplier_id
GROUP BY s.supplier_id, s.supplier_name, po.payment_terms_days
ORDER BY avg_days_to_pay DESC
LIMIT 10;
