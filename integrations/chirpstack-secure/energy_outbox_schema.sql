CREATE TABLE IF NOT EXISTS ei_audit_receipts (
 id uuid PRIMARY KEY, scope text NOT NULL, identity_sha text NOT NULL,
 service text NOT NULL, method text NOT NULL,
 state text NOT NULL CHECK(state IN ('INTENT','RESPONSE_HEADERS')),
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS ei_audit_outbox (
 seq bigserial PRIMARY KEY, receipt uuid NOT NULL REFERENCES ei_audit_receipts(id),
 phase text NOT NULL CHECK(phase IN ('INTENT','RESPONSE_HEADERS')),
 payload bytea NOT NULL CHECK(octet_length(payload)<=65536),
 payload_sha text NOT NULL CHECK(length(payload_sha)=64),
 delivered_id text, UNIQUE(receipt,phase)
);
CREATE INDEX IF NOT EXISTS ei_audit_outbox_pending ON ei_audit_outbox(seq) WHERE delivered_id IS NULL;
