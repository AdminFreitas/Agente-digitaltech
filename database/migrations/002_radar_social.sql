CREATE TABLE IF NOT EXISTS radar_social_publications (
    id BIGSERIAL PRIMARY KEY,
    radar_update_id BIGINT NOT NULL REFERENCES radar_updates(id) ON DELETE CASCADE,
    platform VARCHAR(20) NOT NULL CHECK (platform IN ('linkedin', 'instagram', 'facebook')),
    status VARCHAR(24) NOT NULL DEFAULT 'reserved' CHECK (status IN ('reserved', 'published', 'temporary_error', 'permanent_error')),
    external_id VARCHAR(255),
    external_url TEXT,
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    attempts SMALLINT NOT NULL DEFAULT 0,
    correlation_id VARCHAR(64) NOT NULL,
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    published_at TIMESTAMPTZ,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (radar_update_id, platform)
);

CREATE INDEX IF NOT EXISTS idx_radar_social_queue
    ON radar_social_publications (platform, status, updated_at);
