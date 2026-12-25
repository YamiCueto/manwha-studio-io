-- Template only: replace placeholders locally before executing.
-- NEVER commit real passwords or execute this script automatically.

CREATE USER IF NOT EXISTS 'manhwa_app'@'127.0.0.1'
  IDENTIFIED BY '<REPLACE_WITH_DEV_APP_PASSWORD>';
CREATE USER IF NOT EXISTS 'manhwa_app'@'localhost'
  IDENTIFIED BY '<REPLACE_WITH_DEV_APP_PASSWORD>';

CREATE USER IF NOT EXISTS 'manhwa_migrator'@'127.0.0.1'
  IDENTIFIED BY '<REPLACE_WITH_DEV_MIGRATOR_PASSWORD>';
CREATE USER IF NOT EXISTS 'manhwa_migrator'@'localhost'
  IDENTIFIED BY '<REPLACE_WITH_DEV_MIGRATOR_PASSWORD>';

CREATE USER IF NOT EXISTS 'manhwa_test_app'@'127.0.0.1'
  IDENTIFIED BY '<REPLACE_WITH_TEST_APP_PASSWORD>';
CREATE USER IF NOT EXISTS 'manhwa_test_app'@'localhost'
  IDENTIFIED BY '<REPLACE_WITH_TEST_APP_PASSWORD>';

CREATE USER IF NOT EXISTS 'manhwa_test_migrator'@'127.0.0.1'
  IDENTIFIED BY '<REPLACE_WITH_TEST_MIGRATOR_PASSWORD>';
CREATE USER IF NOT EXISTS 'manhwa_test_migrator'@'localhost'
  IDENTIFIED BY '<REPLACE_WITH_TEST_MIGRATOR_PASSWORD>';

GRANT SELECT, INSERT, UPDATE, DELETE
  ON `manhwa_studio`.* TO 'manhwa_app'@'127.0.0.1';
GRANT SELECT, INSERT, UPDATE, DELETE
  ON `manhwa_studio`.* TO 'manhwa_app'@'localhost';

GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, DROP, REFERENCES
  ON `manhwa_studio`.* TO 'manhwa_migrator'@'127.0.0.1';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, DROP, REFERENCES
  ON `manhwa_studio`.* TO 'manhwa_migrator'@'localhost';

GRANT SELECT, INSERT, UPDATE, DELETE
  ON `manhwa_studio_test`.* TO 'manhwa_test_app'@'127.0.0.1';
GRANT SELECT, INSERT, UPDATE, DELETE
  ON `manhwa_studio_test`.* TO 'manhwa_test_app'@'localhost';

GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, DROP, REFERENCES
  ON `manhwa_studio_test`.* TO 'manhwa_test_migrator'@'127.0.0.1';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, DROP, REFERENCES
  ON `manhwa_studio_test`.* TO 'manhwa_test_migrator'@'localhost';

FLUSH PRIVILEGES;
