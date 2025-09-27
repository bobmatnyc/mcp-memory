-- Migration: Add Multi-Tenant Support to Memory Service
-- Date: 2025-09-19
-- Description: Adds user_id columns to all tables and creates new multi-tenant support tables

-- ============================================
-- Step 1: Create new multi-tenant support tables
-- ============================================

-- Users table for managing user accounts
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    email TEXT UNIQUE NOT NULL,
    name TEXT,
    organization TEXT,
    api_key_hash TEXT UNIQUE,
    oauth_provider TEXT,
    oauth_id TEXT,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    is_active BOOLEAN DEFAULT TRUE,
    tier TEXT DEFAULT 'free',  -- free, pro, enterprise
    metadata JSON
);

-- Create indexes for users table
CREATE INDEX IF NOT EXISTS idx_users_email ON users(email);
CREATE INDEX IF NOT EXISTS idx_users_api_key ON users(api_key_hash);
CREATE INDEX IF NOT EXISTS idx_users_active ON users(is_active);

-- API keys table for multiple keys per user
CREATE TABLE IF NOT EXISTS api_keys (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    key_hash TEXT UNIQUE NOT NULL,
    name TEXT,
    permissions JSON DEFAULT '["read", "write"]',
    rate_limit_per_minute INTEGER DEFAULT 60,
    rate_limit_per_day INTEGER DEFAULT 10000,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    last_used_at DATETIME,
    expires_at DATETIME,
    is_active BOOLEAN DEFAULT TRUE
);

-- Create indexes for API keys table
CREATE INDEX IF NOT EXISTS idx_api_keys_hash ON api_keys(key_hash);
CREATE INDEX IF NOT EXISTS idx_api_keys_user ON api_keys(user_id);
CREATE INDEX IF NOT EXISTS idx_api_keys_active ON api_keys(is_active);

-- Usage tracking table for analytics and billing
CREATE TABLE IF NOT EXISTS usage_metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    endpoint TEXT NOT NULL,
    method TEXT NOT NULL,
    tokens_used INTEGER DEFAULT 0,
    response_time_ms INTEGER,
    status_code INTEGER,
    error_message TEXT,
    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
    metadata JSON
);

-- Create indexes for usage metrics
CREATE INDEX IF NOT EXISTS idx_usage_user_time ON usage_metrics(user_id, timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_usage_user_endpoint ON usage_metrics(user_id, endpoint);
CREATE INDEX IF NOT EXISTS idx_usage_timestamp ON usage_metrics(timestamp);

-- Rate limiting table for distributed rate limiting
CREATE TABLE IF NOT EXISTS rate_limits (
    user_id TEXT NOT NULL,
    window_start DATETIME NOT NULL,
    window_type TEXT NOT NULL CHECK(window_type IN ('minute', 'hour', 'day')),
    request_count INTEGER DEFAULT 0,
    PRIMARY KEY (user_id, window_start, window_type)
);

-- Create indexes for rate limits
CREATE INDEX IF NOT EXISTS idx_rate_limits_user ON rate_limits(user_id);
CREATE INDEX IF NOT EXISTS idx_rate_limits_window ON rate_limits(window_start);

-- ============================================
-- Step 2: Backup existing data (safety measure)
-- ============================================

-- Create backup tables
CREATE TABLE IF NOT EXISTS entities_backup AS SELECT * FROM entities;
CREATE TABLE IF NOT EXISTS memories_backup AS SELECT * FROM memories;
CREATE TABLE IF NOT EXISTS interactions_backup AS SELECT * FROM interactions;
CREATE TABLE IF NOT EXISTS learned_patterns_backup AS SELECT * FROM learned_patterns;

-- ============================================
-- Step 3: Add user_id columns to existing tables
-- ============================================

-- Check if columns exist before adding (SQLite doesn't support IF NOT EXISTS for columns)
-- This requires manual checking or application logic

-- Add user_id to entities table
ALTER TABLE entities ADD COLUMN user_id TEXT;

-- Add user_id to memories table
ALTER TABLE memories ADD COLUMN user_id TEXT;

-- Add user_id to interactions table
ALTER TABLE interactions ADD COLUMN user_id TEXT;

-- Add user_id to learned_patterns table
ALTER TABLE learned_patterns ADD COLUMN user_id TEXT;

-- ============================================
-- Step 4: Create default user for existing data
-- ============================================

-- Insert default user for migration
INSERT OR IGNORE INTO users (id, email, name, tier)
VALUES ('default_user', 'admin@memory-service.local', 'Default User', 'pro');

-- ============================================
-- Step 5: Migrate existing data to default user
-- ============================================

-- Update existing entities with default user_id
UPDATE entities
SET user_id = 'default_user'
WHERE user_id IS NULL;

-- Update existing memories with default user_id
UPDATE memories
SET user_id = 'default_user'
WHERE user_id IS NULL;

-- Update existing interactions with default user_id
UPDATE interactions
SET user_id = 'default_user'
WHERE user_id IS NULL;

-- Update existing learned_patterns with default user_id
UPDATE learned_patterns
SET user_id = 'default_user'
WHERE user_id IS NULL;

-- ============================================
-- Step 6: Make user_id columns NOT NULL
-- ============================================

-- Note: SQLite doesn't support ALTER COLUMN, so we need to recreate tables
-- This is handled in the migration script

-- Create new entities table with user_id NOT NULL
CREATE TABLE IF NOT EXISTS entities_new (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    name TEXT NOT NULL,
    entity_type TEXT DEFAULT 'person',
    person_type TEXT,
    first_name TEXT,
    last_name TEXT,
    company TEXT,
    title TEXT,
    contact_info JSON,
    description TEXT,
    notes TEXT,
    tags JSON,
    metadata JSON,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    active BOOLEAN DEFAULT TRUE,
    UNIQUE(user_id, name)
);

-- Copy data from old entities table
INSERT INTO entities_new SELECT * FROM entities;

-- Drop old table and rename new one
DROP TABLE entities;
ALTER TABLE entities_new RENAME TO entities;

-- Create new memories table with user_id NOT NULL
CREATE TABLE IF NOT EXISTS memories_new (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    entity_id INTEGER,
    memory_type TEXT DEFAULT 'MEMORY',
    description TEXT NOT NULL,
    details TEXT,
    importance REAL DEFAULT 0.5,
    context TEXT,
    tags JSON,
    metadata JSON,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (entity_id) REFERENCES entities(id)
);

-- Copy data from old memories table
INSERT INTO memories_new SELECT * FROM memories;

-- Drop old table and rename new one
DROP TABLE memories;
ALTER TABLE memories_new RENAME TO memories;

-- Create new interactions table with user_id NOT NULL
CREATE TABLE IF NOT EXISTS interactions_new (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    session_id TEXT,
    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
    user_message TEXT,
    assistant_response TEXT,
    context TEXT,
    metadata JSON
);

-- Copy data from old interactions table
INSERT INTO interactions_new SELECT * FROM interactions;

-- Drop old table and rename new one
DROP TABLE interactions;
ALTER TABLE interactions_new RENAME TO interactions;

-- Create new learned_patterns table with user_id NOT NULL
CREATE TABLE IF NOT EXISTS learned_patterns_new (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    pattern TEXT NOT NULL,
    response_template TEXT,
    confidence REAL DEFAULT 0.5,
    usage_count INTEGER DEFAULT 0,
    last_used DATETIME,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    is_active BOOLEAN DEFAULT TRUE
);

-- Copy data from old learned_patterns table
INSERT INTO learned_patterns_new SELECT * FROM learned_patterns;

-- Drop old table and rename new one
DROP TABLE learned_patterns;
ALTER TABLE learned_patterns_new RENAME TO learned_patterns;

-- ============================================
-- Step 7: Create all necessary indexes
-- ============================================

-- Entities table indexes
CREATE INDEX IF NOT EXISTS idx_entities_user_id ON entities(user_id);
CREATE INDEX IF NOT EXISTS idx_entities_user_type ON entities(user_id, entity_type);
CREATE INDEX IF NOT EXISTS idx_entities_user_active ON entities(user_id, active);
CREATE INDEX IF NOT EXISTS idx_entities_user_name ON entities(user_id, name);
CREATE INDEX IF NOT EXISTS idx_entities_user_updated ON entities(user_id, updated_at DESC);

-- Memories table indexes
CREATE INDEX IF NOT EXISTS idx_memories_user_id ON memories(user_id);
CREATE INDEX IF NOT EXISTS idx_memories_user_type ON memories(user_id, memory_type);
CREATE INDEX IF NOT EXISTS idx_memories_user_entity ON memories(user_id, entity_id);
CREATE INDEX IF NOT EXISTS idx_memories_user_created ON memories(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_memories_user_importance ON memories(user_id, importance DESC);

-- Interactions table indexes
CREATE INDEX IF NOT EXISTS idx_interactions_user_id ON interactions(user_id);
CREATE INDEX IF NOT EXISTS idx_interactions_user_created ON interactions(user_id, timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_interactions_user_session ON interactions(user_id, session_id);

-- Learned patterns table indexes
CREATE INDEX IF NOT EXISTS idx_learned_patterns_user_id ON learned_patterns(user_id);
CREATE INDEX IF NOT EXISTS idx_learned_patterns_user_active ON learned_patterns(user_id, is_active);
CREATE INDEX IF NOT EXISTS idx_learned_patterns_user_confidence ON learned_patterns(user_id, confidence DESC);

-- ============================================
-- Step 8: Create triggers for updated_at
-- ============================================

-- Trigger for entities table
CREATE TRIGGER IF NOT EXISTS update_entities_timestamp
AFTER UPDATE ON entities
FOR EACH ROW
BEGIN
    UPDATE entities SET updated_at = CURRENT_TIMESTAMP WHERE id = NEW.id;
END;

-- Trigger for memories table
CREATE TRIGGER IF NOT EXISTS update_memories_timestamp
AFTER UPDATE ON memories
FOR EACH ROW
BEGIN
    UPDATE memories SET updated_at = CURRENT_TIMESTAMP WHERE id = NEW.id;
END;

-- Trigger for users table
CREATE TRIGGER IF NOT EXISTS update_users_timestamp
AFTER UPDATE ON users
FOR EACH ROW
BEGIN
    UPDATE users SET updated_at = CURRENT_TIMESTAMP WHERE id = NEW.id;
END;

-- ============================================
-- Step 9: Insert sample API key for default user
-- ============================================

-- Note: In production, this should be done through the application
-- This is just for initial testing
-- The API key 'sk_test_default123' should be properly hashed

-- ============================================
-- Step 10: Verify migration
-- ============================================

-- Check that all tables have been created/modified correctly
SELECT 'Migration complete!' as status;

-- Show table counts
SELECT 'users' as table_name, COUNT(*) as count FROM users
UNION ALL
SELECT 'entities', COUNT(*) FROM entities
UNION ALL
SELECT 'memories', COUNT(*) FROM memories
UNION ALL
SELECT 'interactions', COUNT(*) FROM interactions
UNION ALL
SELECT 'learned_patterns', COUNT(*) FROM learned_patterns
UNION ALL
SELECT 'api_keys', COUNT(*) FROM api_keys
UNION ALL
SELECT 'usage_metrics', COUNT(*) FROM usage_metrics;

-- ============================================
-- Rollback Script (in case of issues)
-- ============================================

-- To rollback this migration, run:
-- DROP TABLE IF EXISTS users;
-- DROP TABLE IF EXISTS api_keys;
-- DROP TABLE IF EXISTS usage_metrics;
-- DROP TABLE IF EXISTS rate_limits;
-- Then restore from backup tables:
-- CREATE TABLE entities AS SELECT * FROM entities_backup;
-- CREATE TABLE memories AS SELECT * FROM memories_backup;
-- CREATE TABLE interactions AS SELECT * FROM interactions_backup;
-- CREATE TABLE learned_patterns AS SELECT * FROM learned_patterns_backup;