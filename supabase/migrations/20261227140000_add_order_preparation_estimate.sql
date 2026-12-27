-- Snapshot a menu-derived preparation estimate with placed orders.
-- This is not a road ETA and no live routing is implied.
BEGIN;

ALTER TABLE public.orders
  ADD COLUMN preparation_estimate_minutes integer;

ALTER TABLE public.orders
  ADD CONSTRAINT ck_orders_preparation_estimate_positive
  CHECK (preparation_estimate_minutes IS NULL OR preparation_estimate_minutes > 0);

COMMIT;
