PRAGMA journal_mode = WAL;
CREATE TABLE IF NOT EXISTS banks (
    bic TEXT PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS accounts (
    iban TEXT PRIMARY KEY,
    bic TEXT NOT NULL REFERENCES banks(bic),
    client_id TEXT NOT NULL,
    owner TEXT NOT NULL,
    active INTEGER NOT NULL CHECK (active IN (0, 1)),
    balance_minor INTEGER NOT NULL CHECK (balance_minor >= 0),
    reserved_minor INTEGER NOT NULL DEFAULT 0 CHECK (reserved_minor >= 0),
    limit_minor INTEGER NOT NULL CHECK (limit_minor > 0)
);
CREATE TABLE IF NOT EXISTS counterparties (
    id TEXT NOT NULL,
    client_id TEXT NOT NULL,
    iban TEXT NOT NULL REFERENCES accounts(iban),
    screening TEXT NOT NULL CHECK (screening IN ('PASS', 'REVIEW', 'BISS_REJECT')),
    PRIMARY KEY (client_id, id)
);
CREATE TABLE IF NOT EXISTS payments (
    document_id INTEGER PRIMARY KEY,
    payment_id TEXT NOT NULL UNIQUE,
    trace_id TEXT NOT NULL UNIQUE,
    client_id TEXT NOT NULL,
    created_by INTEGER NOT NULL,
    recipient_id TEXT NOT NULL,
    data TEXT NOT NULL,
    document_date TEXT NOT NULL,
    source_document_id INTEGER REFERENCES payments(document_id),
    draft_version INTEGER NOT NULL DEFAULT 1,
    state_version INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL,
    reason_code TEXT,
    signed_at TEXT,
    signed_by INTEGER,
    signed_digest BLOB,
    accepted_at TEXT,
    settled_at TEXT,
    credited_at TEXT,
    returned_at TEXT,
    reconciliation TEXT NOT NULL DEFAULT 'PENDING' CHECK (
        reconciliation IN ('PENDING', 'MATCHED', 'EXCEPTION')
    ),
    FOREIGN KEY (client_id, recipient_id) REFERENCES counterparties(client_id, id)
);
CREATE INDEX IF NOT EXISTS payments_by_client ON payments(client_id, document_id);
CREATE TABLE IF NOT EXISTS challenges (
    payment_id TEXT PRIMARY KEY REFERENCES payments(payment_id),
    actor_id INTEGER NOT NULL,
    draft_version INTEGER NOT NULL,
    digest BLOB NOT NULL,
    proof BLOB NOT NULL,
    expires_at REAL NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS idempotency (
    client_id TEXT NOT NULL,
    actor_id INTEGER NOT NULL,
    operation TEXT NOT NULL,
    request_key TEXT NOT NULL,
    fingerprint BLOB NOT NULL,
    payment_id TEXT NOT NULL REFERENCES payments(payment_id),
    PRIMARY KEY (client_id, actor_id, operation, request_key)
);
CREATE TABLE IF NOT EXISTS mx_messages (
    payment_id TEXT NOT NULL REFERENCES payments(payment_id),
    version TEXT NOT NULL,
    created_at TEXT NOT NULL,
    xml BLOB NOT NULL,
    PRIMARY KEY (payment_id, version)
);
CREATE TABLE IF NOT EXISTS ledger (
    payment_id TEXT NOT NULL REFERENCES payments(payment_id),
    entry_type TEXT NOT NULL CHECK (entry_type IN ('DEBIT', 'CREDIT', 'REVERSAL', 'RETURN')),
    iban TEXT NOT NULL REFERENCES accounts(iban),
    amount_minor INTEGER NOT NULL,
    booked_at TEXT NOT NULL,
    PRIMARY KEY (payment_id, entry_type)
);
CREATE TABLE IF NOT EXISTS settlements (
    payment_id TEXT NOT NULL REFERENCES payments(payment_id),
    direction TEXT NOT NULL CHECK (direction IN ('FORWARD', 'RETURN')),
    debit_bic TEXT NOT NULL REFERENCES banks(bic),
    credit_bic TEXT NOT NULL REFERENCES banks(bic),
    amount_minor INTEGER NOT NULL CHECK (amount_minor > 0),
    settled_at TEXT NOT NULL,
    PRIMARY KEY (payment_id, direction)
);
CREATE TABLE IF NOT EXISTS payment_events (
    payment_id TEXT NOT NULL REFERENCES payments(payment_id),
    state_version INTEGER NOT NULL,
    envelope TEXT NOT NULL,
    PRIMARY KEY (payment_id, state_version)
);
CREATE TABLE IF NOT EXISTS payment_jobs (
    job_id INTEGER PRIMARY KEY,
    payment_id TEXT NOT NULL REFERENCES payments(payment_id),
    stage TEXT NOT NULL,
    available_at REAL NOT NULL,
    processed_at TEXT,
    UNIQUE (payment_id, stage)
);
CREATE INDEX IF NOT EXISTS payment_jobs_ready ON payment_jobs(available_at, job_id) WHERE processed_at IS NULL;

CREATE TABLE IF NOT EXISTS review_actions (
    payment_id TEXT PRIMARY KEY REFERENCES payments(payment_id),
    actor_id INTEGER NOT NULL,
    decision INTEGER NOT NULL CHECK (decision IN (0, 1)),
    evidence_type TEXT NOT NULL,
    reference TEXT NOT NULL,
    reviewed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS bank_event_deliveries (
    payment_id TEXT NOT NULL,
    state_version INTEGER NOT NULL,
    published_at TEXT NOT NULL,
    PRIMARY KEY (payment_id, state_version),
    FOREIGN KEY (payment_id, state_version) REFERENCES payment_events(payment_id, state_version)
);
