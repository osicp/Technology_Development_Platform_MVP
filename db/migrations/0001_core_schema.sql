-- 0001 Core schema (slice 3: concept intake data layer).
-- Statements are separated by lines containing only "-- @@".
-- Identifier columns use ascii_bin so comparisons are exact and case-sensitive.

CREATE TABLE college_lookup (
  college_code VARCHAR(5) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  name         VARCHAR(120) NOT NULL,
  PRIMARY KEY (college_code),
  CONSTRAINT chk_college_code CHECK (REGEXP_LIKE(college_code, '^[A-Z]{3,5}$', 'c'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
-- @@
CREATE TABLE app_user (
  user_id      CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  display_name VARCHAR(120) NOT NULL,
  role         ENUM('pi','bd_student','marketing_student','marketing_lead','salesforce_specialist',
                    'it_support','commercialization_specialist','ip_lawyer','leadership','mentor') NOT NULL,
  college_code VARCHAR(5) CHARACTER SET ascii COLLATE ascii_bin NULL,
  active       TINYINT(1) NOT NULL DEFAULT 1,
  PRIMARY KEY (user_id),
  CONSTRAINT fk_app_user_college FOREIGN KEY (college_code) REFERENCES college_lookup (college_code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
-- @@
CREATE TABLE tracking_sequence (
  year         SMALLINT UNSIGNED NOT NULL,
  college_code VARCHAR(5) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  last_number   SMALLINT UNSIGNED NOT NULL,
  PRIMARY KEY (year, college_code),
  CONSTRAINT fk_sequence_college FOREIGN KEY (college_code) REFERENCES college_lookup (college_code),
  CONSTRAINT chk_sequence_range CHECK (last_number BETWEEN 1 AND 9999)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
-- @@
CREATE TABLE matter (
  matter_uuid          CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  tracking_code        VARCHAR(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  wellspring_id        VARCHAR(40) CHARACTER SET ascii COLLATE ascii_bin NULL,
  wellspring_synced_at DATETIME(3) NULL,
  title                VARCHAR(200) NOT NULL,
  lifecycle_state      ENUM('concept_submitted','screening','exception_lock','maturation','legal_gate',
                            'pending_wellspring_sync','pathway_selection','active_campaign','finalized')
                       NOT NULL DEFAULT 'concept_submitted',
  disclosure_declared  ENUM('pre_disclosure','post_disclosure') NOT NULL DEFAULT 'pre_disclosure',
  disclosure_verified_by CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NULL,
  disclosure_verified_at DATETIME(3) NULL,
  export_status        ENUM('clear','restricted','unknown') NOT NULL DEFAULT 'unknown',
  pathway              ENUM('unassigned','licensing','startup') NOT NULL DEFAULT 'unassigned',
  annual_review_due    DATE NULL,
  college_code         VARCHAR(5) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  pi_user_id           CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  created_at           DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  last_activity_at     DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (matter_uuid),
  UNIQUE KEY uq_matter_tracking_code (tracking_code),
  UNIQUE KEY uq_matter_wellspring_id (wellspring_id),
  CONSTRAINT chk_matter_tracking_code
    CHECK (REGEXP_LIKE(tracking_code, '^[0-9]{4}-[A-Z]{3,5}-[0-9]{4}$', 'c')),
  CONSTRAINT fk_matter_college FOREIGN KEY (college_code) REFERENCES college_lookup (college_code),
  CONSTRAINT fk_matter_pi FOREIGN KEY (pi_user_id) REFERENCES app_user (user_id),
  CONSTRAINT fk_matter_verifier FOREIGN KEY (disclosure_verified_by) REFERENCES app_user (user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
-- @@
CREATE TABLE concept_submission (
  submission_id          CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  matter_uuid            CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  intake_channel         ENUM('fau_sso','qualtrics_sfdc') NOT NULL,
  inventor_bio           TEXT NOT NULL,
  problem_statement      TEXT NOT NULL,
  solution_brief         TEXT NOT NULL,
  technical_description  TEXT NOT NULL,
  rd_steps               TEXT NOT NULL,
  competitive_advantage  TEXT NOT NULL,
  target_markets         TEXT NOT NULL,
  irb_status             ENUM('not_started','in_progress','approved','not_applicable','unknown') NOT NULL DEFAULT 'unknown',
  mta_dua_needed         ENUM('yes','no','unknown') NOT NULL DEFAULT 'unknown',
  export_control_declared ENUM('yes','no','unknown') NOT NULL DEFAULT 'unknown',
  submitted_at           DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (submission_id),
  UNIQUE KEY uq_submission_matter (matter_uuid),
  CONSTRAINT fk_submission_matter FOREIGN KEY (matter_uuid) REFERENCES matter (matter_uuid)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
-- @@
CREATE TABLE audit_log (
  audit_id         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  actor_user_id    CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NULL,
  action_type      VARCHAR(60) NOT NULL,
  entity_type      VARCHAR(60) NOT NULL,
  entity_id        VARCHAR(64) NOT NULL,
  field_changed    VARCHAR(60) NULL,
  old_value_masked VARCHAR(255) NULL,
  new_value_masked VARCHAR(255) NULL,
  recorded_at      DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (audit_id),
  KEY ix_audit_entity (entity_type, entity_id),
  CONSTRAINT fk_audit_actor FOREIGN KEY (actor_user_id) REFERENCES app_user (user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
-- @@
CREATE TABLE blind_triage_ticket (
  incident_id          CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  created_at           DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  matter_tracking_code VARCHAR(32) CHARACTER SET ascii COLLATE ascii_bin NULL,
  sender_email         VARCHAR(254) NOT NULL,
  ingress_channel      ENUM('email_alias','outlook_addin','portal','upload','salesforce_pull') NOT NULL,
  rule_category        VARCHAR(40) NOT NULL,
  zero_bytes_persisted TINYINT(1) NOT NULL DEFAULT 1,
  status               ENUM('open','escalated','closed') NOT NULL DEFAULT 'open',
  PRIMARY KEY (incident_id),
  CONSTRAINT chk_zero_bytes CHECK (zero_bytes_persisted = 1)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
