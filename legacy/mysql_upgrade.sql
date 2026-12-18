-- Run this once in MySQL Workbench for an existing FindPartner database.
USE roommate_radar;
CREATE TABLE IF NOT EXISTS connection_requests (
  id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
  sender_id INT NOT NULL,
  recipient_id INT NOT NULL,
  listing_id INT NULL,
  kind VARCHAR(16) NOT NULL,
  message VARCHAR(500) NOT NULL,
  move_in_date DATE NULL,
  status VARCHAR(16) NOT NULL DEFAULT 'pending',
  created_at DATETIME NULL,
  INDEX ix_connection_requests_sender_id (sender_id),
  INDEX ix_connection_requests_recipient_id (recipient_id),
  FOREIGN KEY (sender_id) REFERENCES users(id),
  FOREIGN KEY (recipient_id) REFERENCES users(id),
  FOREIGN KEY (listing_id) REFERENCES listings(id)
);
