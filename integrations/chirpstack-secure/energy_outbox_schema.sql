CREATE TABLE IF NOT EXISTS ei_audit_receipts (
 id uuid PRIMARY KEY, scope text NOT NULL, identity_sha text NOT NULL,
 service text NOT NULL, method text NOT NULL,
 state text NOT NULL CHECK(state IN ('INTENT','RESPONSE_HEADERS')),
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS ei_audit_outbox (
 seq bigserial PRIMARY KEY, receipt uuid NOT NULL REFERENCES ei_audit_receipts(id),
 phase text NOT NULL CHECK(phase IN ('INTENT','RESPONSE_HEADERS','RECONCILIATION','OPERATIONAL_RETIREMENT')),
 payload bytea NOT NULL CHECK(octet_length(payload)<=65536),
 payload_sha text NOT NULL CHECK(length(payload_sha)=64),
 delivered_id text, UNIQUE(receipt,phase)
);
CREATE INDEX IF NOT EXISTS ei_audit_outbox_pending ON ei_audit_outbox(seq) WHERE delivered_id IS NULL;
-- Governed identity registration is external attestation, not execution permission.
CREATE TABLE IF NOT EXISTS ei_governed_operations (
 scope text NOT NULL, operation_id text NOT NULL, identity_sha text NOT NULL,
 service text NOT NULL, method text NOT NULL, binding text NOT NULL,
 binding_sha text NOT NULL, expires_ms bigint NOT NULL, binding_envelope text NOT NULL,
 receipt uuid UNIQUE REFERENCES ei_audit_receipts(id),
 evidence text, evidence_sha text, evidence_envelope text,
 PRIMARY KEY(scope,operation_id)
);
ALTER TABLE ei_audit_receipts ADD COLUMN IF NOT EXISTS operation_id text;
CREATE TABLE IF NOT EXISTS ei_audit_assessments (
 id uuid PRIMARY KEY, receipt uuid NOT NULL REFERENCES ei_audit_receipts(id),
 proposal text NOT NULL, proposal_sha text NOT NULL, expires_ms bigint NOT NULL
);
CREATE TABLE IF NOT EXISTS ei_audit_reconciliations (
 receipt uuid PRIMARY KEY REFERENCES ei_audit_receipts(id),
 decision_id uuid UNIQUE NOT NULL, proposal_sha text NOT NULL,
 decision_sha text NOT NULL, decision text NOT NULL,
 result text NOT NULL, result_sha text NOT NULL
);

DO $$ BEGIN
 IF position('OPERATIONAL_RETIREMENT' in pg_get_constraintdef((SELECT oid FROM pg_constraint WHERE conrelid='ei_audit_outbox'::regclass AND conname='ei_audit_outbox_phase_check'))) = 0 THEN
  ALTER TABLE ei_audit_outbox DROP CONSTRAINT ei_audit_outbox_phase_check;
  ALTER TABLE ei_audit_outbox ADD CONSTRAINT ei_audit_outbox_phase_check CHECK(phase IN ('INTENT','RESPONSE_HEADERS','RECONCILIATION','OPERATIONAL_RETIREMENT'));
 END IF;
END $$;

CREATE TABLE IF NOT EXISTS ei_governed_evidence_history (
 scope text NOT NULL, operation_id text NOT NULL, evidence_sha text NOT NULL,
 body text NOT NULL, envelope text NOT NULL,
 PRIMARY KEY(scope,operation_id,evidence_sha)
);

-- Immutable signed publication and native result share the audit event transaction.
CREATE TABLE IF NOT EXISTS ei_operational_publications (
 receipt uuid PRIMARY KEY REFERENCES ei_audit_receipts(id),
 publication_id uuid UNIQUE NOT NULL, operation_id text NOT NULL,
 body_sha text NOT NULL, operational_receipt_sha text NOT NULL,
 authority_archive text NOT NULL, result text NOT NULL, result_sha text NOT NULL
);
