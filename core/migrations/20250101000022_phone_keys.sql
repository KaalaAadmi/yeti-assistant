-- migrate:up
-- Milestone 12: a phone can be removed after it has decided approvals. The approval keeps its
-- result, and `decided_device` goes null. One phone key per person and kind of phone.
ALTER TABLE approvals DROP CONSTRAINT approvals_decided_device_fkey;
ALTER TABLE approvals ADD CONSTRAINT approvals_decided_device_fkey
  FOREIGN KEY (decided_device) REFERENCES devices ON DELETE SET NULL;
CREATE UNIQUE INDEX devices_one_phone_key ON devices (user_id, platform)
  WHERE platform IN ('ios','android');

-- migrate:down
DROP INDEX devices_one_phone_key;
ALTER TABLE approvals DROP CONSTRAINT approvals_decided_device_fkey;
ALTER TABLE approvals ADD CONSTRAINT approvals_decided_device_fkey
  FOREIGN KEY (decided_device) REFERENCES devices;
