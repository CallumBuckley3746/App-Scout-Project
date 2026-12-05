CREATE TABLE user_sessions (
    token_hash bytea PRIMARY KEY CHECK (octet_length(token_hash) = 32),
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at timestamptz NOT NULL
);
CREATE INDEX ix_user_sessions_expiry ON user_sessions (expires_at);
CREATE INDEX ix_user_sessions_user ON user_sessions (user_id);

CREATE TABLE simulation_overrides (
    service_id uuid PRIMARY KEY REFERENCES services(id) ON DELETE CASCADE,
    status text NOT NULL CHECK (status IN ('down', 'degraded')),
    token uuid NOT NULL,
    expires_at timestamptz NOT NULL
);
