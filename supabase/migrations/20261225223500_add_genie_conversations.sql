-- Twiggy Genie Phase 2C-2 Migration (Additive & Non-Destructive)
-- NOTE: Do NOT execute against staging or production without explicit approval.
-- Preserves all existing tables, data, constraints, grants, and migrations.
-- Adds per-customer Genie conversation and message persistence with:
--   - strict composite ownership foreign key
--   - database-level trigger validating in_reply_to_message_id belongs to the
--     same conversation and user and references a 'user' message
--   - durable cross-worker client_message_id idempotency index
--   - exact numeric(14, 8) cost storage (no floating-point)
--   - privilege lockdown (postgres owner only) and defense-in-depth RLS policies

BEGIN;

-- =============================================================================
-- 1. genie_conversations
-- =============================================================================
CREATE TABLE public.genie_conversations (
  id              uuid                   NOT NULL,
  user_id         uuid                   NOT NULL,
  title           character varying(160),
  status          character varying(20)  NOT NULL DEFAULT 'active',
  message_count   integer                NOT NULL DEFAULT 0,
  last_message_at timestamp with time zone,
  created_at      timestamp with time zone NOT NULL DEFAULT now(),
  updated_at      timestamp with time zone NOT NULL DEFAULT now(),
  CONSTRAINT genie_conversations_pkey PRIMARY KEY (id),
  CONSTRAINT genie_conversations_user_id_fkey
    FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE,
  CONSTRAINT uq_genie_conversations_id_user UNIQUE (id, user_id),
  CONSTRAINT ck_genie_conversations_status
    CHECK (status IN ('active', 'archived')),
  CONSTRAINT ck_genie_conversations_message_count_nonneg
    CHECK (message_count >= 0),
  CONSTRAINT ck_genie_conversations_title_nonempty
    CHECK (title IS NULL OR char_length(btrim(title)) > 0)
);

CREATE INDEX ix_genie_conversations_user_last_msg
  ON public.genie_conversations USING btree (user_id, last_message_at DESC NULLS LAST, created_at DESC, id DESC);

CREATE INDEX ix_genie_conversations_user_status_last_msg
  ON public.genie_conversations USING btree (user_id, status, last_message_at DESC NULLS LAST, created_at DESC);

-- =============================================================================
-- 2. genie_messages (append-only transcript; hard-deleted via CASCADE)
-- =============================================================================
CREATE TABLE public.genie_messages (
  id                        uuid                   NOT NULL,
  conversation_id           uuid                   NOT NULL,
  user_id                   uuid                   NOT NULL,
  seq                       integer                NOT NULL,
  role                      character varying(20)  NOT NULL,
  content                   text                   NOT NULL,
  client_message_id         character varying(128),
  message_sha256            character varying(64),
  in_reply_to_message_id    uuid,
  cards_json                json,
  tool_calls_json           json,
  pending_actions_json      json,
  warnings_json             json,
  prompt_injection_detected boolean                NOT NULL DEFAULT false,
  model                     character varying(100),
  input_tokens              integer,
  output_tokens             integer,
  thought_tokens            integer,
  tool_use_tokens           integer,
  cached_tokens             integer,
  total_tokens              integer,
  estimated_cost_usd        numeric(14, 8),
  created_at                timestamp with time zone NOT NULL DEFAULT now(),
  CONSTRAINT genie_messages_pkey PRIMARY KEY (id),
  -- Composite FK guarantees a message can NEVER belong to a different user
  -- than its parent conversation at the database engine level.
  CONSTRAINT genie_messages_conversation_user_fkey
    FOREIGN KEY (conversation_id, user_id)
    REFERENCES public.genie_conversations(id, user_id)
    ON DELETE CASCADE,
  CONSTRAINT genie_messages_user_id_fkey
    FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE,
  CONSTRAINT genie_messages_in_reply_to_fkey
    FOREIGN KEY (in_reply_to_message_id)
    REFERENCES public.genie_messages(id)
    ON DELETE SET NULL,
  CONSTRAINT uq_genie_messages_conversation_seq UNIQUE (conversation_id, seq),
  CONSTRAINT ck_genie_messages_seq_positive CHECK (seq >= 1),
  CONSTRAINT ck_genie_messages_role CHECK (role IN ('user', 'assistant')),
  CONSTRAINT ck_genie_messages_content_length
    CHECK (char_length(btrim(content)) >= 1 AND char_length(content) <= 16000),
  CONSTRAINT ck_genie_messages_client_msg_role
    CHECK (client_message_id IS NULL OR role = 'user'),
  CONSTRAINT ck_genie_messages_client_msg_nonempty
    CHECK (client_message_id IS NULL OR char_length(btrim(client_message_id)) >= 1),
  CONSTRAINT ck_genie_messages_sha_pairing
    CHECK (
      (client_message_id IS NULL AND message_sha256 IS NULL)
      OR (
        client_message_id IS NOT NULL
        AND message_sha256 IS NOT NULL
        AND message_sha256 ~ '^[0-9a-f]{64}$'
      )
    ),
  CONSTRAINT ck_genie_messages_reply_role
    CHECK (in_reply_to_message_id IS NULL OR role = 'assistant'),
  CONSTRAINT ck_genie_messages_no_self_reply
    CHECK (in_reply_to_message_id IS NULL OR in_reply_to_message_id <> id),
  CONSTRAINT ck_genie_messages_prompt_injection_role
    CHECK (prompt_injection_detected = false OR role = 'assistant'),
  CONSTRAINT ck_genie_messages_model_role
    CHECK (model IS NULL OR role = 'assistant'),
  CONSTRAINT ck_genie_messages_input_tokens_nonneg
    CHECK (input_tokens IS NULL OR input_tokens >= 0),
  CONSTRAINT ck_genie_messages_output_tokens_nonneg
    CHECK (output_tokens IS NULL OR output_tokens >= 0),
  CONSTRAINT ck_genie_messages_thought_tokens_nonneg
    CHECK (thought_tokens IS NULL OR thought_tokens >= 0),
  CONSTRAINT ck_genie_messages_tool_use_tokens_nonneg
    CHECK (tool_use_tokens IS NULL OR tool_use_tokens >= 0),
  CONSTRAINT ck_genie_messages_cached_tokens_nonneg
    CHECK (cached_tokens IS NULL OR cached_tokens >= 0),
  CONSTRAINT ck_genie_messages_total_tokens_nonneg
    CHECK (total_tokens IS NULL OR total_tokens >= 0),
  CONSTRAINT ck_genie_messages_cost_nonneg
    CHECK (estimated_cost_usd IS NULL OR estimated_cost_usd >= 0)
);

CREATE INDEX ix_genie_messages_conversation_seq
  ON public.genie_messages USING btree (conversation_id, seq);

CREATE INDEX ix_genie_messages_user_id
  ON public.genie_messages USING btree (user_id);

CREATE INDEX ix_genie_messages_created_at
  ON public.genie_messages USING btree (created_at);

-- Durable cross-worker idempotency for retried POST /api/genie/chat requests.
CREATE UNIQUE INDEX uq_genie_messages_user_client_msg_id
  ON public.genie_messages USING btree (user_id, client_message_id)
  WHERE (client_message_id IS NOT NULL AND role = 'user');

-- At most one persisted assistant reply per user message.
CREATE UNIQUE INDEX uq_genie_messages_in_reply_to
  ON public.genie_messages USING btree (in_reply_to_message_id)
  WHERE (in_reply_to_message_id IS NOT NULL);

-- =============================================================================
-- 3. Trigger enforcing same-conversation, same-user, role='user' reply target
-- =============================================================================
CREATE OR REPLACE FUNCTION public.fn_validate_genie_message_reply()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = pg_catalog, public
AS $$
DECLARE
  v_parent_conversation_id uuid;
  v_parent_user_id         uuid;
  v_parent_role            character varying(20);
BEGIN
  IF NEW.in_reply_to_message_id IS NULL THEN
    RETURN NEW;
  END IF;

  IF NEW.in_reply_to_message_id = NEW.id THEN
    RAISE EXCEPTION 'genie_messages.in_reply_to_message_id cannot reference itself.'
      USING ERRCODE = 'check_violation';
  END IF;

  SELECT m.conversation_id, m.user_id, m.role
    INTO v_parent_conversation_id, v_parent_user_id, v_parent_role
  FROM public.genie_messages m
  WHERE m.id = NEW.in_reply_to_message_id;

  IF NOT FOUND THEN
    RAISE EXCEPTION 'Referenced reply message % does not exist.', NEW.in_reply_to_message_id
      USING ERRCODE = 'foreign_key_violation';
  END IF;

  IF v_parent_conversation_id <> NEW.conversation_id THEN
    RAISE EXCEPTION 'in_reply_to_message_id must belong to the same conversation.'
      USING ERRCODE = 'check_violation';
  END IF;

  IF v_parent_user_id <> NEW.user_id THEN
    RAISE EXCEPTION 'in_reply_to_message_id must belong to the same user.'
      USING ERRCODE = 'check_violation';
  END IF;

  IF v_parent_role <> 'user' THEN
    RAISE EXCEPTION 'in_reply_to_message_id must reference a user message.'
      USING ERRCODE = 'check_violation';
  END IF;

  RETURN NEW;
END;
$$;

REVOKE ALL ON FUNCTION public.fn_validate_genie_message_reply() FROM PUBLIC, "anon", "authenticated", "service_role";

CREATE TRIGGER trg_validate_genie_message_reply
  BEFORE INSERT OR UPDATE OF in_reply_to_message_id, conversation_id, user_id, role
  ON public.genie_messages
  FOR EACH ROW
  EXECUTE FUNCTION public.fn_validate_genie_message_reply();

-- =============================================================================
-- 4. Privilege lockdown (matches 20261223203000_add_commerce_tables.sql)
--    FastAPI connects server-side as the postgres owner role; PostgREST roles
--    have zero direct table grants.
-- =============================================================================
REVOKE ALL ON TABLE
  public.genie_conversations,
  public.genie_messages
FROM "anon", "authenticated", "service_role";

GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE
  public.genie_conversations,
  public.genie_messages
TO "postgres";

ALTER TABLE public.genie_conversations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.genie_messages ENABLE ROW LEVEL SECURITY;

-- =============================================================================
-- 5. Defense-in-depth RLS policies (using supabase_auth_id + initPlan caching)
-- =============================================================================
CREATE POLICY genie_conversations_select_own
  ON public.genie_conversations
  FOR SELECT
  TO authenticated
  USING (
    EXISTS (
      SELECT 1
      FROM public.users u
      WHERE u.id = genie_conversations.user_id
        AND u.supabase_auth_id = (SELECT auth.uid())
        AND u.is_active = true
    )
  );

CREATE POLICY genie_conversations_insert_own
  ON public.genie_conversations
  FOR INSERT
  TO authenticated
  WITH CHECK (
    EXISTS (
      SELECT 1
      FROM public.users u
      WHERE u.id = genie_conversations.user_id
        AND u.supabase_auth_id = (SELECT auth.uid())
        AND u.is_active = true
    )
  );

CREATE POLICY genie_conversations_update_own
  ON public.genie_conversations
  FOR UPDATE
  TO authenticated
  USING (
    EXISTS (
      SELECT 1
      FROM public.users u
      WHERE u.id = genie_conversations.user_id
        AND u.supabase_auth_id = (SELECT auth.uid())
        AND u.is_active = true
    )
  )
  WITH CHECK (
    EXISTS (
      SELECT 1
      FROM public.users u
      WHERE u.id = genie_conversations.user_id
        AND u.supabase_auth_id = (SELECT auth.uid())
        AND u.is_active = true
    )
  );

CREATE POLICY genie_conversations_delete_own
  ON public.genie_conversations
  FOR DELETE
  TO authenticated
  USING (
    EXISTS (
      SELECT 1
      FROM public.users u
      WHERE u.id = genie_conversations.user_id
        AND u.supabase_auth_id = (SELECT auth.uid())
        AND u.is_active = true
    )
  );

CREATE POLICY genie_messages_select_own
  ON public.genie_messages
  FOR SELECT
  TO authenticated
  USING (
    EXISTS (
      SELECT 1
      FROM public.users u
      WHERE u.id = genie_messages.user_id
        AND u.supabase_auth_id = (SELECT auth.uid())
        AND u.is_active = true
    )
  );

CREATE POLICY genie_messages_insert_own
  ON public.genie_messages
  FOR INSERT
  TO authenticated
  WITH CHECK (
    EXISTS (
      SELECT 1
      FROM public.users u
      WHERE u.id = genie_messages.user_id
        AND u.supabase_auth_id = (SELECT auth.uid())
        AND u.is_active = true
    )
    AND EXISTS (
      SELECT 1
      FROM public.genie_conversations c
      WHERE c.id = genie_messages.conversation_id
        AND c.user_id = genie_messages.user_id
    )
  );

CREATE POLICY genie_messages_delete_own
  ON public.genie_messages
  FOR DELETE
  TO authenticated
  USING (
    EXISTS (
      SELECT 1
      FROM public.users u
      WHERE u.id = genie_messages.user_id
        AND u.supabase_auth_id = (SELECT auth.uid())
        AND u.is_active = true
    )
  );

-- No UPDATE policy on genie_messages: persisted transcripts are append-only.
-- Hard deletion of a conversation cascades to all its messages.

COMMIT;
