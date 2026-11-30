-- Run in the Supabase SQL Editor (safe to run more than once).
-- Adds: admin-managed LLM settings, stored documents + field locations for the
-- side-by-side review screen, and new extracted fields.

-- 1. LLM settings (one row, id = 'llm'). Only the backend's service role can read it:
--    the encrypted API key must never be reachable with the anon/authenticated keys.
CREATE TABLE IF NOT EXISTS app_settings (
    id TEXT PRIMARY KEY,
    model TEXT NOT NULL DEFAULT 'claude-opus-5-5',
    effort TEXT NOT NULL DEFAULT 'medium',
    fallback_model TEXT DEFAULT 'claude-sonnet-5-5',
    api_key_encrypted TEXT,
    updated_by TEXT,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);
ALTER TABLE app_settings ENABLE ROW LEVEL SECURITY;   -- no policies: only service_role bypasses RLS
REVOKE ALL ON public.app_settings FROM anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.app_settings TO service_role;

INSERT INTO app_settings (id) VALUES ('llm') ON CONFLICT (id) DO NOTHING;

-- 2. Invoices: original document, evidence locations, review warnings, new totals
ALTER TABLE invoices ADD COLUMN IF NOT EXISTS document_id TEXT;
ALTER TABLE invoices ADD COLUMN IF NOT EXISTS field_locations JSONB DEFAULT '[]'::jsonb;
ALTER TABLE invoices ADD COLUMN IF NOT EXISTS warnings JSONB DEFAULT '[]'::jsonb;
ALTER TABLE invoices ADD COLUMN IF NOT EXISTS model_used TEXT;
ALTER TABLE invoices ADD COLUMN IF NOT EXISTS shipping DECIMAL;
ALTER TABLE invoices ADD COLUMN IF NOT EXISTS amount_due DECIMAL;

ALTER TABLE invoices ADD COLUMN IF NOT EXISTS extracted_data JSONB;   -- snapshot used by the review screen

ALTER TABLE invoice_items ADD COLUMN IF NOT EXISTS tax_rate DECIMAL;
ALTER TABLE invoice_items ADD COLUMN IF NOT EXISTS position INTEGER;     -- keeps the printed order

-- 3. Private storage bucket for originals and rendered pages
--    (the backend also creates it on first use if missing).
INSERT INTO storage.buckets (id, name, public)
VALUES ('invoice-documents', 'invoice-documents', false)
ON CONFLICT (id) DO NOTHING;
