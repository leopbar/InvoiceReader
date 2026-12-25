-- Baseline schema for the self-hosted PostgreSQL database.
-- Applied by `python -m backend.migrate`. Do not edit once deployed: add 002_*.sql instead.

-- ─── Users and login ────────────────────────────────────────────────────────

CREATE TABLE users (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email         TEXT NOT NULL,
    password_hash TEXT,                        -- bcrypt; NULL = no password yet, sign-in refused
    role          TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('admin', 'user')),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX users_email_key ON users (lower(email));

CREATE TABLE sessions (
    token_hash BYTEA PRIMARY KEY,              -- SHA-256 of the token the browser holds
    user_id    UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX sessions_user_id_idx ON sessions (user_id);

CREATE TABLE login_failures (                  -- slows down password guessing
    email TEXT NOT NULL,
    ip    TEXT NOT NULL,
    at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX login_failures_lookup_idx ON login_failures (email, ip, at);

-- ─── Invoices ───────────────────────────────────────────────────────────────

CREATE TABLE suppliers (
    id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name       TEXT,
    address    TEXT,
    email      TEXT,
    phone      TEXT,
    tax_id     TEXT,
    created_at TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX suppliers_name_idx ON suppliers (name);

CREATE TABLE invoices (
    id                 UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    supplier_id        UUID REFERENCES suppliers(id),
    invoice_number     TEXT,
    invoice_date       DATE,
    due_date           DATE,
    currency           TEXT DEFAULT 'USD',
    subtotal           NUMERIC,
    tax_amount         NUMERIC,
    discount           NUMERIC,
    shipping           NUMERIC,
    total_amount       NUMERIC,
    amount_due         NUMERIC,
    payment_terms      TEXT,
    purchase_order     TEXT,
    notes              TEXT,
    original_filename  TEXT,
    file_type          TEXT,
    raw_extracted_text TEXT,
    status             TEXT DEFAULT 'processed',
    model_used         TEXT,
    document_id        TEXT,                   -- folder under DOCUMENTS_DIR
    field_locations    JSONB DEFAULT '[]',     -- where each value was printed
    warnings           JSONB DEFAULT '[]',
    extracted_data     JSONB,                  -- snapshot used by the review screen
    created_at         TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX invoices_supplier_id_idx ON invoices (supplier_id);
CREATE INDEX invoices_created_at_idx ON invoices (created_at);

CREATE TABLE invoice_items (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    invoice_id  UUID REFERENCES invoices(id) ON DELETE CASCADE,
    position    INTEGER,                       -- keeps the printed order
    description TEXT,
    item_code   TEXT,
    quantity    NUMERIC,
    unit        TEXT,
    unit_price  NUMERIC,
    total_price NUMERIC,
    tax_rate    NUMERIC
);
CREATE INDEX invoice_items_invoice_id_idx ON invoice_items (invoice_id);

CREATE TABLE invoice_addresses (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    invoice_id   UUID REFERENCES invoices(id) ON DELETE CASCADE,
    address_type TEXT CHECK (address_type IN ('bill_to', 'ship_to')),
    company_name TEXT,
    address_line TEXT,
    city         TEXT,
    state        TEXT,
    zip_code     TEXT,
    country      TEXT
);
CREATE INDEX invoice_addresses_invoice_id_idx ON invoice_addresses (invoice_id);

-- ─── Admin settings ─────────────────────────────────────────────────────────
-- One row, id = 'llm', created the first time an admin saves the Settings screen.
-- Until then the defaults in backend/settings_service.py apply.

CREATE TABLE app_settings (
    id                TEXT PRIMARY KEY,
    model             TEXT NOT NULL,
    effort            TEXT NOT NULL,
    fallback_model    TEXT,                    -- 'none' = fallback turned off
    api_key_encrypted TEXT,
    updated_by        TEXT,
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);
