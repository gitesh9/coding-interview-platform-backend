-- Full schema. Safe to re-run, and upgrades an existing `submissions` table.
--   psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f db/schema.sql

DO $$ BEGIN CREATE TYPE user_role AS ENUM ('interviewer', 'candidate');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN CREATE TYPE difficultyenum AS ENUM ('easy', 'medium', 'hard');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN CREATE TYPE problem_status AS ENUM ('solved', 'attempted', 'not_attempted');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN CREATE TYPE session_status AS ENUM ('waiting', 'active', 'completed');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

CREATE TABLE IF NOT EXISTS users (
    id              serial PRIMARY KEY,
    name            varchar NOT NULL,
    email           varchar NOT NULL UNIQUE,
    hashed_password varchar NOT NULL,
    role            user_role NOT NULL DEFAULT 'candidate'
);

CREATE TABLE IF NOT EXISTS problems (
    id                 serial PRIMARY KEY,
    slug               text NOT NULL,
    title              text NOT NULL,
    description        text NOT NULL,
    difficulty         difficultyenum NOT NULL,
    tags               text,
    constraints        text,
    input_schema       jsonb NOT NULL,
    code_templates     jsonb NOT NULL,
    official_solution  text NOT NULL,
    execution_template jsonb NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_problems_slug ON problems (slug);

CREATE TABLE IF NOT EXISTS sample_testcases (
    id              serial PRIMARY KEY,
    problem_id      integer REFERENCES problems (id),
    input_data      text,
    expected_output text,
    explanation     text
);
CREATE INDEX IF NOT EXISTS ix_sample_testcases_problem_id ON sample_testcases (problem_id);

-- Used by Submit only; never sent to clients.
CREATE TABLE IF NOT EXISTS hidden_testcases (
    id              serial PRIMARY KEY,
    problem_id      integer NOT NULL REFERENCES problems (id),
    input_data      text NOT NULL,
    expected_output text NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_hidden_testcases_problem_id ON hidden_testcases (problem_id);

CREATE TABLE IF NOT EXISTS hints (
    id         serial PRIMARY KEY,
    problem_id integer REFERENCES problems (id),
    text       text
);

CREATE TABLE IF NOT EXISTS discussions (
    id         serial PRIMARY KEY,
    problem_id integer REFERENCES problems (id),
    user_id    integer NOT NULL,
    comment    text,
    created_at timestamp DEFAULT now()
);

CREATE TABLE IF NOT EXISTS user_problem_status (
    id           serial PRIMARY KEY,
    user_id      integer NOT NULL,
    problem_id   integer REFERENCES problems (id),
    status       problem_status NOT NULL,
    last_updated timestamp DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_user_problem_status ON user_problem_status (user_id, problem_id);

CREATE TABLE IF NOT EXISTS submissions (
    id                serial PRIMARY KEY,
    problem_id        integer NOT NULL,
    user_id           integer NOT NULL,
    code              text NOT NULL,
    language          varchar NOT NULL,
    status            varchar NOT NULL,
    runtime           varchar,
    test_cases_passed integer,
    total_test_cases  integer,
    submitted_at      timestamptz DEFAULT now()
);

-- Older databases may hold either service's earlier version of the table.
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM information_schema.columns
               WHERE table_schema = current_schema() AND table_name = 'submissions'
                 AND column_name = 'status' AND data_type = 'USER-DEFINED') THEN
        ALTER TABLE submissions ALTER COLUMN status TYPE varchar
            USING CASE status::text WHEN 'successfull' THEN 'Accepted' ELSE 'Wrong Answer' END;
    END IF;
    IF EXISTS (SELECT 1 FROM information_schema.columns
               WHERE table_schema = current_schema() AND table_name = 'submissions'
                 AND column_name = 'user_id' AND data_type = 'character varying') THEN
        ALTER TABLE submissions ALTER COLUMN user_id TYPE integer USING user_id::integer;
    END IF;
END $$;
ALTER TABLE submissions ADD COLUMN IF NOT EXISTS runtime varchar;
ALTER TABLE submissions ADD COLUMN IF NOT EXISTS test_cases_passed integer;
ALTER TABLE submissions ADD COLUMN IF NOT EXISTS total_test_cases integer;
ALTER TABLE submissions ALTER COLUMN submitted_at SET DEFAULT now();
CREATE INDEX IF NOT EXISTS ix_submissions_problem_id ON submissions (problem_id);
CREATE INDEX IF NOT EXISTS ix_submissions_user_id ON submissions (user_id);

CREATE TABLE IF NOT EXISTS interview_sessions (
    id             varchar PRIMARY KEY,
    interviewer_id varchar NOT NULL,
    candidate_id   varchar,
    candidate_name varchar,
    problem_ids    integer[] NOT NULL,
    problem_titles varchar[],
    time_limit     integer NOT NULL DEFAULT 45,
    status         session_status NOT NULL DEFAULT 'waiting',
    join_code      varchar NOT NULL UNIQUE,
    created_at     timestamp,
    scheduled_at   timestamp
);
CREATE INDEX IF NOT EXISTS ix_interview_sessions_interviewer_id ON interview_sessions (interviewer_id);
