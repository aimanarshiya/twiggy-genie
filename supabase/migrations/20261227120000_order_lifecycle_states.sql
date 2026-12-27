-- NON-BACKWARD-COMPATIBLE status/data transition. Do not run while the old
-- backend is serving traffic: it writes 'confirmed', which this migration
-- removes from the database constraint, and its cancellation path does not
-- recognize migrated 'placed' orders. Use a coordinated staging cutover.
-- Apply only after review to the intended non-production database; application
-- startup never applies migrations. There is no lossless down migration after
-- new lifecycle statuses have been written.
-- Historical order_events rows are intentionally preserved verbatim. The API
-- serializer presents legacy confirmed snapshots as placed in the new vocabulary.
BEGIN;

ALTER TABLE public.orders
  ALTER COLUMN status DROP DEFAULT;

ALTER TABLE public.orders
  DROP CONSTRAINT ck_orders_status;

UPDATE public.orders
SET status = 'placed'
WHERE status = 'confirmed';

ALTER TABLE public.orders
  ADD CONSTRAINT ck_orders_status CHECK (
    status IN ('placed', 'accepted', 'preparing', 'out_for_delivery', 'delivered', 'cancelled')
  );

ALTER TABLE public.orders
  ALTER COLUMN status SET DEFAULT 'placed';

COMMIT;
