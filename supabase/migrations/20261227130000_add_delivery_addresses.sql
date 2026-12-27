-- Add customer-owned delivery addresses and immutable order destination snapshots.
-- This migration is additive and is never executed automatically by the backend.
BEGIN;

CREATE TABLE public.delivery_addresses (
  id             uuid                   NOT NULL,
  user_id        uuid                   NOT NULL,
  label          character varying(40)  NOT NULL,
  recipient_name character varying(100) NOT NULL,
  phone_number   character varying(20),
  house_details  character varying(200) NOT NULL,
  street_locality character varying(200) NOT NULL,
  city           character varying(100) NOT NULL,
  state          character varying(100) NOT NULL,
  postal_code    character varying(12)  NOT NULL,
  country        character varying(80)  NOT NULL DEFAULT 'India',
  latitude       double precision,
  longitude      double precision,
  is_default     boolean                NOT NULL DEFAULT false,
  created_at     timestamp with time zone NOT NULL DEFAULT now(),
  updated_at     timestamp with time zone NOT NULL DEFAULT now(),
  CONSTRAINT delivery_addresses_pkey PRIMARY KEY (id),
  CONSTRAINT delivery_addresses_user_id_fkey FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE,
  CONSTRAINT ck_delivery_addresses_postal_code CHECK (postal_code ~ '^[1-9][0-9]{5}$'),
  CONSTRAINT ck_delivery_addresses_latitude CHECK (latitude IS NULL OR latitude BETWEEN -90 AND 90),
  CONSTRAINT ck_delivery_addresses_longitude CHECK (longitude IS NULL OR longitude BETWEEN -180 AND 180),
  CONSTRAINT ck_delivery_addresses_coordinate_pair CHECK ((latitude IS NULL) = (longitude IS NULL))
);

CREATE INDEX ix_delivery_addresses_user_id ON public.delivery_addresses USING btree (user_id);
CREATE INDEX ix_delivery_addresses_city ON public.delivery_addresses USING btree (city);
CREATE INDEX ix_delivery_addresses_is_default ON public.delivery_addresses USING btree (is_default);
CREATE UNIQUE INDEX uq_delivery_addresses_one_default_per_user
  ON public.delivery_addresses USING btree (user_id) WHERE is_default;

ALTER TABLE public.orders
  ADD COLUMN delivery_address_snapshot json;

ALTER TABLE public.delivery_addresses ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.delivery_addresses FROM "anon", "authenticated", "service_role";
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.delivery_addresses TO "postgres";

COMMIT;
