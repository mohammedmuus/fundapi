-- Read-only database role for the machine learning extract.
-- Run it on the PRIMARY database; the read replica receives the role automatically.
-- Usage: psql -U fundapi -d fundapi -v ml_password=SECRET -f ml_reader.sql
-- The role can read only the columns the model needs: no names, emails or passwords.

\set ON_ERROR_STOP on

DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'ml_reader') THEN
        CREATE ROLE ml_reader LOGIN;
    END IF;
END
$$;

ALTER ROLE ml_reader WITH LOGIN PASSWORD :'ml_password' CONNECTION LIMIT 2;
ALTER ROLE ml_reader SET default_transaction_read_only = on;
ALTER ROLE ml_reader SET statement_timeout = '60s';

GRANT CONNECT ON DATABASE :"DBNAME" TO ml_reader;
GRANT USAGE ON SCHEMA public TO ml_reader;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM ml_reader;
GRANT SELECT (id, client_id, fund_id, amount, status, created_at)
    ON investments_subscription TO ml_reader;
GRANT SELECT (id, code) ON funds_fund TO ml_reader;
