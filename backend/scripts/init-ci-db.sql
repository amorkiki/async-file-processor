DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_client') THEN
    CREATE ROLE app_client LOGIN PASSWORD 'Passw0rd';
  END IF;
END $$;
GRANT USAGE ON SCHEMA public TO app_client;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO app_client;