-- 0002 Integrity triggers. Triggers also stop MySQL root, which privileges cannot.
-- (TRUNCATE and DROP bypass triggers; they are admin-only and out of the app's reach.)

CREATE TRIGGER trg_matter_immutable_identity
BEFORE UPDATE ON matter
FOR EACH ROW
BEGIN
  IF NOT (NEW.tracking_code <=> OLD.tracking_code) OR NOT (NEW.matter_uuid <=> OLD.matter_uuid) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'matter identity (matter_uuid, tracking_code) is immutable';
  END IF;
END
-- @@
CREATE TRIGGER trg_audit_log_no_update
BEFORE UPDATE ON audit_log
FOR EACH ROW
BEGIN
  SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'audit_log is append-only';
END
-- @@
CREATE TRIGGER trg_audit_log_no_delete
BEFORE DELETE ON audit_log
FOR EACH ROW
BEGIN
  SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'audit_log is append-only';
END
