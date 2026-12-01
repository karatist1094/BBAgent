-- Executed on first boot of a fresh PostgreSQL data directory.
\getenv bank_password BANK_DB_PASSWORD
\getenv coordinator_password COORDINATOR_DB_PASSWORD
\getenv web_password WEB_DB_PASSWORD
\getenv knowledge_password KNOWLEDGE_DB_PASSWORD
\getenv keycloak_password KC_DB_PASS

CREATE ROLE bank WITH LOGIN PASSWORD :'bank_password';
CREATE ROLE coordinator WITH LOGIN PASSWORD :'coordinator_password';
CREATE ROLE web WITH LOGIN PASSWORD :'web_password';
CREATE ROLE knowledge WITH LOGIN PASSWORD :'knowledge_password';
CREATE ROLE keycloak WITH LOGIN PASSWORD :'keycloak_password';

CREATE DATABASE bank OWNER bank ENCODING 'UTF8';
CREATE DATABASE coordinator OWNER coordinator ENCODING 'UTF8';
CREATE DATABASE web OWNER web ENCODING 'UTF8';
CREATE DATABASE knowledge OWNER knowledge ENCODING 'UTF8';
CREATE DATABASE keycloak OWNER keycloak ENCODING 'UTF8';

REVOKE ALL ON DATABASE bank, coordinator, web, knowledge, keycloak FROM PUBLIC;

\connect bank
ALTER SCHEMA public OWNER TO bank;

\connect coordinator
ALTER SCHEMA public OWNER TO coordinator;

\connect web
ALTER SCHEMA public OWNER TO web;

\connect knowledge
ALTER SCHEMA public OWNER TO knowledge;
CREATE EXTENSION IF NOT EXISTS vector;

\connect keycloak
ALTER SCHEMA public OWNER TO keycloak;
