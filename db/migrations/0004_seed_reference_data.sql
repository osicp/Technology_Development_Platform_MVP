-- 0004 Synthetic reference data only. No real names, emails or IDs.

INSERT INTO college_lookup (college_code, name) VALUES
  ('ENGR', 'Engineering (synthetic)'),
  ('SCIE', 'Science (synthetic)'),
  ('BUSI', 'Business (synthetic)'),
  ('EDUC', 'Education (synthetic)'),
  ('ARTS', 'Arts and Letters (synthetic)'),
  ('NURS', 'Nursing (synthetic)'),
  ('MEDI', 'Medicine (synthetic)'),
  ('OTHER', 'Other or unmapped unit')
-- @@
INSERT INTO app_user (user_id, display_name, role, college_code) VALUES
  ('00000000-0000-4000-8000-000000000001', 'Synthetic PI', 'pi', 'ENGR'),
  ('00000000-0000-4000-8000-000000000002', 'Synthetic BD Student', 'bd_student', NULL),
  ('00000000-0000-4000-8000-000000000003', 'Synthetic Marketing Student', 'marketing_student', NULL),
  ('00000000-0000-4000-8000-000000000004', 'Synthetic Marketing Lead', 'marketing_lead', NULL),
  ('00000000-0000-4000-8000-000000000005', 'Synthetic Salesforce Specialist', 'salesforce_specialist', NULL),
  ('00000000-0000-4000-8000-000000000006', 'Synthetic IT Support', 'it_support', NULL),
  ('00000000-0000-4000-8000-000000000007', 'Research Commercialization Specialist (synthetic)', 'commercialization_specialist', NULL),
  ('00000000-0000-4000-8000-000000000008', 'IP Lawyer (synthetic)', 'ip_lawyer', NULL),
  ('00000000-0000-4000-8000-000000000009', 'Synthetic Leadership', 'leadership', NULL),
  ('00000000-0000-4000-8000-000000000010', 'Synthetic Mentor', 'mentor', NULL)
