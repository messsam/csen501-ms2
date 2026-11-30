-- Team 28, Milestone 3: our own helper views and functions for the website.
-- Run after MS3_Database_Solution.sql and seed_data.sql. Every helper uses CREATE OR ALTER,
-- so the file can be run again at any time. Helpers only read data: every write goes through
-- a Milestone 2 procedure. See AGENTS.md ("Our SQL helpers") for the conventions.
USE LocalDeliveryMarketplace_Team_00;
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
