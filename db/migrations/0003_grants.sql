-- 0003 Least-privilege grants. The init script gave app and sync SELECT on the whole core schema.
-- Column lists are explicit: MySQL can only grant, not "all except", at column level.
-- Nobody but the migration (root) role may DELETE matters; wellspring_id is writable only by sync.

GRANT INSERT (matter_uuid, tracking_code, title, lifecycle_state, disclosure_declared, export_status,
              pathway, college_code, pi_user_id)
  ON `{{CORE_DB}}`.matter TO '{{APP_USER}}'@'%'
-- @@
GRANT UPDATE (title, lifecycle_state, disclosure_declared, disclosure_verified_by, disclosure_verified_at,
              export_status, pathway, annual_review_due, last_activity_at)
  ON `{{CORE_DB}}`.matter TO '{{APP_USER}}'@'%'
-- @@
GRANT UPDATE (wellspring_id, wellspring_synced_at)
  ON `{{CORE_DB}}`.matter TO '{{SYNC_USER}}'@'%'
-- @@
GRANT INSERT, UPDATE ON `{{CORE_DB}}`.tracking_sequence TO '{{APP_USER}}'@'%'
-- @@
GRANT INSERT ON `{{CORE_DB}}`.concept_submission TO '{{APP_USER}}'@'%'
-- @@
GRANT INSERT ON `{{CORE_DB}}`.audit_log TO '{{APP_USER}}'@'%'
-- @@
GRANT INSERT ON `{{CORE_DB}}`.blind_triage_ticket TO '{{APP_USER}}'@'%'
-- @@
GRANT UPDATE (status) ON `{{CORE_DB}}`.blind_triage_ticket TO '{{APP_USER}}'@'%'
