-- Only mounted into the dedicated test PostgreSQL container.
COMMENT ON DATABASE downdetector_test IS 'DownDetector isolated tests only';
CREATE DATABASE downdetector_migrations_test OWNER downdetector_test;
COMMENT ON DATABASE downdetector_migrations_test IS 'DownDetector isolated tests only';
