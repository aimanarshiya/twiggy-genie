-- Add Supabase Auth identity mapping without changing internal user IDs or foreign keys.
BEGIN;

ALTER TABLE public.users
  ADD COLUMN supabase_auth_id uuid,
  ADD COLUMN is_active boolean NOT NULL DEFAULT true,
  ADD CONSTRAINT uq_users_supabase_auth_id UNIQUE (supabase_auth_id);

CREATE INDEX ix_users_supabase_auth_id
  ON public.users USING btree (supabase_auth_id);

COMMIT;
