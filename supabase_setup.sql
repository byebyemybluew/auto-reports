-- ============================================================
-- Supabase setup for the shared report dashboard
-- Run this ONCE in your Supabase project's SQL Editor.
-- (Left sidebar -> SQL Editor -> New query -> paste all -> Run)
-- ============================================================

-- 1) Table that stores the single shared state document.
CREATE TABLE IF NOT EXISTS app_state (
  id INT PRIMARY KEY DEFAULT 1,
  data JSONB NOT NULL DEFAULT '{}'::jsonb,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 2) Ensure the single row exists.
INSERT INTO app_state (id, data) VALUES (1, '{}'::jsonb)
ON CONFLICT (id) DO NOTHING;

-- 2b) Grant table-level privileges to the front-end roles.
--     Required on newer Supabase projects: RLS policies alone do NOT grant
--     access — without this the anon key gets "permission denied for table".
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.app_state TO anon, authenticated;

-- 3) Enable Row Level Security, then allow the anonymous key to read/write
--    this one row. This is safe for an internal tool: only this table is
--    exposed, and the anon key is intended for front-end use.
ALTER TABLE app_state ENABLE ROW LEVEL SECURITY;

-- Re-create the policy cleanly in case it already exists.
DROP POLICY IF EXISTS "Allow all on app_state" ON app_state;
CREATE POLICY "Allow all on app_state"
  ON app_state
  FOR ALL
  TO anon, authenticated
  USING (id = 1)
  WITH CHECK (id = 1);

-- Done. Now in Project Settings -> API copy:
--   * Project URL  -> paste into index.html SYNC_CONFIG.url
--   * anon / public key -> paste into index.html SYNC_CONFIG.anonKey
