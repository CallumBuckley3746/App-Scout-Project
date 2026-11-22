CREATE TABLE services (
    id UUID NOT NULL,
    slug VARCHAR(64) NOT NULL,
    name VARCHAR(100) NOT NULL,
    company_name VARCHAR(100),
    description TEXT,
    domain VARCHAR(253) NOT NULL,
    homepage_url VARCHAR(2048) NOT NULL,
    created_by UUID,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT pk_services PRIMARY KEY (id),
    CONSTRAINT uq_services_slug UNIQUE (slug),
    CONSTRAINT uq_services_domain UNIQUE (domain),
    CONSTRAINT ck_services_slug CHECK (slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
    CONSTRAINT ck_services_name CHECK (length(btrim(name)) > 0),
    CONSTRAINT ck_services_domain CHECK (domain ~ '^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$'),
    CONSTRAINT ck_services_homepage_url CHECK (homepage_url LIKE 'https://%'),
    CONSTRAINT fk_services_created_by_users FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL
);

CREATE TABLE checks (
    id UUID NOT NULL,
    service_id UUID NOT NULL,
    kind VARCHAR(16) NOT NULL,
    purpose VARCHAR(16) NOT NULL,
    url VARCHAR(2048),
    interval_seconds INTEGER DEFAULT 60 NOT NULL,
    timeout_ms INTEGER DEFAULT 5000 NOT NULL,
    slow_threshold_ms INTEGER DEFAULT 2000 NOT NULL,
    failure_threshold SMALLINT DEFAULT 3 NOT NULL,
    recovery_threshold SMALLINT DEFAULT 2 NOT NULL,
    enabled BOOLEAN DEFAULT true NOT NULL,
    next_run_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT pk_checks PRIMARY KEY (id),
    CONSTRAINT fk_checks_service_id_services FOREIGN KEY(service_id) REFERENCES services (id) ON DELETE CASCADE,
    CONSTRAINT ck_checks_kind CHECK (kind IN ('http', 'status_page', 'rss', 'breach')),
    CONSTRAINT ck_checks_purpose CHECK (purpose IN ('primary', 'extra', 'breach')),
    CONSTRAINT ck_checks_url CHECK (url IS NULL OR url LIKE 'https://%'),
    CONSTRAINT ck_checks_interval_seconds CHECK (interval_seconds BETWEEN 30 AND 86400),
    CONSTRAINT ck_checks_timeout_ms CHECK (timeout_ms BETWEEN 100 AND 30000),
    CONSTRAINT ck_checks_slow_threshold_ms CHECK (slow_threshold_ms > 0 AND slow_threshold_ms < timeout_ms),
    CONSTRAINT ck_checks_failure_threshold CHECK (failure_threshold BETWEEN 1 AND 20),
    CONSTRAINT ck_checks_recovery_threshold CHECK (recovery_threshold BETWEEN 1 AND 20),
    CONSTRAINT ck_checks_breach_purpose CHECK ((kind = 'breach') = (purpose = 'breach')),
    CONSTRAINT ck_checks_breach_url CHECK ((kind = 'breach') = (url IS NULL)),
    CONSTRAINT uq_checks_target UNIQUE NULLS NOT DISTINCT (service_id, kind, url)
);

CREATE UNIQUE INDEX uq_checks_one_primary ON checks (service_id) WHERE purpose = 'primary';

CREATE INDEX ix_checks_due ON checks (next_run_at) WHERE enabled;

CREATE TABLE check_states (
    check_id UUID NOT NULL,
    consecutive_failures INTEGER DEFAULT 0 NOT NULL,
    consecutive_successes INTEGER DEFAULT 0 NOT NULL,
    last_result VARCHAR(8),
    last_slot_at TIMESTAMP WITH TIME ZONE,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT pk_check_states PRIMARY KEY (check_id),
    CONSTRAINT fk_check_states_check_id_checks FOREIGN KEY(check_id) REFERENCES checks (id) ON DELETE CASCADE,
    CONSTRAINT ck_check_states_consecutive_failures CHECK (consecutive_failures >= 0),
    CONSTRAINT ck_check_states_consecutive_successes CHECK (consecutive_successes >= 0),
    CONSTRAINT ck_check_states_last_result CHECK (last_result IN ('success', 'slow', 'failure', 'unknown')),
    CONSTRAINT ck_check_states_one_streak CHECK (consecutive_failures = 0 OR consecutive_successes = 0)
);

CREATE TABLE check_attempts (
    id BIGINT GENERATED ALWAYS AS IDENTITY,
    check_id UUID NOT NULL,
    slot_at TIMESTAMP WITH TIME ZONE NOT NULL,
    result VARCHAR(8) NOT NULL,
    http_status SMALLINT,
    latency_ms INTEGER,
    vendor_indicator VARCHAR(16),
    error VARCHAR(500),
    detail JSONB DEFAULT '{}'::jsonb NOT NULL,
    started_at TIMESTAMP WITH TIME ZONE NOT NULL,
    finished_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_check_attempts PRIMARY KEY (id),
    CONSTRAINT fk_check_attempts_check_id_checks FOREIGN KEY(check_id) REFERENCES checks (id) ON DELETE CASCADE,
    CONSTRAINT uq_check_attempts_slot UNIQUE (check_id, slot_at),
    CONSTRAINT ck_check_attempts_result CHECK (result IN ('success', 'slow', 'failure', 'unknown')),
    CONSTRAINT ck_check_attempts_http_status CHECK (http_status BETWEEN 100 AND 599),
    CONSTRAINT ck_check_attempts_latency_ms CHECK (latency_ms >= 0),
    CONSTRAINT ck_check_attempts_vendor_indicator CHECK (vendor_indicator IN ('none', 'minor', 'major', 'critical', 'maintenance')),
    CONSTRAINT ck_check_attempts_detail CHECK (jsonb_typeof(detail) = 'object'),
    CONSTRAINT ck_check_attempts_finished_at CHECK (finished_at >= started_at)
);

CREATE TABLE service_cards (
    service_id UUID NOT NULL,
    status VARCHAR(10) DEFAULT 'unknown' NOT NULL,
    status_since TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    last_checked_at TIMESTAMP WITH TIME ZONE,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    CONSTRAINT pk_service_cards PRIMARY KEY (service_id),
    CONSTRAINT fk_service_cards_service_id_services FOREIGN KEY(service_id) REFERENCES services (id) ON DELETE CASCADE,
    CONSTRAINT ck_service_cards_status CHECK (status IN ('unknown', 'up', 'degraded', 'down'))
);

CREATE TABLE incidents (
    id UUID NOT NULL,
    service_id UUID NOT NULL,
    source VARCHAR(16) NOT NULL,
    status VARCHAR(10) NOT NULL,
    title VARCHAR(255) NOT NULL,
    external_id VARCHAR(128),
    vendor_status VARCHAR(32),
    opened_at TIMESTAMP WITH TIME ZONE NOT NULL,
    resolved_at TIMESTAMP WITH TIME ZONE,
    opened_by_attempt_id BIGINT,
    resolved_by_attempt_id BIGINT,
    CONSTRAINT pk_incidents PRIMARY KEY (id),
    CONSTRAINT fk_incidents_service_id_services FOREIGN KEY(service_id) REFERENCES services (id) ON DELETE CASCADE,
    CONSTRAINT fk_incidents_opened_by_attempt_id_check_attempts FOREIGN KEY(opened_by_attempt_id) REFERENCES check_attempts (id) ON DELETE SET NULL,
    CONSTRAINT fk_incidents_resolved_by_attempt_id_check_attempts FOREIGN KEY(resolved_by_attempt_id) REFERENCES check_attempts (id) ON DELETE SET NULL,
    CONSTRAINT ck_incidents_source CHECK (source IN ('detector', 'status_page')),
    CONSTRAINT ck_incidents_status CHECK (status IN ('degraded', 'down')),
    CONSTRAINT ck_incidents_resolved_after_opened CHECK (resolved_at IS NULL OR resolved_at >= opened_at),
    CONSTRAINT ck_incidents_external_id CHECK ((source = 'status_page') = (external_id IS NOT NULL))
);

CREATE UNIQUE INDEX uq_incidents_one_open_detector ON incidents (service_id) WHERE source = 'detector' AND resolved_at IS NULL;

CREATE UNIQUE INDEX uq_incidents_external ON incidents (service_id, external_id) WHERE external_id IS NOT NULL;

CREATE INDEX ix_incidents_service_opened ON incidents (service_id, opened_at DESC);

CREATE TABLE breaches (
    id UUID NOT NULL,
    service_id UUID NOT NULL,
    source VARCHAR(16) NOT NULL,
    external_name VARCHAR(128) NOT NULL,
    title VARCHAR(255) NOT NULL,
    severity VARCHAR(10) NOT NULL,
    breach_date DATE,
    published_at TIMESTAMP WITH TIME ZONE NOT NULL,
    detected_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    pwn_count BIGINT,
    data_classes JSONB DEFAULT '[]'::jsonb NOT NULL,
    CONSTRAINT pk_breaches PRIMARY KEY (id),
    CONSTRAINT fk_breaches_service_id_services FOREIGN KEY(service_id) REFERENCES services (id) ON DELETE CASCADE,
    CONSTRAINT uq_breaches_external UNIQUE (service_id, source, external_name),
    CONSTRAINT ck_breaches_source CHECK (source IN ('hibp')),
    CONSTRAINT ck_breaches_severity CHECK (severity IN ('low', 'medium', 'high', 'critical')),
    CONSTRAINT ck_breaches_pwn_count CHECK (pwn_count >= 0),
    CONSTRAINT ck_breaches_data_classes CHECK (jsonb_typeof(data_classes) = 'array')
);

CREATE INDEX ix_breaches_service_published ON breaches (service_id, published_at DESC);

CREATE TABLE outbox_events (
    id BIGINT GENERATED ALWAYS AS IDENTITY,
    service_id UUID NOT NULL,
    event_type VARCHAR(64) NOT NULL,
    payload JSONB DEFAULT '{}'::jsonb NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    published_at TIMESTAMP WITH TIME ZONE,
    CONSTRAINT pk_outbox_events PRIMARY KEY (id),
    CONSTRAINT fk_outbox_events_service_id_services FOREIGN KEY(service_id) REFERENCES services (id) ON DELETE CASCADE,
    CONSTRAINT ck_outbox_events_event_type CHECK (event_type ~ '^[a-z_]+(\.[a-z_]+)+$'),
    CONSTRAINT ck_outbox_events_payload CHECK (jsonb_typeof(payload) = 'object')
);

CREATE INDEX ix_outbox_events_unpublished ON outbox_events (id) WHERE published_at IS NULL;

CREATE VIEW service_overview AS
SELECT
    services.id AS service_id,
    services.slug,
    services.name,
    services.company_name,
    services.domain,
    COALESCE(service_cards.status, 'unknown') AS status,
    service_cards.status_since,
    service_cards.last_checked_at,
    COALESCE(breach_totals.breach_count, 0) AS breach_count,
    COALESCE(breach_totals.major_breach_count, 0) AS major_breach_count,
    breach_totals.latest_breach_published_at
FROM services
LEFT JOIN service_cards ON service_cards.service_id = services.id
LEFT JOIN (
    SELECT
        breaches.service_id,
        COUNT(*) AS breach_count,
        COUNT(*) FILTER (
            WHERE breaches.severity IN ('high', 'critical')
        ) AS major_breach_count,
        MAX(breaches.published_at) AS latest_breach_published_at
    FROM breaches
    GROUP BY breaches.service_id
) AS breach_totals ON breach_totals.service_id = services.id;
