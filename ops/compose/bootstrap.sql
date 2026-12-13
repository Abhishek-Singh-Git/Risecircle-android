CREATE ROLE rise_purge NOLOGIN NOBYPASSRLS;
CREATE ROLE rise_owner NOLOGIN NOBYPASSRLS;
CREATE ROLE migrator LOGIN NOINHERIT NOBYPASSRLS;
GRANT rise_owner TO migrator;
CREATE ROLE api LOGIN NOBYPASSRLS;
CREATE ROLE worker LOGIN NOBYPASSRLS;
CREATE ROLE restricted_admin LOGIN NOBYPASSRLS;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO rise_owner;
GRANT USAGE ON SCHEMA public TO migrator, api, worker, restricted_admin;
DO $$
BEGIN
 EXECUTE format('REVOKE ALL ON DATABASE %I FROM PUBLIC',current_database());
 EXECUTE format('GRANT CREATE ON DATABASE %I TO rise_owner',current_database());
 EXECUTE format('GRANT CONNECT ON DATABASE %I TO migrator,api,worker,restricted_admin',current_database());
END $$;
