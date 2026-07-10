PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;
PRAGMA busy_timeout = 5000;

CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    checksum_sha256 TEXT NOT NULL,
    applied_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS analysis_jobs (
    id TEXT PRIMARY KEY,
    retry_of_id TEXT NULL REFERENCES analysis_jobs(id),
    correlation_id TEXT NOT NULL UNIQUE,
    original_url_redacted TEXT NOT NULL,
    original_url_secret_id TEXT NULL,
    state TEXT NOT NULL,
    active_stage TEXT NULL,
    protection_status TEXT NOT NULL DEFAULT 'None',
    created_at_utc TEXT NOT NULL,
    started_at_utc TEXT NULL,
    completed_at_utc TEXT NULL,
    updated_at_utc TEXT NOT NULL,
    app_version TEXT NOT NULL,
    contract_version INTEGER NOT NULL,
    result_json_redacted TEXT NULL,
    error_json_redacted TEXT NULL,
    row_version INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_analysis_jobs_created ON analysis_jobs(created_at_utc DESC);
CREATE INDEX IF NOT EXISTS ix_analysis_jobs_state ON analysis_jobs(state, updated_at_utc);

CREATE TABLE IF NOT EXISTS analysis_stage_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    analysis_job_id TEXT NOT NULL REFERENCES analysis_jobs(id) ON DELETE CASCADE,
    analyzer_kind TEXT NOT NULL,
    outcome TEXT NOT NULL,
    started_at_utc TEXT NOT NULL,
    completed_at_utc TEXT NULL,
    elapsed_ms INTEGER NULL CHECK (elapsed_ms IS NULL OR elapsed_ms >= 0),
    safe_diagnostic_json TEXT NULL,
    error_code TEXT NULL
);
CREATE INDEX IF NOT EXISTS ix_stage_runs_job ON analysis_stage_runs(analysis_job_id, id);

CREATE TABLE IF NOT EXISTS media_candidates (
    id TEXT PRIMARY KEY,
    analysis_job_id TEXT NOT NULL REFERENCES analysis_jobs(id) ON DELETE CASCADE,
    source_type TEXT NOT NULL,
    display_url_redacted TEXT NOT NULL,
    request_url_secret_id TEXT NULL,
    request_context_secret_id TEXT NULL,
    content_type TEXT NULL,
    content_length INTEGER NULL CHECK (content_length IS NULL OR content_length >= 0),
    requires_session INTEGER NOT NULL CHECK (requires_session IN (0,1)),
    protection_status TEXT NOT NULL,
    score INTEGER NOT NULL,
    score_explanation_json TEXT NOT NULL,
    candidate_json_redacted TEXT NOT NULL,
    observed_at_utc TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_candidates_analysis_score ON media_candidates(analysis_job_id, score DESC);

CREATE TABLE IF NOT EXISTS secret_records (
    id TEXT PRIMARY KEY,
    envelope_version INTEGER NOT NULL,
    purpose TEXT NOT NULL,
    protected_blob BLOB NOT NULL,
    created_at_utc TEXT NOT NULL,
    expires_at_utc TEXT NULL,
    max_plaintext_bytes INTEGER NOT NULL CHECK (max_plaintext_bytes > 0)
);
CREATE INDEX IF NOT EXISTS ix_secret_records_expiry ON secret_records(expires_at_utc);

CREATE TABLE IF NOT EXISTS download_plans (
    id TEXT PRIMARY KEY,
    analysis_job_id TEXT NOT NULL REFERENCES analysis_jobs(id),
    candidate_id TEXT NOT NULL REFERENCES media_candidates(id),
    plan_version INTEGER NOT NULL,
    plan_hash TEXT NOT NULL CHECK (length(plan_hash) = 64),
    plan_json_redacted TEXT NOT NULL,
    created_at_utc TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_download_plans_analysis ON download_plans(analysis_job_id);

CREATE TABLE IF NOT EXISTS download_jobs (
    id TEXT PRIMARY KEY,
    plan_id TEXT NOT NULL REFERENCES download_plans(id),
    correlation_id TEXT NOT NULL UNIQUE,
    state TEXT NOT NULL,
    phase TEXT NULL,
    priority INTEGER NOT NULL DEFAULT 0,
    output_path TEXT NOT NULL,
    bytes_downloaded INTEGER NULL CHECK (bytes_downloaded IS NULL OR bytes_downloaded >= 0),
    total_bytes INTEGER NULL CHECK (total_bytes IS NULL OR total_bytes >= 0),
    created_at_utc TEXT NOT NULL,
    started_at_utc TEXT NULL,
    completed_at_utc TEXT NULL,
    updated_at_utc TEXT NOT NULL,
    error_json_redacted TEXT NULL,
    row_version INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_download_jobs_queue ON download_jobs(state, priority DESC, created_at_utc ASC);

CREATE TABLE IF NOT EXISTS download_attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    download_job_id TEXT NOT NULL REFERENCES download_jobs(id) ON DELETE CASCADE,
    attempt_number INTEGER NOT NULL CHECK (attempt_number > 0),
    engine TEXT NOT NULL,
    plan_hash TEXT NOT NULL CHECK (length(plan_hash) = 64),
    tool_versions_json TEXT NOT NULL,
    started_at_utc TEXT NOT NULL,
    completed_at_utc TEXT NULL,
    outcome TEXT NULL,
    error_json_redacted TEXT NULL,
    UNIQUE(download_job_id, attempt_number)
);

CREATE TABLE IF NOT EXISTS library_items (
    id TEXT PRIMARY KEY,
    download_job_id TEXT NOT NULL UNIQUE REFERENCES download_jobs(id),
    title TEXT NOT NULL,
    source_host TEXT NOT NULL,
    source_page_redacted TEXT NOT NULL,
    output_path TEXT NOT NULL,
    file_size INTEGER NOT NULL CHECK (file_size >= 0),
    duration_ms INTEGER NULL CHECK (duration_ms IS NULL OR duration_ms >= 0),
    media_summary_json TEXT NOT NULL,
    completed_at_utc TEXT NOT NULL,
    thumbnail_path TEXT NULL
);
CREATE INDEX IF NOT EXISTS ix_library_completed ON library_items(completed_at_utc DESC);
CREATE INDEX IF NOT EXISTS ix_library_title ON library_items(title COLLATE NOCASE);

CREATE TABLE IF NOT EXISTS browser_profiles (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    relative_path TEXT NOT NULL UNIQUE,
    created_at_utc TEXT NOT NULL,
    last_used_at_utc TEXT NULL
);

CREATE TABLE IF NOT EXISTS site_rules (
    id TEXT PRIMARY KEY,
    version TEXT NOT NULL,
    source_path TEXT NOT NULL UNIQUE,
    enabled INTEGER NOT NULL CHECK (enabled IN (0,1)),
    priority INTEGER NOT NULL,
    rule_json TEXT NOT NULL,
    validation_error TEXT NULL,
    loaded_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS diagnostic_packages (
    id TEXT PRIMARY KEY,
    analysis_job_id TEXT NULL REFERENCES analysis_jobs(id),
    download_job_id TEXT NULL REFERENCES download_jobs(id),
    relative_path TEXT NOT NULL UNIQUE,
    manifest_json TEXT NOT NULL,
    created_at_utc TEXT NOT NULL,
    expires_at_utc TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_diagnostics_expiry ON diagnostic_packages(expires_at_utc);

INSERT OR IGNORE INTO schema_migrations(version, name, checksum_sha256, applied_at_utc) VALUES (1, 'initial', 'REPLACED_BY_MIGRATION_RUNNER', strftime('%Y-%m-%dT%H:%M:%fZ','now'));
