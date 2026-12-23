-- Twiggy Genie Phase 2 Migration (Additive & Non-Destructive)
-- NOTE: Do NOT execute against production without explicit review and approval.
-- Preserves all existing public.restaurants (120 rows) and public.dishes (3,000 rows).
-- Monetary amounts in new tables are stored as integer paise (INR * 100) — never floating-point.

BEGIN;

-- =============================================================================
-- 1. Hardening existing catalog tables with verified CHECK constraints
-- =============================================================================
ALTER TABLE public.restaurants
  ADD CONSTRAINT ck_restaurants_rating_range CHECK (rating >= 0 AND rating <= 5),
  ADD CONSTRAINT ck_restaurants_price_band_range CHECK (price_band >= 1 AND price_band <= 4);

ALTER TABLE public.dishes
  ADD CONSTRAINT ck_dishes_veg_type CHECK (veg_type IN ('veg', 'egg', 'nonveg')),
  ADD CONSTRAINT ck_dishes_spice_level_range CHECK (spice_level >= 0 AND spice_level <= 5),
  ADD CONSTRAINT ck_dishes_price_positive CHECK (price > 0),
  ADD CONSTRAINT ck_dishes_prep_minutes_positive CHECK (prep_minutes > 0),
  ADD CONSTRAINT ck_dishes_rating_range CHECK (rating >= 0 AND rating <= 5);

-- Tighten residual DDL-ish grants captured in remote_schema.sql
REVOKE ALL ON TABLE public.restaurants FROM "anon", "authenticated", "service_role";
REVOKE ALL ON TABLE public.dishes FROM "anon", "authenticated", "service_role";

-- =============================================================================
-- 2. users
-- =============================================================================
CREATE TABLE public.users (
  id            uuid                   NOT NULL,
  external_id   character varying(128),
  email         character varying(320),
  password_hash character varying(255),
  profile_json  json,
  created_at    timestamp with time zone NOT NULL DEFAULT now(),
  updated_at    timestamp with time zone NOT NULL DEFAULT now(),
  CONSTRAINT users_pkey PRIMARY KEY (id),
  CONSTRAINT uq_users_external_id UNIQUE (external_id),
  CONSTRAINT uq_users_email UNIQUE (email)
);

CREATE INDEX ix_users_external_id ON public.users USING btree (external_id);
CREATE INDEX ix_users_email ON public.users USING btree (email);

-- =============================================================================
-- 3. carts (single-restaurant active cart per user)
-- =============================================================================
CREATE TABLE public.carts (
  id            uuid                  NOT NULL,
  user_id       uuid                  NOT NULL,
  restaurant_id character varying(10),
  status        character varying(20) NOT NULL DEFAULT 'active',
  version       integer               NOT NULL DEFAULT 1,
  created_at    timestamp with time zone NOT NULL DEFAULT now(),
  updated_at    timestamp with time zone NOT NULL DEFAULT now(),
  CONSTRAINT carts_pkey PRIMARY KEY (id),
  CONSTRAINT carts_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE,
  CONSTRAINT carts_restaurant_id_fkey FOREIGN KEY (restaurant_id) REFERENCES public.restaurants(id) ON DELETE RESTRICT,
  CONSTRAINT ck_carts_status CHECK (status IN ('active', 'checked_out', 'abandoned')),
  CONSTRAINT ck_carts_version_positive CHECK (version >= 1)
);

CREATE INDEX ix_carts_user_id ON public.carts USING btree (user_id);
CREATE INDEX ix_carts_restaurant_id ON public.carts USING btree (restaurant_id);
CREATE INDEX ix_carts_status ON public.carts USING btree (status);
CREATE UNIQUE INDEX uq_carts_one_active_per_user
  ON public.carts USING btree (user_id)
  WHERE (status = 'active');

-- =============================================================================
-- 4. cart_items
-- =============================================================================
CREATE TABLE public.cart_items (
  id                        uuid                  NOT NULL,
  cart_id                   uuid                  NOT NULL,
  dish_id                   character varying(10) NOT NULL,
  quantity                  integer               NOT NULL,
  unit_price_snapshot_paise bigint                NOT NULL,
  created_at                timestamp with time zone NOT NULL DEFAULT now(),
  updated_at                timestamp with time zone NOT NULL DEFAULT now(),
  CONSTRAINT cart_items_pkey PRIMARY KEY (id),
  CONSTRAINT cart_items_cart_id_fkey FOREIGN KEY (cart_id) REFERENCES public.carts(id) ON DELETE CASCADE,
  CONSTRAINT cart_items_dish_id_fkey FOREIGN KEY (dish_id) REFERENCES public.dishes(id) ON DELETE RESTRICT,
  CONSTRAINT uq_cart_items_cart_dish UNIQUE (cart_id, dish_id),
  CONSTRAINT ck_cart_items_quantity_range CHECK (quantity >= 1 AND quantity <= 50),
  CONSTRAINT ck_cart_items_unit_price_positive CHECK (unit_price_snapshot_paise > 0)
);

CREATE INDEX ix_cart_items_cart_id ON public.cart_items USING btree (cart_id);
CREATE INDEX ix_cart_items_dish_id ON public.cart_items USING btree (dish_id);

-- =============================================================================
-- 5. order_confirmations (short-lived preview confirmation binding)
-- =============================================================================
CREATE TABLE public.order_confirmations (
  id                          uuid                  NOT NULL,
  user_id                     uuid                  NOT NULL,
  cart_id                     uuid                  NOT NULL,
  restaurant_id               character varying(10) NOT NULL,
  cart_version                integer               NOT NULL,
  preview_hash                character varying(64) NOT NULL,
  subtotal_paise              bigint                NOT NULL,
  total_paise                 bigint                NOT NULL,
  currency                    character varying(3)  NOT NULL DEFAULT 'INR',
  requires_reconfirmation     boolean               NOT NULL DEFAULT false,
  reconfirmed_above_threshold boolean               NOT NULL DEFAULT false,
  snapshot_json               json                  NOT NULL,
  expires_at                  timestamp with time zone NOT NULL,
  consumed_at                 timestamp with time zone,
  created_at                  timestamp with time zone NOT NULL DEFAULT now(),
  CONSTRAINT order_confirmations_pkey PRIMARY KEY (id),
  CONSTRAINT order_confirmations_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE,
  CONSTRAINT order_confirmations_cart_id_fkey FOREIGN KEY (cart_id) REFERENCES public.carts(id) ON DELETE CASCADE,
  CONSTRAINT order_confirmations_restaurant_id_fkey FOREIGN KEY (restaurant_id) REFERENCES public.restaurants(id) ON DELETE RESTRICT,
  CONSTRAINT ck_order_confirmations_cart_version CHECK (cart_version >= 1),
  CONSTRAINT ck_order_confirmations_subtotal_nonneg CHECK (subtotal_paise >= 0),
  CONSTRAINT ck_order_confirmations_total_nonneg CHECK (total_paise >= 0),
  CONSTRAINT ck_order_confirmations_currency CHECK (currency = 'INR')
);

CREATE INDEX ix_order_confirmations_user_id ON public.order_confirmations USING btree (user_id);
CREATE INDEX ix_order_confirmations_cart_id ON public.order_confirmations USING btree (cart_id);
CREATE INDEX ix_order_confirmations_restaurant_id ON public.order_confirmations USING btree (restaurant_id);
CREATE INDEX ix_order_confirmations_preview_hash ON public.order_confirmations USING btree (preview_hash);
CREATE INDEX ix_order_confirmations_expires_at ON public.order_confirmations USING btree (expires_at);

-- =============================================================================
-- 6. orders
-- =============================================================================
CREATE TABLE public.orders (
  id                  uuid                   NOT NULL,
  user_id             uuid                   NOT NULL,
  cart_id             uuid                   NOT NULL,
  restaurant_id       character varying(10)  NOT NULL,
  confirmation_id     uuid                   NOT NULL,
  idempotency_key     character varying(128),
  status              character varying(30)  NOT NULL DEFAULT 'confirmed',
  subtotal_paise      bigint                 NOT NULL,
  total_paise         bigint                 NOT NULL,
  currency            character varying(3)   NOT NULL DEFAULT 'INR',
  is_simulated_status boolean                NOT NULL DEFAULT false,
  cancellation_reason text,
  cancelled_at        timestamp with time zone,
  created_at          timestamp with time zone NOT NULL DEFAULT now(),
  updated_at          timestamp with time zone NOT NULL DEFAULT now(),
  CONSTRAINT orders_pkey PRIMARY KEY (id),
  CONSTRAINT orders_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE RESTRICT,
  CONSTRAINT orders_cart_id_fkey FOREIGN KEY (cart_id) REFERENCES public.carts(id) ON DELETE RESTRICT,
  CONSTRAINT orders_restaurant_id_fkey FOREIGN KEY (restaurant_id) REFERENCES public.restaurants(id) ON DELETE RESTRICT,
  CONSTRAINT orders_confirmation_id_fkey FOREIGN KEY (confirmation_id) REFERENCES public.order_confirmations(id) ON DELETE RESTRICT,
  CONSTRAINT uq_orders_confirmation_id UNIQUE (confirmation_id),
  CONSTRAINT uq_orders_user_idempotency_key UNIQUE (user_id, idempotency_key),
  CONSTRAINT ck_orders_status CHECK (status IN ('confirmed', 'preparing', 'out_for_delivery', 'delivered', 'cancelled')),
  CONSTRAINT ck_orders_subtotal_nonneg CHECK (subtotal_paise >= 0),
  CONSTRAINT ck_orders_total_nonneg CHECK (total_paise >= 0),
  CONSTRAINT ck_orders_currency CHECK (currency = 'INR')
);

CREATE INDEX ix_orders_user_id ON public.orders USING btree (user_id);
CREATE INDEX ix_orders_cart_id ON public.orders USING btree (cart_id);
CREATE INDEX ix_orders_restaurant_id ON public.orders USING btree (restaurant_id);
CREATE INDEX ix_orders_idempotency_key ON public.orders USING btree (idempotency_key);
CREATE INDEX ix_orders_status ON public.orders USING btree (status);

-- =============================================================================
-- 7. order_items
-- =============================================================================
CREATE TABLE public.order_items (
  id                        uuid                   NOT NULL,
  order_id                  uuid                   NOT NULL,
  dish_id                   character varying(10)  NOT NULL,
  dish_name_snapshot        character varying(200) NOT NULL,
  quantity                  integer                NOT NULL,
  unit_price_snapshot_paise bigint                 NOT NULL,
  line_total_paise          bigint                 NOT NULL,
  CONSTRAINT order_items_pkey PRIMARY KEY (id),
  CONSTRAINT order_items_order_id_fkey FOREIGN KEY (order_id) REFERENCES public.orders(id) ON DELETE CASCADE,
  CONSTRAINT order_items_dish_id_fkey FOREIGN KEY (dish_id) REFERENCES public.dishes(id) ON DELETE RESTRICT,
  CONSTRAINT ck_order_items_quantity_positive CHECK (quantity >= 1),
  CONSTRAINT ck_order_items_unit_price_positive CHECK (unit_price_snapshot_paise > 0),
  CONSTRAINT ck_order_items_line_total_exact CHECK (line_total_paise = quantity * unit_price_snapshot_paise)
);

CREATE INDEX ix_order_items_order_id ON public.order_items USING btree (order_id);
CREATE INDEX ix_order_items_dish_id ON public.order_items USING btree (dish_id);

-- =============================================================================
-- 8. order_events (immutable lifecycle & cancellation audit trail)
-- =============================================================================
CREATE TABLE public.order_events (
  id            uuid                  NOT NULL,
  order_id      uuid                  NOT NULL,
  actor_user_id uuid,
  event_type    character varying(50) NOT NULL,
  from_status   character varying(30),
  to_status     character varying(30),
  reason        text,
  metadata_json json,
  created_at    timestamp with time zone NOT NULL DEFAULT now(),
  CONSTRAINT order_events_pkey PRIMARY KEY (id),
  CONSTRAINT order_events_order_id_fkey FOREIGN KEY (order_id) REFERENCES public.orders(id) ON DELETE CASCADE,
  CONSTRAINT order_events_actor_user_id_fkey FOREIGN KEY (actor_user_id) REFERENCES public.users(id) ON DELETE SET NULL
);

CREATE INDEX ix_order_events_order_id ON public.order_events USING btree (order_id);
CREATE INDEX ix_order_events_actor_user_id ON public.order_events USING btree (actor_user_id);
CREATE INDEX ix_order_events_event_type ON public.order_events USING btree (event_type);

-- =============================================================================
-- 9. Lock down new private tables (backend connects as postgres owner role)
-- =============================================================================
REVOKE ALL ON TABLE
  public.users,
  public.carts,
  public.cart_items,
  public.order_confirmations,
  public.orders,
  public.order_items,
  public.order_events
FROM "anon", "authenticated", "service_role";

GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE
  public.users,
  public.carts,
  public.cart_items,
  public.order_confirmations,
  public.orders,
  public.order_items,
  public.order_events
TO "postgres";

ALTER TABLE public.users ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.carts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cart_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.order_confirmations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.orders ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.order_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.order_events ENABLE ROW LEVEL SECURITY;

COMMIT;
