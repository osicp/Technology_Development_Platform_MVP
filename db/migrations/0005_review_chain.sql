-- 0005 Review chain (FR-CORRECTION-02): BD Lead role, deliverables, append-only review decisions.
-- The chain applies to deliverables (documents and AI drafts), not to the matter itself.

ALTER TABLE app_user MODIFY role ENUM('pi','bd_student','bd_lead','marketing_student','marketing_lead',
  'salesforce_specialist','it_support','commercialization_specialist','ip_lawyer','leadership','mentor') NOT NULL
-- @@
INSERT INTO app_user (user_id, display_name, role, college_code) VALUES
  ('00000000-0000-4000-8000-000000000011', 'Synthetic BD Lead', 'bd_lead', NULL)
-- @@
CREATE TABLE deliverable (
  deliverable_id        CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  matter_uuid           CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  team                  ENUM('bd','marketing') NOT NULL,
  kind                  ENUM('commercial_summary','keyword_list','marketing_brief') NOT NULL,
  title                 VARCHAR(200) NOT NULL,
  body                  MEDIUMTEXT NOT NULL,
  review_status         ENUM('ai_draft','awaiting_student','awaiting_lead','awaiting_chris','awaiting_dana',
                             'awaiting_pi','campaign_ready') NOT NULL DEFAULT 'awaiting_student',
  returned_for_revision TINYINT(1) NOT NULL DEFAULT 0,
  created_by            CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  created_at            DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  last_activity_at      DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (deliverable_id),
  KEY ix_deliverable_matter (matter_uuid),
  KEY ix_deliverable_status (review_status),
  CONSTRAINT fk_deliverable_matter FOREIGN KEY (matter_uuid) REFERENCES matter (matter_uuid),
  CONSTRAINT fk_deliverable_creator FOREIGN KEY (created_by) REFERENCES app_user (user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
-- @@
CREATE TABLE review_decision (
  decision_id      BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  deliverable_id   CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  from_status      ENUM('ai_draft','awaiting_student','awaiting_lead','awaiting_chris','awaiting_dana',
                        'awaiting_pi','campaign_ready') NOT NULL,
  to_status        ENUM('ai_draft','awaiting_student','awaiting_lead','awaiting_chris','awaiting_dana',
                        'awaiting_pi','campaign_ready') NOT NULL,
  action_type      ENUM('deliverable_approved','deliverable_returned','deliverable_resubmitted') NOT NULL,
  reviewer_user_id CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  reviewer_role    VARCHAR(40) NOT NULL,
  note             TEXT NULL,
  decided_at       DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (decision_id),
  KEY ix_decision_deliverable (deliverable_id),
  CONSTRAINT fk_decision_deliverable FOREIGN KEY (deliverable_id) REFERENCES deliverable (deliverable_id),
  CONSTRAINT fk_decision_reviewer FOREIGN KEY (reviewer_user_id) REFERENCES app_user (user_id),
  CONSTRAINT chk_return_needs_note CHECK (action_type <> 'deliverable_returned'
    OR (note IS NOT NULL AND CHAR_LENGTH(TRIM(note)) > 0))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
-- @@
CREATE TRIGGER trg_deliverable_immutable_identity
BEFORE UPDATE ON deliverable
FOR EACH ROW
BEGIN
  IF NOT (NEW.deliverable_id <=> OLD.deliverable_id) OR NOT (NEW.matter_uuid <=> OLD.matter_uuid)
     OR NOT (NEW.team <=> OLD.team) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'deliverable identity (id, matter, team) is immutable';
  END IF;
END
-- @@
CREATE TRIGGER trg_review_decision_no_update
BEFORE UPDATE ON review_decision
FOR EACH ROW
BEGIN
  SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'review_decision is append-only';
END
-- @@
CREATE TRIGGER trg_review_decision_no_delete
BEFORE DELETE ON review_decision
FOR EACH ROW
BEGIN
  SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'review_decision is append-only';
END
-- @@
GRANT INSERT, UPDATE ON `{{CORE_DB}}`.deliverable TO '{{APP_USER}}'@'%'
-- @@
GRANT INSERT ON `{{CORE_DB}}`.review_decision TO '{{APP_USER}}'@'%'
