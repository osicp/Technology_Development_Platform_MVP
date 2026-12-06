-- 0006 Read-only Salesforce sync (FR-Extraction-03): run history, open flags, and a contact cache.
-- Only the sync role writes these tables. The app role keeps SELECT only (schema-wide grant from init).
-- Flags carry a Salesforce record ID and a reason code, never record content.

CREATE TABLE sync_run (
  run_id          BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  trigger_type    ENUM('manual','scheduled') NOT NULL,
  status          ENUM('running','ok','failed','refused') NOT NULL,
  reason          VARCHAR(40) NULL,
  started_at      DATETIME(3) NOT NULL,
  finished_at     DATETIME(3) NULL,
  calls_made      INT UNSIGNED NOT NULL DEFAULT 0,
  matters_updated INT UNSIGNED NOT NULL DEFAULT 0,
  contacts_cached INT UNSIGNED NOT NULL DEFAULT 0,
  flags_raised    INT UNSIGNED NOT NULL DEFAULT 0,
  started_by      CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NULL,
  PRIMARY KEY (run_id),
  KEY ix_sync_run_started (started_at),
  CONSTRAINT fk_sync_run_user FOREIGN KEY (started_by) REFERENCES app_user (user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
-- @@
CREATE TABLE sync_flag (
  flag_id       BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  run_id        BIGINT UNSIGNED NOT NULL,
  sf_id         VARCHAR(40) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  object_type   ENUM('contact','disclosure') NOT NULL,
  reason        VARCHAR(40) NOT NULL,
  first_seen_at DATETIME(3) NOT NULL,
  last_seen_at  DATETIME(3) NOT NULL,
  resolved_at   DATETIME(3) NULL,
  PRIMARY KEY (flag_id),
  UNIQUE KEY uq_sync_flag (sf_id, object_type, reason),
  KEY ix_sync_flag_open (resolved_at),
  CONSTRAINT fk_sync_flag_run FOREIGN KEY (run_id) REFERENCES sync_run (run_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
-- @@
CREATE TABLE crm_contact (
  sf_id        VARCHAR(40) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  name         VARCHAR(200) NOT NULL,
  email        VARCHAR(254) NULL,
  account_name VARCHAR(200) NULL,
  synced_at    DATETIME(3) NOT NULL,
  PRIMARY KEY (sf_id),
  KEY ix_crm_contact_email (email)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
-- @@
GRANT INSERT, UPDATE ON `{{CORE_DB}}`.sync_run TO '{{SYNC_USER}}'@'%'
-- @@
GRANT INSERT, UPDATE ON `{{CORE_DB}}`.sync_flag TO '{{SYNC_USER}}'@'%'
-- @@
GRANT INSERT, UPDATE, DELETE ON `{{CORE_DB}}`.crm_contact TO '{{SYNC_USER}}'@'%'
-- @@
GRANT INSERT ON `{{CORE_DB}}`.audit_log TO '{{SYNC_USER}}'@'%'
