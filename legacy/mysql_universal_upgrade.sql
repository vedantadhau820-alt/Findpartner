-- Run ONCE on your existing MySQL database. Back up your data first.
USE roommate_radar;
ALTER TABLE listings ADD COLUMN verification_requested BOOLEAN NOT NULL DEFAULT FALSE;
-- Old `college` columns remain in the database for compatibility,
-- but FindPartner now uses them to store area/city values.
-- Existing old 'full' listing statuses can be updated manually:
-- UPDATE listings SET occupancy_status='has_roommate' WHERE occupancy_status='full';
-- Only run the UPDATE above if it accurately describes those properties.
