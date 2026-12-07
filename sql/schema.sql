BEGIN;

CREATE TABLE alembic_version (
    version_num VARCHAR(32) NOT NULL, 
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

-- Running upgrade  -> 0001

CREATE TYPE agent_role AS ENUM ('admin', 'agent', 'viewer');

CREATE TABLE agents (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    login VARCHAR(64) NOT NULL, 
    password_hash TEXT NOT NULL, 
    role agent_role DEFAULT 'agent' NOT NULL, 
    is_active BOOLEAN DEFAULT true NOT NULL, 
    last_login_at TIMESTAMP WITH TIME ZONE, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_agents PRIMARY KEY (id), 
    CONSTRAINT ck_agents_login_normalized CHECK (login = lower(btrim(login)) AND length(login) BETWEEN 3 AND 64), 
    CONSTRAINT uq_agents_login UNIQUE (login)
);

CREATE TYPE report_status AS ENUM ('pending', 'validated', 'in_progress', 'resolved', 'rejected');

CREATE TABLE reports (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    description TEXT NOT NULL, 
    latitude NUMERIC(9, 6) NOT NULL, 
    longitude NUMERIC(9, 6) NOT NULL, 
    photo_key VARCHAR(512) NOT NULL, 
    category VARCHAR(64), 
    status report_status DEFAULT 'pending' NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_reports PRIMARY KEY (id), 
    CONSTRAINT ck_reports_category_len CHECK (category IS NULL OR length(btrim(category)) BETWEEN 1 AND 64), 
    CONSTRAINT ck_reports_latitude_range CHECK (latitude BETWEEN -90 AND 90), 
    CONSTRAINT ck_reports_description_len CHECK (length(btrim(description)) BETWEEN 1 AND 1000), 
    CONSTRAINT ck_reports_photo_key_len CHECK (length(photo_key) BETWEEN 1 AND 512), 
    CONSTRAINT ck_reports_longitude_range CHECK (longitude BETWEEN -180 AND 180), 
    CONSTRAINT uq_reports_photo_key UNIQUE (photo_key)
);

CREATE INDEX ix_reports_public_created_at ON reports (created_at DESC) WHERE status IN ('validated','in_progress','resolved');

CREATE INDEX ix_reports_status_created_at ON reports (status, created_at DESC);

CREATE TYPE verification_outcome AS ENUM ('verified', 'rejected', 'error', 'timeout');

CREATE TABLE report_events (
    id BIGINT GENERATED ALWAYS AS IDENTITY, 
    report_id UUID NOT NULL, 
    agent_id UUID, 
    from_status report_status, 
    to_status report_status NOT NULL, 
    category VARCHAR(64), 
    verification_outcome verification_outcome, 
    verification_ref VARCHAR(128), 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_report_events PRIMARY KEY (id), 
    CONSTRAINT ck_report_events_resolved_is_verified CHECK (to_status <> 'resolved' OR (verification_outcome IS NOT DISTINCT FROM 'verified' AND agent_id IS NOT NULL)), 
    CONSTRAINT ck_report_events_verification_only_on_resolve CHECK (verification_outcome IS NULL OR to_status = 'resolved'), 
    CONSTRAINT ck_report_events_agent_required CHECK (agent_id IS NOT NULL OR from_status IS NULL), 
    CONSTRAINT ck_report_events_status_changes CHECK (from_status IS DISTINCT FROM to_status), 
    CONSTRAINT fk_report_events_agent_id_agents FOREIGN KEY(agent_id) REFERENCES agents (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_report_events_report_id_reports FOREIGN KEY(report_id) REFERENCES reports (id) ON DELETE CASCADE
);

CREATE INDEX ix_report_events_agent_id ON report_events (agent_id);

CREATE INDEX ix_report_events_report_id_created_at ON report_events (report_id, created_at);

CREATE UNIQUE INDEX uq_report_events_one_resolution ON report_events (report_id) WHERE to_status = 'resolved';

CREATE TYPE attempt_status AS ENUM ('pending', 'verified', 'failed', 'expired');

CREATE TABLE resolution_attempts (
    id UUID DEFAULT gen_random_uuid() NOT NULL, 
    report_id UUID NOT NULL, 
    agent_id UUID NOT NULL, 
    idempotency_key VARCHAR(128) NOT NULL, 
    status attempt_status DEFAULT 'pending' NOT NULL, 
    outcome verification_outcome, 
    halisi_ref VARCHAR(128), 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    expires_at TIMESTAMP WITH TIME ZONE DEFAULT now() + interval '5 minutes' NOT NULL, 
    completed_at TIMESTAMP WITH TIME ZONE, 
    CONSTRAINT pk_resolution_attempts PRIMARY KEY (id), 
    CONSTRAINT ck_resolution_attempts_completed_consistency CHECK ((status = 'pending') = (completed_at IS NULL)), 
    CONSTRAINT ck_resolution_attempts_expiry_after_creation CHECK (expires_at > created_at), 
    CONSTRAINT fk_resolution_attempts_agent_id_agents FOREIGN KEY(agent_id) REFERENCES agents (id) ON DELETE RESTRICT, 
    CONSTRAINT fk_resolution_attempts_report_id_reports FOREIGN KEY(report_id) REFERENCES reports (id) ON DELETE CASCADE, 
    CONSTRAINT uq_resolution_attempts_idempotency_key UNIQUE (idempotency_key)
);

CREATE INDEX ix_resolution_attempts_report_id ON resolution_attempts (report_id);

CREATE UNIQUE INDEX uq_resolution_attempts_one_pending ON resolution_attempts (report_id) WHERE status = 'pending';

CREATE OR REPLACE FUNCTION set_updated_at() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        NEW.updated_at := now();
        RETURN NEW;
    END $$;;

CREATE TRIGGER trg_agents_updated_at BEFORE UPDATE ON agents FOR EACH ROW EXECUTE FUNCTION set_updated_at();;

CREATE TRIGGER trg_reports_updated_at BEFORE UPDATE ON reports FOR EACH ROW EXECUTE FUNCTION set_updated_at();;

CREATE OR REPLACE FUNCTION enforce_report_status_transition() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
        IF TG_OP = 'INSERT' THEN
            IF NEW.status <> 'pending' THEN
                RAISE EXCEPTION 'Un signalement est toujours cree en pending (recu: %%)', NEW.status
                    USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END IF;
        IF NEW.status IS NOT DISTINCT FROM OLD.status THEN
            RETURN NEW;
        END IF;
        IF NOT (
            (OLD.status = 'pending'     AND NEW.status IN ('validated', 'rejected')) OR
            (OLD.status = 'validated'   AND NEW.status IN ('in_progress', 'rejected')) OR
            (OLD.status = 'in_progress' AND NEW.status IN ('resolved', 'rejected'))
        ) THEN
            RAISE EXCEPTION 'Transition interdite : %% -> %%', OLD.status, NEW.status
                USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END $$;;

CREATE TRIGGER trg_reports_status_transition BEFORE INSERT OR UPDATE OF status ON reports FOR EACH ROW EXECUTE FUNCTION enforce_report_status_transition();;

CREATE OR REPLACE FUNCTION forbid_report_event_mutation() RETURNS trigger
    LANGUAGE plpgsql AS $$
    BEGIN
        RAISE EXCEPTION 'report_events est en ajout seul (%% interdit)', TG_OP
            USING ERRCODE = 'insufficient_privilege';
    END $$;;

CREATE TRIGGER trg_report_events_append_only BEFORE UPDATE ON report_events FOR EACH ROW EXECUTE FUNCTION forbid_report_event_mutation();;

INSERT INTO alembic_version (version_num) VALUES ('0001') RETURNING alembic_version.version_num;

COMMIT;

