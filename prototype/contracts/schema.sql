-- STATUS: DRAFT — revisar y congelar en el Día 0.
-- PostgreSQL 16. Representa DS-02 (Payment Store) y DS-04 (Ledger) de la Delivery 3
-- en una sola instancia RDS (simplificación documentada en ADR-D4-02).
-- Lo aplica setup.sh (P1). P2 escribe payments/outbox; P3 lee outbox y escribe ledger_*/processed_events.

CREATE TABLE IF NOT EXISTS payments (
    payment_id       TEXT PRIMARY KEY,
    idempotency_key  TEXT NOT NULL UNIQUE,
    seller_id        TEXT NOT NULL,
    amount_minor     BIGINT NOT NULL CHECK (amount_minor > 0),
    currency         CHAR(3) NOT NULL,
    status           TEXT NOT NULL CHECK (status IN
                     ('created','processing','authorized','pending','requires_review','failed')),
    failure_reason   TEXT,
    fraud_decision   TEXT CHECK (fraud_decision IN ('allow','review','block')),
    fraud_score      NUMERIC(5,4),
    fraud_fallback   BOOLEAN NOT NULL DEFAULT FALSE,
    bank_reference   TEXT,
    trace_id         TEXT NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_payments_seller ON payments (seller_id, created_at DESC);

-- Transactional outbox: se inserta en la MISMA transacción que el cambio de estado del pago.
CREATE TABLE IF NOT EXISTS outbox (
    event_id      UUID PRIMARY KEY,
    payment_id    TEXT NOT NULL REFERENCES payments(payment_id),
    event_type    TEXT NOT NULL,
    payload       JSONB NOT NULL,          -- cumple events.schema.json
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    sent_at       TIMESTAMPTZ,             -- NULL = pendiente de publicar
    attempts      INT NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_outbox_unsent ON outbox (created_at) WHERE sent_at IS NULL;

-- Ledger de doble partida (append-only).
CREATE TABLE IF NOT EXISTS ledger_journals (
    journal_id    TEXT PRIMARY KEY,
    event_id      UUID NOT NULL UNIQUE,    -- un asiento por evento
    payment_id    TEXT NOT NULL,
    currency      CHAR(3) NOT NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS ledger_entries (
    entry_id      BIGSERIAL PRIMARY KEY,
    journal_id    TEXT NOT NULL REFERENCES ledger_journals(journal_id),
    account       TEXT NOT NULL,           -- p. ej. 'buyer_funds_receivable', 'seller_payable:sel_123'
    direction     CHAR(1) NOT NULL CHECK (direction IN ('D','C')),
    amount_minor  BIGINT NOT NULL CHECK (amount_minor > 0)
);
CREATE INDEX IF NOT EXISTS idx_entries_journal ON ledger_entries (journal_id);

-- Garantía de balance: se verifica al COMMIT (débitos = créditos por asiento).
CREATE OR REPLACE FUNCTION check_journal_balanced() RETURNS trigger AS $$
DECLARE diff BIGINT;
BEGIN
    SELECT COALESCE(SUM(CASE WHEN direction='D' THEN amount_minor ELSE -amount_minor END),0)
      INTO diff FROM ledger_entries WHERE journal_id = NEW.journal_id;
    IF diff <> 0 THEN
        RAISE EXCEPTION 'journal % unbalanced by %', NEW.journal_id, diff;
    END IF;
    RETURN NULL;
END $$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_journal_balanced ON ledger_entries;
CREATE CONSTRAINT TRIGGER trg_journal_balanced
    AFTER INSERT ON ledger_entries
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION check_journal_balanced();

-- Deduplicación de consumidores (at-least-once -> efecto exactly-once).
CREATE TABLE IF NOT EXISTS processed_events (
    consumer      TEXT NOT NULL,           -- 'ledger_worker'
    event_id      UUID NOT NULL,
    processed_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (consumer, event_id)
);
