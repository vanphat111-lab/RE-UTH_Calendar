CREATE TABLE users (
    chat_id text PRIMARY KEY, uth_user text NOT NULL, uth_pass text NOT NULL,
    notify_enabled boolean, notify_deadline boolean, created_at timestamp,
    last_retention_confirmed_at timestamp, retention_requested_at timestamp
);
CREATE SEQUENCE caldera_event_version;
CREATE TABLE ics_subscriptions (
    chat_id text PRIMARY KEY REFERENCES users, external_id uuid UNIQUE, caldera_enabled boolean,
    portal_since timestamptz, deadline_since timestamptz, delete_pending boolean,
    last_synced_at timestamptz,last_error text,retry_at timestamptz,failures int
);
CREATE TABLE ics_events (
    external_id uuid,source text,mode text,uid uuid,component jsonb,observed_at timestamptz,
    published boolean,version bigint, PRIMARY KEY(external_id,mode,uid)
);
CREATE TABLE ics_portal_aliases (
    external_id uuid,alias_uid uuid,event_uid uuid,is_slot boolean,observed_at timestamptz
);
CREATE TABLE ics_portal_duplicates(external_id uuid,duplicate_uid uuid,keep_uid uuid);
CREATE TABLE ics_scan_coverage(external_id uuid,scope text,period date,observed_at timestamptz,details jsonb);
CREATE TABLE ics_scan_jobs(external_id uuid,source text,due_at timestamptz,requested_at timestamptz,lease_until timestamptz);
CREATE TABLE caldera_cleanups(external_id uuid PRIMARY KEY,requested boolean,retry_at timestamptz,attempts integer);
