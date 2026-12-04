-- Team 28, Milestone 3: our own helper views and functions for the website.
-- Run after MS3_Database_Solution.sql and seed_data.sql. Every helper uses CREATE OR ALTER,
-- so the file can be run again at any time. Helpers only read data: every write goes through
-- a Milestone 2 procedure. See AGENTS.md ("Our SQL helpers") for the conventions.
USE LocalDeliveryMarketplace_Team_28;
GO

-- =============================================================================================
-- 3.3 Admin zones and platform insights
-- =============================================================================================

-- 3.3.d revenue of a day: the days that have at least one part that wasn't cancelled (the parts
-- Daily_Revenue_Report counts), so the page can open on the latest such day and offer the
-- others as shortcuts
CREATE OR ALTER VIEW dbo.h28_OrderDays
AS
SELECT CAST(o.order_date AS DATE) AS order_day,
       COUNT(DISTINCT o.order_id) AS number_of_orders
FROM dbo.Orders o
INNER JOIN dbo.SubOrder s ON s.order_id = o.order_id AND s.status <> 'Cancelled'
GROUP BY CAST(o.order_date AS DATE);
GO

-- =============================================================================================
-- 3.4 Partner and rider
-- =============================================================================================

-- 3.4.a partner login: the partner's name for the greeting and the menu, also before the
-- partner has a business (allBusinessProfiles only lists partners who have one)
CREATE OR ALTER FUNCTION dbo.h28_PartnerProfile (@partner_id INT)
RETURNS TABLE
AS
RETURN
(
    SELECT p.partner_id,
           u.first_name + ' ' + u.last_name AS partner_name
    FROM dbo.Partner p
    INNER JOIN dbo.Users u ON u.user_id = p.partner_id
    WHERE p.partner_id = @partner_id
);
GO

-- =============================================================================================
-- 3.5 Customer account, cart and checkout
-- =============================================================================================

-- 3.5.d add to cart: the product and its business, so the messages can name them
CREATE OR ALTER FUNCTION dbo.h28_ProductInfo (@product_id INT)
RETURNS TABLE
AS
RETURN
(
    SELECT p.product_id,
           p.name AS product_name,
           b.business_id,
           b.name AS business_name,
           z.zone_name AS business_zone
    FROM dbo.Product p
    INNER JOIN dbo.Business b ON b.business_id = p.business_id
    INNER JOIN dbo.Zone z ON z.zone_id = b.zone_id
    WHERE p.product_id = @product_id
);
GO

-- 3.5.d cart and 3.5.e checkout: one row per business in the cart, with its items subtotal and
-- the delivery fee Checkout_Cart will charge it (the fee of the cart address's zone, once per
-- business). The flags let the checkout page warn about what Checkout_Cart would refuse.
CREATE OR ALTER FUNCTION dbo.h28_CartBreakdown (@cart_id INT)
RETURNS TABLE
AS
RETURN
(
    SELECT ci.business_id,
           ci.business_name,
           bz.zone_name AS business_zone,
           CASE WHEN b.zone_id = a.zone_id THEN 1 ELSE 0 END AS delivers_here,
           b.status AS business_status,
           b.opening_hour,
           b.closing_hour,
           dbo.h_IsBusinessOpen(b.opening_hour, b.closing_hour, CAST(GETDATE() AS TIME)) AS is_open_now,
           b.expected_delivery_time,
           SUM(ci.quantity) AS units,
           SUM(CASE WHEN ci.is_available = 0 THEN 1 ELSE 0 END) AS unavailable_items,
           SUM(ci.line_total) AS items_subtotal,
           az.delivery_fee
    FROM dbo.h_CartItems(@cart_id) ci
    INNER JOIN dbo.Business b ON b.business_id = ci.business_id
    INNER JOIN dbo.Zone bz ON bz.zone_id = b.zone_id
    INNER JOIN dbo.Cart c ON c.cart_id = @cart_id
    INNER JOIN dbo.Address a ON a.address_id = c.address_id
    INNER JOIN dbo.Zone az ON az.zone_id = a.zone_id
    GROUP BY ci.business_id, ci.business_name, bz.zone_name, b.zone_id, a.zone_id, b.status,
             b.opening_hour, b.closing_hour, b.expected_delivery_time, az.delivery_fee
);
GO

-- 3.5.a customer home (also the landing page and the browse cards): what each Active business
-- serves, its cuisine type and food category or its pharmacy type, so the page can show a
-- matching photo and label (allBusinessProfiles only gives Restaurant or Pharmacy)
CREATE OR ALTER VIEW dbo.h28_BusinessKinds
AS
SELECT b.business_id,
       r.cuisine_type,
       r.food_category,
       ph.pharmacy_type
FROM dbo.Business b
LEFT JOIN dbo.Restaurant r ON r.business_id = b.business_id
LEFT JOIN dbo.Pharmacy ph ON ph.business_id = b.business_id
WHERE b.status = 'Active';
GO


-- =============================================================================================
-- 3.6 Customer browsing, orders and feedback
-- =============================================================================================

-- 3.6.a browse by category: categories with at least one available product in an Active business
CREATE OR ALTER VIEW dbo.h28_ProductCategories
AS
SELECT p.category,
       COUNT(DISTINCT b.business_id) AS business_count
FROM dbo.Product p
INNER JOIN dbo.Business b ON b.business_id = p.business_id
WHERE p.is_available = 1
  AND b.status = 'Active'
GROUP BY p.category;
GO

-- 3.6.a browse & search cards: Active businesses with type, zone, open-now flag and ETA
-- (avoids calling h_BusinessDetails in a loop for every card)
CREATE OR ALTER VIEW dbo.h28_ActiveBusinessCards
AS
SELECT abp.business_id,
       abp.business_name,
       abp.business_type,
       abp.zone_name,
       abp.opening_hour,
       abp.closing_hour,
       dbo.h_IsBusinessOpen(abp.opening_hour, abp.closing_hour, CAST(GETDATE() AS TIME)) AS is_open_now,
       b.expected_delivery_time
FROM dbo.allBusinessProfiles abp
INNER JOIN dbo.Business b ON b.business_id = abp.business_id
WHERE abp.status = 'Active';
GO

-- 3.6.b favorites: favorite businesses with type, zone, open-now flag, status and active flag
-- (My_Favorites covers favorite products only)
CREATE OR ALTER FUNCTION dbo.h28_MyFavoriteBusinesses (@customer_id INT)
RETURNS TABLE
AS
RETURN
(
    SELECT b.business_id,
           b.name AS business_name,
           abp.business_type,
           z.zone_name,
           dbo.h_IsBusinessOpen(b.opening_hour, b.closing_hour, CAST(GETDATE() AS TIME)) AS is_open_now,
           b.expected_delivery_time,
           b.status,
           CASE WHEN b.status = 'Active' THEN 1 ELSE 0 END AS is_active
    FROM dbo.Favorite_Business fb
    INNER JOIN dbo.Business b ON b.business_id = fb.business_id
    INNER JOIN dbo.allBusinessProfiles abp ON abp.business_id = b.business_id
    INNER JOIN dbo.Zone z ON z.zone_id = b.zone_id
    WHERE fb.customer_id = @customer_id
);
GO

-- 3.6.b favorites: enriches My_Favorites with business_id, category, pricing and zone check
CREATE OR ALTER FUNCTION dbo.h28_MyFavoriteProducts (@customer_id INT)
RETURNS TABLE
AS
RETURN
(
    SELECT mf.product_id,
           mf.product_name,
           b.business_id,
           mf.business_name,
           bz.zone_name AS business_zone,
           p.category,
           p.price,
           p.discount_amount,
           p.price - p.discount_amount AS final_price,
           mf.is_orderable,
           CASE WHEN a.zone_id IS NOT NULL AND b.zone_id = a.zone_id THEN 1 ELSE 0 END AS delivers_here
    FROM dbo.My_Favorites(@customer_id) mf
    INNER JOIN dbo.Product p ON p.product_id = mf.product_id
    INNER JOIN dbo.Business b ON b.business_id = p.business_id
    INNER JOIN dbo.Zone bz ON bz.zone_id = b.zone_id
    LEFT JOIN dbo.Address a ON a.customer_id = @customer_id AND a.is_active = 1
);
GO

-- 3.6.c order tracking: each part's progress and estimated arrival from h_OrderSubOrders and
-- ZoneDeliveryPerformance, including running-late re-estimation
CREATE OR ALTER FUNCTION dbo.h28_OrderTracking (@order_id INT)
RETURNS TABLE
AS
RETURN
(
    SELECT s.suborder_id,
           s.business_id,
           s.business_name,
           s.status,
           s.total_price,
           s.delivery_fee,
           s.delivery_id,
           s.rider_name,
           s.assigned_at,
           s.picked_up_at,
           s.delivered_at,
           s.expected_delivery_time,
           s.has_feedback,
           s.rider_rating,
           o.order_date,
           zdp.zone_name,
           zdp.avg_tracking_time AS zone_avg_tracking_time,
           CASE WHEN zdp.avg_tracking_time IS NOT NULL THEN 1 ELSE 0 END AS used_zone_history,
           calc.ride_minutes,
           calc.raw_estimated_arrival,
           CASE WHEN s.status IN ('Placed', 'Assigned', 'Picked Up')
                     AND calc.raw_estimated_arrival < GETDATE()
                THEN 1 ELSE 0 END AS is_running_late,
           CASE WHEN s.status = 'Delivered' THEN s.delivered_at
                WHEN s.status = 'Cancelled' THEN NULL
                WHEN s.status = 'Picked Up' AND calc.raw_estimated_arrival < GETDATE() THEN NULL
                WHEN s.status IN ('Placed', 'Assigned') AND calc.raw_estimated_arrival < GETDATE()
                     THEN DATEADD(MINUTE, calc.ride_minutes, GETDATE())
                ELSE calc.raw_estimated_arrival
           END AS estimated_arrival
    FROM dbo.h_OrderSubOrders(@order_id) s
    INNER JOIN dbo.Orders o ON o.order_id = @order_id
    INNER JOIN dbo.ZoneDeliveryPerformance zdp ON zdp.zone_id = o.zone_id
    CROSS APPLY (
        SELECT COALESCE(CAST(ROUND(zdp.avg_tracking_time, 0) AS INT), s.expected_delivery_time) AS ride_minutes,
               CASE WHEN s.status = 'Delivered' THEN s.delivered_at
                    WHEN s.status = 'Cancelled' THEN NULL
                    WHEN s.status = 'Picked Up'
                         THEN DATEADD(MINUTE,
                                      COALESCE(CAST(ROUND(zdp.avg_tracking_time, 0) AS INT), s.expected_delivery_time),
                                      s.picked_up_at)
                    ELSE DATEADD(MINUTE, s.expected_delivery_time, o.order_date)
               END AS raw_estimated_arrival
    ) calc
);
GO

-- 3.6.d cancel preview: whether Cancel_Order is allowed, the refund amount, and whether it
-- goes back to the customer's wallet (Cash orders get no wallet refund)
CREATE OR ALTER FUNCTION dbo.h28_CancelPreview (@order_id INT)
RETURNS TABLE
AS
RETURN
(
    SELECT o.order_id,
           o.status AS order_status,
           CASE WHEN o.status <> 'Cancelled'
                     AND NOT EXISTS (SELECT 1
                                     FROM dbo.SubOrder s
                                     WHERE s.order_id = o.order_id
                                       AND s.status IN ('Picked Up', 'Delivered'))
                THEN 1 ELSE 0 END AS can_cancel,
           p.method AS payment_method,
           CASE WHEN p.method = 'Cash' THEN CAST(0.00 AS DECIMAL(10,2))
                ELSE ISNULL(p.amount - p.refunded_amount, 0.00) END AS refund_amount,
           CASE WHEN p.method <> 'Cash'
                     AND ISNULL(p.amount - p.refunded_amount, 0.00) > 0
                THEN 1 ELSE 0 END AS goes_to_wallet,
           CASE WHEN o.voucher_id IS NOT NULL THEN 1 ELSE 0 END AS restores_voucher
    FROM dbo.Orders o
    LEFT JOIN dbo.Payment p ON p.order_id = o.order_id
    WHERE o.order_id = @order_id
);
GO
