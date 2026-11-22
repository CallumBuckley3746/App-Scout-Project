ALTER TABLE users ADD COLUMN username VARCHAR(32);

ALTER TABLE users ADD CONSTRAINT uq_users_username UNIQUE (username);

ALTER TABLE users ADD CONSTRAINT ck_users_username CHECK (username IS NULL OR username ~ '^[a-z0-9_]{3,32}$');
