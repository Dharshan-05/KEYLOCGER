"""Versioned SQLite schema migrations for GDFO — Global Digital Forensics & Observation."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass


@dataclass(frozen=True)
class Migration:
    """Represents a single schema migration."""

    version: int
    name: str
    sql: str


MIGRATIONS: list[Migration] = [
    Migration(
        version=1,
        name="initial_forensics_schema",
        sql="""
        CREATE TABLE IF NOT EXISTS repositories (
            repo_id TEXT PRIMARY KEY,
            root_path TEXT NOT NULL UNIQUE,
            remote_url TEXT,
            default_branch TEXT,
            repo_mode TEXT NOT NULL CHECK (repo_mode IN ('SEPARATE', 'SHARED', 'NONE')),
            is_submodule INTEGER NOT NULL DEFAULT 0,
            parent_repo_id TEXT REFERENCES repositories(repo_id) ON DELETE SET NULL,
            created_at_utc TEXT NOT NULL,
            updated_at_utc TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS projects (
            project_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            root_path TEXT NOT NULL UNIQUE,
            engine TEXT NOT NULL,
            repo_id TEXT REFERENCES repositories(repo_id) ON DELETE SET NULL,
            report_dir TEXT NOT NULL,
            classification TEXT NOT NULL CHECK (classification IN ('CONFIRMED', 'AMBIGUOUS', 'REJECTED')),
            is_demo INTEGER NOT NULL DEFAULT 0,
            metadata_json TEXT NOT NULL DEFAULT '{}',
            created_at_utc TEXT NOT NULL,
            updated_at_utc TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS sessions (
            session_id TEXT PRIMARY KEY,
            project_id TEXT REFERENCES projects(project_id) ON DELETE CASCADE,
            state TEXT NOT NULL CHECK (state IN ('ACTIVE', 'PAUSED', 'STOPPED', 'INTERRUPTED')),
            start_utc TEXT NOT NULL,
            start_local TEXT NOT NULL,
            start_ist TEXT NOT NULL,
            start_monotonic_ns INTEGER,
            stop_utc TEXT,
            stop_local TEXT,
            stop_ist TEXT,
            stop_monotonic_ns INTEGER,
            active_duration_seconds REAL NOT NULL DEFAULT 0.0,
            paused_duration_seconds REAL NOT NULL DEFAULT 0.0,
            idle_duration_seconds REAL NOT NULL DEFAULT 0.0,
            timestamp_uncertain INTEGER NOT NULL DEFAULT 0,
            recovery_note TEXT,
            is_demo INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS evidence_sources (
            evidence_id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
            source_type TEXT NOT NULL,
            source_path_or_ref TEXT NOT NULL,
            confidence_status TEXT NOT NULL CHECK (confidence_status IN ('VERIFIED', 'CORROBORATED', 'INFERRED', 'UNKNOWN')),
            collected_at_utc TEXT NOT NULL,
            details_json TEXT NOT NULL DEFAULT '{}',
            is_demo INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS events (
            event_id TEXT PRIMARY KEY,
            project_id TEXT REFERENCES projects(project_id) ON DELETE CASCADE,
            session_id TEXT REFERENCES sessions(session_id) ON DELETE SET NULL,
            utc_timestamp TEXT NOT NULL,
            local_timestamp TEXT NOT NULL,
            ist_timestamp TEXT NOT NULL,
            event_source TEXT NOT NULL,
            event_type TEXT NOT NULL,
            confidence_status TEXT NOT NULL CHECK (confidence_status IN ('VERIFIED', 'CORROBORATED', 'INFERRED', 'UNKNOWN')),
            summary TEXT NOT NULL,
            payload_json TEXT NOT NULL DEFAULT '{}',
            evidence_id TEXT REFERENCES evidence_sources(evidence_id) ON DELETE SET NULL,
            is_demo INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS keyboard_stats (
            stat_id TEXT PRIMARY KEY,
            project_id TEXT REFERENCES projects(project_id) ON DELETE CASCADE,
            session_id TEXT REFERENCES sessions(session_id) ON DELETE SET NULL,
            app_name TEXT NOT NULL,
            window_start_utc TEXT NOT NULL,
            window_end_utc TEXT NOT NULL,
            window_ist TEXT NOT NULL,
            total_keys INTEGER NOT NULL DEFAULT 0,
            keys_per_minute REAL NOT NULL DEFAULT 0.0,
            avg_hold_ms REAL NOT NULL DEFAULT 0.0,
            category_counts_json TEXT NOT NULL DEFAULT '{}',
            shortcut_counts_json TEXT NOT NULL DEFAULT '{}',
            heatmap_json TEXT NOT NULL DEFAULT '{}',
            confidence_status TEXT NOT NULL CHECK (confidence_status IN ('VERIFIED', 'CORROBORATED', 'INFERRED', 'UNKNOWN')),
            is_demo INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS application_usage (
            usage_id TEXT PRIMARY KEY,
            project_id TEXT REFERENCES projects(project_id) ON DELETE CASCADE,
            session_id TEXT REFERENCES sessions(session_id) ON DELETE SET NULL,
            app_name TEXT NOT NULL,
            window_title_redacted TEXT,
            start_utc TEXT NOT NULL,
            end_utc TEXT,
            duration_seconds REAL NOT NULL DEFAULT 0.0,
            confidence_status TEXT NOT NULL CHECK (confidence_status IN ('VERIFIED', 'CORROBORATED', 'INFERRED', 'UNKNOWN')),
            is_demo INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS file_changes (
            change_id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
            session_id TEXT REFERENCES sessions(session_id) ON DELETE SET NULL,
            utc_timestamp TEXT NOT NULL,
            ist_timestamp TEXT NOT NULL,
            change_type TEXT NOT NULL CHECK (change_type IN ('CREATED', 'MODIFIED', 'RENAMED', 'DELETED')),
            file_path TEXT NOT NULL,
            old_path TEXT,
            file_category TEXT NOT NULL,
            size_bytes INTEGER,
            sha256 TEXT,
            confidence_status TEXT NOT NULL CHECK (confidence_status IN ('VERIFIED', 'CORROBORATED', 'INFERRED', 'UNKNOWN')),
            is_demo INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS code_diffs (
            diff_id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
            file_change_id TEXT REFERENCES file_changes(change_id) ON DELETE SET NULL,
            commit_hash TEXT,
            utc_timestamp TEXT NOT NULL,
            file_path TEXT NOT NULL,
            language TEXT NOT NULL,
            lines_added INTEGER NOT NULL DEFAULT 0,
            lines_removed INTEGER NOT NULL DEFAULT 0,
            symbols_added_json TEXT NOT NULL DEFAULT '[]',
            symbols_modified_json TEXT NOT NULL DEFAULT '[]',
            diff_summary TEXT NOT NULL,
            confidence_status TEXT NOT NULL CHECK (confidence_status IN ('VERIFIED', 'CORROBORATED', 'INFERRED', 'UNKNOWN')),
            is_demo INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS terminal_events (
            terminal_event_id TEXT PRIMARY KEY,
            project_id TEXT REFERENCES projects(project_id) ON DELETE CASCADE,
            session_id TEXT REFERENCES sessions(session_id) ON DELETE SET NULL,
            utc_timestamp TEXT NOT NULL,
            ist_timestamp TEXT NOT NULL,
            shell_name TEXT NOT NULL,
            command_text TEXT NOT NULL,
            exit_code INTEGER,
            duration_ms REAL,
            source_integration TEXT NOT NULL,
            confidence_status TEXT NOT NULL CHECK (confidence_status IN ('VERIFIED', 'CORROBORATED', 'INFERRED', 'UNKNOWN')),
            is_demo INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS ai_events (
            ai_event_id TEXT PRIMARY KEY,
            project_id TEXT REFERENCES projects(project_id) ON DELETE CASCADE,
            session_id TEXT REFERENCES sessions(session_id) ON DELETE SET NULL,
            utc_timestamp TEXT NOT NULL,
            ist_timestamp TEXT NOT NULL,
            provider_name TEXT NOT NULL,
            interaction_type TEXT NOT NULL,
            summary TEXT NOT NULL,
            affected_files_json TEXT NOT NULL DEFAULT '[]',
            confidence_status TEXT NOT NULL CHECK (confidence_status IN ('VERIFIED', 'CORROBORATED', 'INFERRED', 'UNKNOWN')),
            is_demo INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS build_events (
            build_event_id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
            session_id TEXT REFERENCES sessions(session_id) ON DELETE SET NULL,
            utc_timestamp TEXT NOT NULL,
            ist_timestamp TEXT NOT NULL,
            build_tool TEXT NOT NULL,
            event_kind TEXT NOT NULL CHECK (event_kind IN ('BUILD', 'TEST', 'RUN', 'DEBUG')),
            status TEXT NOT NULL CHECK (status IN ('SUCCESS', 'FAILED', 'CANCELLED', 'UNKNOWN')),
            duration_ms REAL,
            summary TEXT NOT NULL,
            confidence_status TEXT NOT NULL CHECK (confidence_status IN ('VERIFIED', 'CORROBORATED', 'INFERRED', 'UNKNOWN')),
            is_demo INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS reports (
            report_id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
            generated_at_utc TEXT NOT NULL,
            generated_at_ist TEXT NOT NULL,
            pdf_path TEXT NOT NULL,
            markdown_path TEXT,
            json_path TEXT,
            pdf_sha256 TEXT NOT NULL,
            page_count INTEGER NOT NULL DEFAULT 0,
            section_count INTEGER NOT NULL DEFAULT 25,
            is_demo INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS publish_jobs (
            job_id TEXT PRIMARY KEY,
            project_id TEXT REFERENCES projects(project_id) ON DELETE SET NULL,
            repo_id TEXT NOT NULL REFERENCES repositories(repo_id) ON DELETE CASCADE,
            report_id TEXT REFERENCES reports(report_id) ON DELETE SET NULL,
            remote_name TEXT NOT NULL,
            remote_url TEXT NOT NULL,
            branch_name TEXT NOT NULL,
            repo_mode TEXT NOT NULL CHECK (repo_mode IN ('SEPARATE', 'SHARED')),
            staged_files_json TEXT NOT NULL DEFAULT '[]',
            secret_scan_passed INTEGER NOT NULL DEFAULT 0,
            user_approved INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL CHECK (status IN ('PREVIEW', 'APPROVED', 'PUSHED', 'VERIFIED', 'BLOCKED', 'FAILED')),
            commit_hash TEXT,
            error_message TEXT,
            created_at_utc TEXT NOT NULL,
            updated_at_utc TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_projects_repo_id ON projects(repo_id);
        CREATE INDEX IF NOT EXISTS idx_sessions_project_state ON sessions(project_id, state);
        CREATE INDEX IF NOT EXISTS idx_events_project_utc ON events(project_id, utc_timestamp);
        CREATE INDEX IF NOT EXISTS idx_events_session ON events(session_id);
        CREATE INDEX IF NOT EXISTS idx_keyboard_project_utc ON keyboard_stats(project_id, window_start_utc);
        CREATE INDEX IF NOT EXISTS idx_file_changes_project_utc ON file_changes(project_id, utc_timestamp);
        CREATE INDEX IF NOT EXISTS idx_code_diffs_project_utc ON code_diffs(project_id, utc_timestamp);
        CREATE INDEX IF NOT EXISTS idx_terminal_project_utc ON terminal_events(project_id, utc_timestamp);
        CREATE INDEX IF NOT EXISTS idx_ai_project_utc ON ai_events(project_id, utc_timestamp);
        CREATE INDEX IF NOT EXISTS idx_build_project_utc ON build_events(project_id, utc_timestamp);
        CREATE INDEX IF NOT EXISTS idx_evidence_project ON evidence_sources(project_id);
        CREATE INDEX IF NOT EXISTS idx_reports_project ON reports(project_id);
        CREATE INDEX IF NOT EXISTS idx_publish_jobs_repo ON publish_jobs(repo_id, status);
        """,
    ),
    Migration(
        version=2,
        name="keyboard_tracking_state_and_durations",
        sql="""
        ALTER TABLE keyboard_stats ADD COLUMN tracking_state TEXT NOT NULL DEFAULT 'ACTIVE';
        ALTER TABLE keyboard_stats ADD COLUMN active_typing_seconds REAL NOT NULL DEFAULT 0.0;
        ALTER TABLE keyboard_stats ADD COLUMN last_activity_utc TEXT;
        ALTER TABLE keyboard_stats ADD COLUMN last_activity_ist TEXT;
        """,
    ),
    Migration(
        version=3,
        name="accuracy_provenance_dedup_and_app_fields",
        sql="""
        ALTER TABLE events ADD COLUMN dedup_key TEXT;
        ALTER TABLE events ADD COLUMN attribution_status TEXT NOT NULL DEFAULT 'ASSIGNED';
        ALTER TABLE events ADD COLUMN collection_utc TEXT;
        ALTER TABLE events ADD COLUMN monotonic_ns INTEGER;
        ALTER TABLE events ADD COLUMN clock_skew_detected INTEGER NOT NULL DEFAULT 0;
        CREATE UNIQUE INDEX IF NOT EXISTS idx_events_dedup_key ON events(dedup_key) WHERE dedup_key IS NOT NULL;
        CREATE INDEX IF NOT EXISTS idx_events_source_utc ON events(event_source, utc_timestamp);

        ALTER TABLE application_usage ADD COLUMN pid INTEGER;
        ALTER TABLE application_usage ADD COLUMN exe_path TEXT;
        ALTER TABLE application_usage ADD COLUMN attribution_status TEXT NOT NULL DEFAULT 'ASSIGNED';

        ALTER TABLE keyboard_stats ADD COLUMN repeat_events INTEGER NOT NULL DEFAULT 0;
        ALTER TABLE keyboard_stats ADD COLUMN dropped_events_estimate INTEGER NOT NULL DEFAULT 0;
        ALTER TABLE keyboard_stats ADD COLUMN attribution_status TEXT NOT NULL DEFAULT 'ASSIGNED';
        """,
    ),
    Migration(
        version=4,
        name="project_reporting_sync_state_and_logs",
        sql="""
        ALTER TABLE reports ADD COLUMN report_version INTEGER NOT NULL DEFAULT 1;
        ALTER TABLE reports ADD COLUMN evidence_watermark TEXT;

        CREATE TABLE IF NOT EXISTS project_sync_configs (
            project_id TEXT PRIMARY KEY REFERENCES projects(project_id) ON DELETE CASCADE,
            sync_mode TEXT NOT NULL DEFAULT 'OFF' CHECK (sync_mode IN ('OFF', 'MANUAL', 'AUTO_UPDATE', 'AUTO_SYNC')),
            auto_sync_policy_approved INTEGER NOT NULL DEFAULT 0,
            auto_sync_paused INTEGER NOT NULL DEFAULT 0,
            remote_name TEXT NOT NULL DEFAULT 'origin',
            branch_override TEXT,
            debounce_seconds REAL NOT NULL DEFAULT 5.0,
            report_health TEXT NOT NULL DEFAULT 'UNKNOWN' CHECK (report_health IN ('HEALTHY', 'PENDING', 'FAILED', 'BLOCKED', 'UNKNOWN')),
            sync_health TEXT NOT NULL DEFAULT 'UNKNOWN' CHECK (sync_health IN ('HEALTHY', 'PENDING', 'FAILED', 'BLOCKED', 'UNKNOWN', 'SYNCED')),
            report_version INTEGER NOT NULL DEFAULT 0,
            evidence_watermark TEXT,
            last_evidence_utc TEXT,
            last_report_utc TEXT,
            last_report_error TEXT,
            last_sync_utc TEXT,
            last_sync_commit TEXT,
            last_sync_error TEXT,
            pdf_status TEXT NOT NULL DEFAULT 'UNKNOWN',
            md_status TEXT NOT NULL DEFAULT 'UNKNOWN',
            updated_at_utc TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS report_generation_logs (
            log_id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
            trigger_reason TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('STARTED', 'SUCCESS', 'FAILED')),
            report_version INTEGER NOT NULL DEFAULT 0,
            evidence_watermark TEXT,
            pdf_path TEXT,
            markdown_path TEXT,
            json_path TEXT,
            error_message TEXT,
            started_at_utc TEXT NOT NULL,
            finished_at_utc TEXT
        );

        CREATE TABLE IF NOT EXISTS git_sync_logs (
            sync_log_id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
            repo_id TEXT REFERENCES repositories(repo_id) ON DELETE SET NULL,
            sync_mode TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('PREVIEW', 'BLOCKED', 'FAILED', 'PUSHED', 'VERIFIED', 'SKIPPED')),
            branch_name TEXT,
            remote_name TEXT,
            commit_hash TEXT,
            staged_files_json TEXT NOT NULL DEFAULT '[]',
            error_message TEXT,
            created_at_utc TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_report_gen_logs_project ON report_generation_logs(project_id, started_at_utc);
        CREATE INDEX IF NOT EXISTS idx_git_sync_logs_project ON git_sync_logs(project_id, created_at_utc);
        """,
    ),
    Migration(
        version=5,
        name="git_hooks_builds_and_automation_state",
        sql="""
        CREATE TABLE IF NOT EXISTS processed_commits (
            repo_id TEXT NOT NULL REFERENCES repositories(repo_id) ON DELETE CASCADE,
            commit_sha TEXT NOT NULL,
            project_id TEXT REFERENCES projects(project_id) ON DELETE CASCADE,
            branch_name TEXT,
            author_name TEXT,
            commit_utc TEXT,
            parent_sha TEXT,
            commit_message TEXT,
            is_gdfo_report_commit INTEGER NOT NULL DEFAULT 0,
            changed_files_json TEXT NOT NULL DEFAULT '[]',
            processed_at_utc TEXT NOT NULL,
            PRIMARY KEY (repo_id, commit_sha)
        );

        ALTER TABLE build_events ADD COLUMN command_text TEXT;
        ALTER TABLE build_events ADD COLUMN working_dir TEXT;
        ALTER TABLE build_events ADD COLUMN start_utc TEXT;
        ALTER TABLE build_events ADD COLUMN end_utc TEXT;
        ALTER TABLE build_events ADD COLUMN exit_code INTEGER;
        ALTER TABLE build_events ADD COLUMN dedup_key TEXT;
        CREATE UNIQUE INDEX IF NOT EXISTS idx_build_events_dedup_key ON build_events(dedup_key) WHERE dedup_key IS NOT NULL;

        ALTER TABLE project_sync_configs ADD COLUMN auto_report_enabled INTEGER NOT NULL DEFAULT 1;
        ALTER TABLE project_sync_configs ADD COLUMN auto_push_enabled INTEGER NOT NULL DEFAULT 0;
        ALTER TABLE project_sync_configs ADD COLUMN automation_status TEXT NOT NULL DEFAULT 'IDLE';
        ALTER TABLE project_sync_configs ADD COLUMN retry_count INTEGER NOT NULL DEFAULT 0;
        ALTER TABLE project_sync_configs ADD COLUMN next_retry_utc TEXT;
        ALTER TABLE project_sync_configs ADD COLUMN hook_installed INTEGER NOT NULL DEFAULT 0;
        ALTER TABLE project_sync_configs ADD COLUMN hook_status TEXT NOT NULL DEFAULT 'NOT_INSTALLED';
        ALTER TABLE project_sync_configs ADD COLUMN reference_image_path TEXT;
        ALTER TABLE project_sync_configs ADD COLUMN latest_commit_sha TEXT;
        ALTER TABLE project_sync_configs ADD COLUMN latest_build_status TEXT;
        """,
    ),
    Migration(
        version=6,
        name="project_document_snapshots",
        sql="""
        CREATE TABLE IF NOT EXISTS document_snapshots (
            snapshot_id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
            session_id TEXT REFERENCES sessions(session_id) ON DELETE SET NULL,
            file_path TEXT NOT NULL,
            change_type TEXT NOT NULL CHECK (change_type IN ('CREATED', 'MODIFIED', 'NOTE')),
            version INTEGER NOT NULL DEFAULT 1,
            sha256 TEXT NOT NULL,
            content_text TEXT NOT NULL,
            first_observed_utc TEXT NOT NULL,
            last_modified_utc TEXT NOT NULL,
            ist_timestamp TEXT NOT NULL,
            is_note INTEGER NOT NULL DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS idx_doc_snapshots_proj_path ON document_snapshots(project_id, file_path, version);
        CREATE INDEX IF NOT EXISTS idx_doc_snapshots_proj_utc ON document_snapshots(project_id, last_modified_utc);
        """,
    ),
    Migration(
        version=7,
        name="authorized_document_text_events",
        sql="""
        CREATE TABLE IF NOT EXISTS document_text_events (
            text_event_id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL REFERENCES projects(project_id) ON DELETE CASCADE,
            session_id TEXT REFERENCES sessions(session_id) ON DELETE SET NULL,
            file_path TEXT NOT NULL,
            editor_name TEXT NOT NULL,
            action TEXT NOT NULL CHECK (action IN ('TEXT_INSERTED', 'TEXT_DELETED', 'TEXT_REPLACED', 'MULTILINE_PASTE', 'UNDO', 'REDO')),
            offset_pos INTEGER NOT NULL DEFAULT 0,
            inserted_text TEXT NOT NULL DEFAULT '',
            deleted_text TEXT NOT NULL DEFAULT '',
            is_unsaved INTEGER NOT NULL DEFAULT 1,
            utc_timestamp TEXT NOT NULL,
            ist_timestamp TEXT NOT NULL,
            dedup_key TEXT,
            confidence_status TEXT NOT NULL DEFAULT 'VERIFIED'
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_doc_text_events_dedup ON document_text_events(dedup_key) WHERE dedup_key IS NOT NULL;
        CREATE INDEX IF NOT EXISTS idx_doc_text_events_proj_utc ON document_text_events(project_id, utc_timestamp);
        """,
    ),
    Migration(
        version=8,
        name="structured_keyboard_events_table",
        sql="""
        CREATE TABLE IF NOT EXISTS keyboard_events (
            event_id TEXT PRIMARY KEY,
            project_id TEXT REFERENCES projects(project_id) ON DELETE SET NULL,
            session_id TEXT REFERENCES sessions(session_id) ON DELETE SET NULL,
            application_name TEXT NOT NULL,
            executable_path TEXT NOT NULL DEFAULT '',
            process_id INTEGER,
            key_code INTEGER NOT NULL,
            key_category TEXT NOT NULL,
            event_type TEXT NOT NULL CHECK (event_type IN ('KEY_DOWN', 'KEY_UP')),
            is_repeat INTEGER NOT NULL DEFAULT 0,
            modifier_state TEXT NOT NULL DEFAULT 'NONE',
            utc_timestamp TEXT NOT NULL,
            ist_timestamp TEXT NOT NULL,
            attribution_status TEXT NOT NULL CHECK (attribution_status IN ('ASSIGNED', 'UNASSIGNED')),
            dedup_key TEXT
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_kb_events_dedup ON keyboard_events(dedup_key) WHERE dedup_key IS NOT NULL;
        CREATE INDEX IF NOT EXISTS idx_kb_events_sess_utc ON keyboard_events(session_id, utc_timestamp);
        CREATE INDEX IF NOT EXISTS idx_kb_events_proj_utc ON keyboard_events(project_id, utc_timestamp);
        """,
    ),
    Migration(
        version=9,
        name="remove_obsolete_features_and_preserve_evidence",
        sql="""
        DROP TABLE IF EXISTS publish_jobs;
        DROP TABLE IF EXISTS git_sync_logs;
        DROP TABLE IF EXISTS project_sync_configs;
        DROP TABLE IF EXISTS report_generation_logs;
        DROP TABLE IF EXISTS processed_commits;
        DROP TABLE IF EXISTS terminal_events;
        DROP TABLE IF EXISTS ai_events;
        DROP TABLE IF EXISTS code_diffs;
        DROP TABLE IF EXISTS build_events;

        CREATE TABLE sessions_v9 (
            session_id TEXT PRIMARY KEY,
            project_id TEXT,
            state TEXT NOT NULL CHECK (state IN ('ACTIVE', 'PAUSED', 'STOPPED', 'INTERRUPTED')),
            start_utc TEXT NOT NULL,
            start_local TEXT NOT NULL,
            start_ist TEXT NOT NULL,
            start_monotonic_ns INTEGER,
            stop_utc TEXT,
            stop_local TEXT,
            stop_ist TEXT,
            stop_monotonic_ns INTEGER,
            active_duration_seconds REAL NOT NULL DEFAULT 0.0,
            paused_duration_seconds REAL NOT NULL DEFAULT 0.0,
            idle_duration_seconds REAL NOT NULL DEFAULT 0.0,
            timestamp_uncertain INTEGER NOT NULL DEFAULT 0,
            recovery_note TEXT,
            is_demo INTEGER NOT NULL DEFAULT 0
        );
        INSERT INTO sessions_v9 SELECT session_id, project_id, state, start_utc, start_local, start_ist, start_monotonic_ns, stop_utc, stop_local, stop_ist, stop_monotonic_ns, active_duration_seconds, paused_duration_seconds, idle_duration_seconds, timestamp_uncertain, recovery_note, is_demo FROM sessions;
        DROP TABLE sessions;
        ALTER TABLE sessions_v9 RENAME TO sessions;
        CREATE INDEX IF NOT EXISTS idx_sessions_state ON sessions(state);

        CREATE TABLE evidence_sources_v9 (
            evidence_id TEXT PRIMARY KEY,
            project_id TEXT,
            source_type TEXT NOT NULL,
            source_path_or_ref TEXT NOT NULL,
            confidence_status TEXT NOT NULL CHECK (confidence_status IN ('VERIFIED', 'CORROBORATED', 'INFERRED', 'UNKNOWN')),
            collected_at_utc TEXT NOT NULL,
            details_json TEXT NOT NULL DEFAULT '{}',
            is_demo INTEGER NOT NULL DEFAULT 0
        );
        INSERT INTO evidence_sources_v9 SELECT evidence_id, project_id, source_type, source_path_or_ref, confidence_status, collected_at_utc, details_json, is_demo FROM evidence_sources;
        DROP TABLE evidence_sources;
        ALTER TABLE evidence_sources_v9 RENAME TO evidence_sources;

        CREATE TABLE events_v9 (
            event_id TEXT PRIMARY KEY,
            project_id TEXT,
            session_id TEXT REFERENCES sessions(session_id) ON DELETE SET NULL,
            utc_timestamp TEXT NOT NULL,
            local_timestamp TEXT NOT NULL,
            ist_timestamp TEXT NOT NULL,
            event_source TEXT NOT NULL,
            event_type TEXT NOT NULL,
            confidence_status TEXT NOT NULL CHECK (confidence_status IN ('VERIFIED', 'CORROBORATED', 'INFERRED', 'UNKNOWN')),
            summary TEXT NOT NULL,
            payload_json TEXT NOT NULL DEFAULT '{}',
            evidence_id TEXT REFERENCES evidence_sources(evidence_id) ON DELETE SET NULL,
            is_demo INTEGER NOT NULL DEFAULT 0,
            dedup_key TEXT,
            attribution_status TEXT NOT NULL DEFAULT 'ASSIGNED',
            collection_utc TEXT,
            monotonic_ns INTEGER,
            clock_skew_detected INTEGER NOT NULL DEFAULT 0
        );
        INSERT INTO events_v9 SELECT event_id, project_id, session_id, utc_timestamp, local_timestamp, ist_timestamp, event_source, event_type, confidence_status, summary, payload_json, evidence_id, is_demo, dedup_key, attribution_status, collection_utc, monotonic_ns, clock_skew_detected FROM events;
        DROP TABLE events;
        ALTER TABLE events_v9 RENAME TO events;
        CREATE UNIQUE INDEX IF NOT EXISTS idx_events_dedup_key ON events(dedup_key) WHERE dedup_key IS NOT NULL;
        CREATE INDEX IF NOT EXISTS idx_events_utc ON events(utc_timestamp);
        CREATE INDEX IF NOT EXISTS idx_events_session ON events(session_id);
        CREATE INDEX IF NOT EXISTS idx_events_source_utc ON events(event_source, utc_timestamp);

        CREATE TABLE keyboard_stats_v9 (
            stat_id TEXT PRIMARY KEY,
            project_id TEXT,
            session_id TEXT REFERENCES sessions(session_id) ON DELETE SET NULL,
            app_name TEXT NOT NULL,
            window_start_utc TEXT NOT NULL,
            window_end_utc TEXT NOT NULL,
            window_ist TEXT NOT NULL,
            total_keys INTEGER NOT NULL DEFAULT 0,
            keys_per_minute REAL NOT NULL DEFAULT 0.0,
            avg_hold_ms REAL NOT NULL DEFAULT 0.0,
            category_counts_json TEXT NOT NULL DEFAULT '{}',
            shortcut_counts_json TEXT NOT NULL DEFAULT '{}',
            heatmap_json TEXT NOT NULL DEFAULT '{}',
            confidence_status TEXT NOT NULL CHECK (confidence_status IN ('VERIFIED', 'CORROBORATED', 'INFERRED', 'UNKNOWN')),
            is_demo INTEGER NOT NULL DEFAULT 0,
            tracking_state TEXT NOT NULL DEFAULT 'ACTIVE',
            active_typing_seconds REAL NOT NULL DEFAULT 0.0,
            last_activity_utc TEXT,
            last_activity_ist TEXT,
            repeat_events INTEGER NOT NULL DEFAULT 0,
            dropped_events_estimate INTEGER NOT NULL DEFAULT 0,
            attribution_status TEXT NOT NULL DEFAULT 'ASSIGNED'
        );
        INSERT INTO keyboard_stats_v9 SELECT stat_id, project_id, session_id, app_name, window_start_utc, window_end_utc, window_ist, total_keys, keys_per_minute, avg_hold_ms, category_counts_json, shortcut_counts_json, heatmap_json, confidence_status, is_demo, tracking_state, active_typing_seconds, last_activity_utc, last_activity_ist, repeat_events, dropped_events_estimate, attribution_status FROM keyboard_stats;
        DROP TABLE keyboard_stats;
        ALTER TABLE keyboard_stats_v9 RENAME TO keyboard_stats;
        CREATE INDEX IF NOT EXISTS idx_keyboard_utc ON keyboard_stats(window_start_utc);

        CREATE TABLE keyboard_events_v9 (
            event_id TEXT PRIMARY KEY,
            project_id TEXT,
            session_id TEXT REFERENCES sessions(session_id) ON DELETE SET NULL,
            application_name TEXT NOT NULL,
            executable_path TEXT NOT NULL DEFAULT '',
            process_id INTEGER,
            key_code INTEGER NOT NULL,
            key_category TEXT NOT NULL,
            event_type TEXT NOT NULL CHECK (event_type IN ('KEY_DOWN', 'KEY_UP')),
            is_repeat INTEGER NOT NULL DEFAULT 0,
            modifier_state TEXT NOT NULL DEFAULT 'NONE',
            utc_timestamp TEXT NOT NULL,
            ist_timestamp TEXT NOT NULL,
            attribution_status TEXT NOT NULL CHECK (attribution_status IN ('ASSIGNED', 'UNASSIGNED')),
            dedup_key TEXT
        );
        INSERT INTO keyboard_events_v9 SELECT event_id, project_id, session_id, application_name, executable_path, process_id, key_code, key_category, event_type, is_repeat, modifier_state, utc_timestamp, ist_timestamp, attribution_status, dedup_key FROM keyboard_events;
        DROP TABLE keyboard_events;
        ALTER TABLE keyboard_events_v9 RENAME TO keyboard_events;
        CREATE UNIQUE INDEX IF NOT EXISTS idx_kb_events_dedup ON keyboard_events(dedup_key) WHERE dedup_key IS NOT NULL;
        CREATE INDEX IF NOT EXISTS idx_kb_events_sess_utc ON keyboard_events(session_id, utc_timestamp);

        CREATE TABLE application_usage_v9 (
            usage_id TEXT PRIMARY KEY,
            project_id TEXT,
            session_id TEXT REFERENCES sessions(session_id) ON DELETE SET NULL,
            app_name TEXT NOT NULL,
            window_title_redacted TEXT,
            start_utc TEXT NOT NULL,
            end_utc TEXT,
            duration_seconds REAL NOT NULL DEFAULT 0.0,
            confidence_status TEXT NOT NULL CHECK (confidence_status IN ('VERIFIED', 'CORROBORATED', 'INFERRED', 'UNKNOWN')),
            is_demo INTEGER NOT NULL DEFAULT 0,
            pid INTEGER,
            exe_path TEXT,
            attribution_status TEXT NOT NULL DEFAULT 'ASSIGNED'
        );
        INSERT INTO application_usage_v9 SELECT usage_id, project_id, session_id, app_name, window_title_redacted, start_utc, end_utc, duration_seconds, confidence_status, is_demo, pid, exe_path, attribution_status FROM application_usage;
        DROP TABLE application_usage;
        ALTER TABLE application_usage_v9 RENAME TO application_usage;
        CREATE INDEX IF NOT EXISTS idx_app_usage_sess ON application_usage(session_id, start_utc);

        CREATE TABLE file_changes_v9 (
            change_id TEXT PRIMARY KEY,
            project_id TEXT,
            session_id TEXT REFERENCES sessions(session_id) ON DELETE SET NULL,
            utc_timestamp TEXT NOT NULL,
            ist_timestamp TEXT NOT NULL,
            change_type TEXT NOT NULL CHECK (change_type IN ('CREATED', 'MODIFIED', 'RENAMED', 'DELETED')),
            file_path TEXT NOT NULL,
            old_path TEXT,
            file_category TEXT NOT NULL,
            size_bytes INTEGER,
            sha256 TEXT,
            confidence_status TEXT NOT NULL CHECK (confidence_status IN ('VERIFIED', 'CORROBORATED', 'INFERRED', 'UNKNOWN')),
            is_demo INTEGER NOT NULL DEFAULT 0
        );
        INSERT INTO file_changes_v9 SELECT change_id, project_id, session_id, utc_timestamp, ist_timestamp, change_type, file_path, old_path, file_category, size_bytes, sha256, confidence_status, is_demo FROM file_changes;
        DROP TABLE file_changes;
        ALTER TABLE file_changes_v9 RENAME TO file_changes;
        CREATE INDEX IF NOT EXISTS idx_file_changes_utc ON file_changes(utc_timestamp);

        CREATE TABLE document_snapshots_v9 (
            snapshot_id TEXT PRIMARY KEY,
            project_id TEXT,
            session_id TEXT REFERENCES sessions(session_id) ON DELETE SET NULL,
            file_path TEXT NOT NULL,
            change_type TEXT NOT NULL CHECK (change_type IN ('CREATED', 'MODIFIED', 'NOTE')),
            version INTEGER NOT NULL DEFAULT 1,
            sha256 TEXT NOT NULL,
            content_text TEXT NOT NULL,
            first_observed_utc TEXT NOT NULL,
            last_modified_utc TEXT NOT NULL,
            ist_timestamp TEXT NOT NULL,
            is_note INTEGER NOT NULL DEFAULT 0
        );
        INSERT INTO document_snapshots_v9 SELECT snapshot_id, project_id, session_id, file_path, change_type, version, sha256, content_text, first_observed_utc, last_modified_utc, ist_timestamp, is_note FROM document_snapshots;
        DROP TABLE document_snapshots;
        ALTER TABLE document_snapshots_v9 RENAME TO document_snapshots;
        CREATE INDEX IF NOT EXISTS idx_doc_snapshots_path ON document_snapshots(file_path, version);

        CREATE TABLE document_text_events_v9 (
            text_event_id TEXT PRIMARY KEY,
            project_id TEXT,
            session_id TEXT REFERENCES sessions(session_id) ON DELETE SET NULL,
            file_path TEXT NOT NULL,
            editor_name TEXT NOT NULL,
            action TEXT NOT NULL CHECK (action IN ('TEXT_INSERTED', 'TEXT_DELETED', 'TEXT_REPLACED', 'MULTILINE_PASTE', 'UNDO', 'REDO')),
            offset_pos INTEGER NOT NULL DEFAULT 0,
            inserted_text TEXT NOT NULL DEFAULT '',
            deleted_text TEXT NOT NULL DEFAULT '',
            is_unsaved INTEGER NOT NULL DEFAULT 1,
            utc_timestamp TEXT NOT NULL,
            ist_timestamp TEXT NOT NULL,
            dedup_key TEXT,
            confidence_status TEXT NOT NULL DEFAULT 'VERIFIED'
        );
        INSERT INTO document_text_events_v9 SELECT text_event_id, project_id, session_id, file_path, editor_name, action, offset_pos, inserted_text, deleted_text, is_unsaved, utc_timestamp, ist_timestamp, dedup_key, confidence_status FROM document_text_events;
        DROP TABLE document_text_events;
        ALTER TABLE document_text_events_v9 RENAME TO document_text_events;
        CREATE UNIQUE INDEX IF NOT EXISTS idx_doc_text_events_dedup ON document_text_events(dedup_key) WHERE dedup_key IS NOT NULL;
        CREATE INDEX IF NOT EXISTS idx_doc_text_events_utc ON document_text_events(utc_timestamp);

        CREATE TABLE reports_v9 (
            report_id TEXT PRIMARY KEY,
            project_id TEXT,
            generated_at_utc TEXT NOT NULL,
            generated_at_ist TEXT NOT NULL,
            pdf_path TEXT NOT NULL,
            markdown_path TEXT,
            json_path TEXT,
            pdf_sha256 TEXT NOT NULL,
            page_count INTEGER NOT NULL DEFAULT 0,
            section_count INTEGER NOT NULL DEFAULT 18,
            is_demo INTEGER NOT NULL DEFAULT 0,
            report_version INTEGER NOT NULL DEFAULT 1,
            evidence_watermark TEXT
        );
        INSERT INTO reports_v9 SELECT report_id, project_id, generated_at_utc, generated_at_ist, pdf_path, markdown_path, json_path, pdf_sha256, page_count, section_count, is_demo, report_version, evidence_watermark FROM reports;
        DROP TABLE reports;
        ALTER TABLE reports_v9 RENAME TO reports;

        DROP TABLE IF EXISTS projects;
        DROP TABLE IF EXISTS repositories;
        """,
    ),
    Migration(
        version=10,
        name="exact_document_text_reconstruction",
        sql="""
        CREATE TABLE document_text_events_v10 (
            text_event_id TEXT PRIMARY KEY,
            project_id TEXT,
            session_id TEXT REFERENCES sessions(session_id) ON DELETE SET NULL,
            file_path TEXT NOT NULL,
            editor_name TEXT NOT NULL,
            action TEXT NOT NULL CHECK (action IN ('TEXT_INSERTED', 'TEXT_DELETED', 'TEXT_REPLACED', 'MULTILINE_PASTE', 'UNDO', 'REDO', 'DOCUMENT_SAVED')),
            offset_pos INTEGER NOT NULL DEFAULT 0,
            inserted_text TEXT NOT NULL DEFAULT '',
            deleted_text TEXT NOT NULL DEFAULT '',
            is_unsaved INTEGER NOT NULL DEFAULT 1,
            utc_timestamp TEXT NOT NULL,
            ist_timestamp TEXT NOT NULL,
            dedup_key TEXT,
            confidence_status TEXT NOT NULL DEFAULT 'VERIFIED',
            sequence_no INTEGER NOT NULL DEFAULT 0,
            before_text TEXT NOT NULL DEFAULT '',
            after_text TEXT NOT NULL DEFAULT '',
            cursor_pos INTEGER NOT NULL DEFAULT 0,
            selection_start INTEGER NOT NULL DEFAULT 0,
            selection_end INTEGER NOT NULL DEFAULT 0
        );
        INSERT INTO document_text_events_v10 (
            text_event_id, project_id, session_id, file_path, editor_name, action,
            offset_pos, inserted_text, deleted_text, is_unsaved, utc_timestamp,
            ist_timestamp, dedup_key, confidence_status
        )
        SELECT
            text_event_id, project_id, session_id, file_path, editor_name, action,
            offset_pos, inserted_text, deleted_text, is_unsaved, utc_timestamp,
            ist_timestamp, dedup_key, confidence_status
        FROM document_text_events;
        DROP TABLE document_text_events;
        ALTER TABLE document_text_events_v10 RENAME TO document_text_events;
        CREATE UNIQUE INDEX IF NOT EXISTS idx_doc_text_events_dedup ON document_text_events(dedup_key) WHERE dedup_key IS NOT NULL;
        CREATE INDEX IF NOT EXISTS idx_doc_text_events_utc ON document_text_events(utc_timestamp);
        CREATE INDEX IF NOT EXISTS idx_doc_text_events_file_seq ON document_text_events(file_path, sequence_no, utc_timestamp);
        """,
    ),
    Migration(
        version=11,
        name="application_access_manager_v03",
        sql="""
        CREATE TABLE IF NOT EXISTS application_registry (
            application_id TEXT PRIMARY KEY,
            application_name TEXT NOT NULL,
            executable_name TEXT NOT NULL,
            executable_path TEXT NOT NULL UNIQUE,
            publisher TEXT NOT NULL DEFAULT 'UNKNOWN',
            file_identity TEXT NOT NULL DEFAULT '',
            is_running INTEGER NOT NULL DEFAULT 0,
            last_pid INTEGER,
            integration_capabilities_json TEXT NOT NULL DEFAULT '{}',
            status TEXT NOT NULL DEFAULT 'DISCOVERED' CHECK (status IN ('DISCOVERED', 'SELECTED', 'AUTHORIZED', 'MONITORING', 'PAUSED', 'REVOKED')),
            discovered_at TEXT NOT NULL,
            last_seen_at TEXT NOT NULL,
            last_monitored_at TEXT
        );

        CREATE TABLE IF NOT EXISTS application_authorizations (
            authorization_id TEXT PRIMARY KEY,
            application_id TEXT NOT NULL REFERENCES application_registry(application_id) ON DELETE CASCADE,
            permission_type TEXT NOT NULL CHECK (permission_type IN ('ACTIVITY_MONITORING', 'KEYBOARD_METADATA', 'EXACT_DOCUMENT_TEXT', 'FILE_ACTIVITY')),
            enabled INTEGER NOT NULL DEFAULT 0,
            authorized_at TEXT,
            revoked_at TEXT,
            configuration_version INTEGER NOT NULL DEFAULT 1,
            UNIQUE(application_id, permission_type)
        );

        CREATE TABLE IF NOT EXISTS application_monitoring_events (
            event_id TEXT PRIMARY KEY,
            application_id TEXT NOT NULL REFERENCES application_registry(application_id) ON DELETE CASCADE,
            session_id TEXT REFERENCES sessions(session_id) ON DELETE SET NULL,
            event_type TEXT NOT NULL,
            timestamp TEXT NOT NULL,
            metadata_json TEXT NOT NULL DEFAULT '{}'
        );

        CREATE INDEX IF NOT EXISTS idx_app_reg_exe_name ON application_registry(executable_name);
        CREATE INDEX IF NOT EXISTS idx_app_auth_app_perm ON application_authorizations(application_id, permission_type);
        CREATE INDEX IF NOT EXISTS idx_app_mon_events_app_ts ON application_monitoring_events(application_id, timestamp);
        """,
    ),
]


def apply_migrations(conn: sqlite3.Connection) -> list[int]:
    """Apply all pending migrations inside transactions and return applied versions."""
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            applied_at_utc TEXT NOT NULL
        );
        """
    )
    conn.commit()

    applied_rows = conn.execute("SELECT version FROM schema_migrations").fetchall()
    applied_versions = {int(row[0]) for row in applied_rows}
    newly_applied: list[int] = []

    for migration in sorted(MIGRATIONS, key=lambda m: m.version):
        if migration.version in applied_versions:
            continue
        if migration.version in (9, 10):
            conn.execute("PRAGMA foreign_keys = OFF;")
        with conn:
            buffer = ""
            for line in migration.sql.splitlines():
                stripped = line.strip()
                if not stripped or stripped.startswith("--"):
                    continue
                buffer += line + "\n"
                if sqlite3.complete_statement(buffer):
                    stmt = buffer.strip()
                    if stmt:
                        conn.execute(stmt)
                    buffer = ""
            if buffer.strip():
                conn.execute(buffer.strip())
            conn.execute(
                "INSERT INTO schema_migrations (version, name, applied_at_utc) VALUES (?, ?, datetime('now'))",
                (migration.version, migration.name),
            )
        if migration.version in (9, 10):
            conn.execute("PRAGMA foreign_keys = ON;")
        newly_applied.append(migration.version)

    return newly_applied
