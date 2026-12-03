-- Optional after installing TimescaleDB on PostgreSQL 16.
-- Existing rows are migrated under the same transaction as the key change.
BEGIN;
CREATE EXTENSION IF NOT EXISTS timescaledb;
ALTER TABLE cluster_telemetry DROP CONSTRAINT cluster_telemetry_pkey,
  ADD PRIMARY KEY (id, ts);
ALTER TABLE ar_invoice_ledger DROP CONSTRAINT ar_invoice_ledger_pkey,
  ADD PRIMARY KEY (id, ts);
SELECT create_hypertable('cluster_telemetry','ts',if_not_exists=>TRUE,migrate_data=>TRUE);
SELECT create_hypertable('ar_invoice_ledger','ts',if_not_exists=>TRUE,migrate_data=>TRUE);
COMMIT;
