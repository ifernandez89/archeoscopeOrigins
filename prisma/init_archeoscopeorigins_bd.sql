-- ============================================================================
-- ArcheoScope Origins - Idempotent PostgreSQL Initialization Script
-- Target Database: archeoscopeorigins_bd
--
-- Creates all backend operational tables, views, indexes, and reference anchor
-- sites alongside the Prisma models (archaeological_sites, detection_history,
-- calibration_data, etc.).
-- ============================================================================

CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- ----------------------------------------------------------------------------
-- 1. Encrypted API credentials store (backend/credentials_manager.py)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS api_credentials (
    id SERIAL PRIMARY KEY,
    service_name VARCHAR(100) NOT NULL,
    credential_key VARCHAR(100) NOT NULL,
    credential_value_encrypted TEXT NOT NULL,
    description TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(service_name, credential_key)
);

CREATE INDEX IF NOT EXISTS idx_service_key
    ON api_credentials(service_name, credential_key);

-- ----------------------------------------------------------------------------
-- 2. Known archaeological anchor sites (backend/contextual_validator.py)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS known_archaeological_sites (
    id SERIAL PRIMARY KEY,
    name VARCHAR(255) NOT NULL UNIQUE,
    site_type VARCHAR(50),
    environment VARCHAR(50),
    terrain VARCHAR(50),
    lat DOUBLE PRECISION NOT NULL,
    lon DOUBLE PRECISION NOT NULL,
    confidence_level VARCHAR(20),
    has_documented_cavities BOOLEAN DEFAULT FALSE,
    notes TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT chk_confidence CHECK (confidence_level IN ('HIGH', 'MEDIUM', 'LOW')),
    CONSTRAINT chk_lat CHECK (lat BETWEEN -90 AND 90),
    CONSTRAINT chk_lon CHECK (lon BETWEEN -180 AND 180)
);

CREATE INDEX IF NOT EXISTS idx_known_sites_coords ON known_archaeological_sites (lat, lon);
CREATE INDEX IF NOT EXISTS idx_known_sites_env ON known_archaeological_sites (environment);
CREATE INDEX IF NOT EXISTS idx_known_sites_type ON known_archaeological_sites (site_type);
CREATE INDEX IF NOT EXISTS idx_known_sites_confidence ON known_archaeological_sites (confidence_level);

INSERT INTO known_archaeological_sites
    (name, site_type, environment, terrain, lat, lon, confidence_level, has_documented_cavities, notes)
VALUES
    ('Giza Pyramids', 'ceremonial', 'arid', 'plateau', 29.9792, 31.1342, 'HIGH', true, 'Piramides con camaras internas documentadas'),
    ('Valley of the Kings', 'tomb', 'arid', 'valley', 25.7402, 32.6014, 'HIGH', true, 'Tumbas excavadas en roca'),
    ('Abu Simbel', 'temple', 'arid', 'desert', 22.3372, 31.6258, 'HIGH', true, 'Templos excavados en roca'),
    ('Karnak', 'temple', 'arid', 'plateau', 25.7188, 32.6573, 'HIGH', false, 'Complejo de templos superficiales'),
    ('Petra', 'city', 'arid', 'plateau', 30.3285, 35.4444, 'HIGH', true, 'Ciudad excavada en roca con tumbas'),
    ('Jerash', 'city', 'semi_arid', 'plateau', 32.2719, 35.8906, 'HIGH', false, 'Ciudad romana superficial'),
    ('Palmyra', 'city', 'arid', 'desert', 34.5561, 38.2692, 'HIGH', false, 'Ciudad oasis en desierto'),
    ('Babylon', 'city', 'semi_arid', 'valley', 32.5355, 44.4275, 'HIGH', false, 'Ciudad mesopotamica'),
    ('Nazca Lines', 'ceremonial', 'arid', 'desert', -14.7390, -75.1300, 'HIGH', false, 'Geoglifos en desierto'),
    ('Caral', 'city', 'arid', 'valley', -10.8939, -77.5208, 'HIGH', false, 'Ciudad pre-ceramica'),
    ('Machu Picchu', 'city', 'mountain', 'mountain', -13.1631, -72.5450, 'HIGH', false, 'Ciudadela inca'),
    ('Teotihuacan', 'city', 'semi_arid', 'plateau', 19.6925, -98.8438, 'HIGH', true, 'Piramides con tuneles'),
    ('Chichen Itza', 'city', 'semi_arid', 'plateau', 20.6843, -88.5678, 'HIGH', true, 'Piramides con cenotes'),
    ('Palenque', 'city', 'forest', 'mountain', 17.4839, -92.0458, 'HIGH', true, 'Templos con criptas'),
    ('Delphi', 'ceremonial', 'mountain', 'mountain', 38.4824, 22.5010, 'HIGH', false, 'Santuario en montana'),
    ('Ephesus', 'city', 'coastal', 'coastal', 37.9395, 27.3408, 'HIGH', false, 'Ciudad costera'),
    ('Gobekli Tepe', 'ceremonial', 'semi_arid', 'plateau', 37.2233, 38.9225, 'HIGH', false, 'Templo neolitico'),
    ('Angkor Wat', 'temple', 'forest', 'plateau', 13.4125, 103.8670, 'HIGH', false, 'Complejo de templos')
ON CONFLICT (name) DO NOTHING;

-- ----------------------------------------------------------------------------
-- 3. Archaeological candidates (backend/database.py)
-- ----------------------------------------------------------------------------
DO $$ BEGIN
    CREATE TYPE candidate_status AS ENUM (
        'pending', 'analyzing', 'analyzed', 'field_validated', 'rejected', 'archived'
    );
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

DO $$ BEGIN
    CREATE TYPE recommended_action AS ENUM (
        'field_validation', 'detailed_analysis', 'monitor', 'discard'
    );
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

CREATE TABLE IF NOT EXISTS archaeological_candidates (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    candidate_id VARCHAR(50) UNIQUE NOT NULL,
    zone_id VARCHAR(50) NOT NULL,
    center_lat DOUBLE PRECISION NOT NULL,
    center_lon DOUBLE PRECISION NOT NULL,
    area_km2 DOUBLE PRECISION NOT NULL,
    multi_instrumental_score DOUBLE PRECISION NOT NULL,
    convergence_count INTEGER NOT NULL,
    convergence_ratio DOUBLE PRECISION NOT NULL,
    recommended_action recommended_action NOT NULL,
    status candidate_status DEFAULT 'pending',
    temporal_persistence BOOLEAN DEFAULT false,
    temporal_years INTEGER DEFAULT 0,
    signals JSONB NOT NULL,
    strategy VARCHAR(20),
    generation_date TIMESTAMP DEFAULT NOW(),
    region_bounds JSONB,
    analysis_date TIMESTAMP,
    analysis_results JSONB,
    field_validation_date TIMESTAMP,
    field_validation_results JSONB,
    notes TEXT,
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_candidates_lat_lon ON archaeological_candidates (center_lat, center_lon);
CREATE INDEX IF NOT EXISTS idx_candidates_score ON archaeological_candidates (multi_instrumental_score DESC);
CREATE INDEX IF NOT EXISTS idx_candidates_status ON archaeological_candidates (status);
CREATE INDEX IF NOT EXISTS idx_candidates_action ON archaeological_candidates (recommended_action);
CREATE INDEX IF NOT EXISTS idx_candidates_signals ON archaeological_candidates USING GIN (signals);

CREATE OR REPLACE FUNCTION update_candidates_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trigger_update_candidates_updated_at ON archaeological_candidates;
CREATE TRIGGER trigger_update_candidates_updated_at
    BEFORE UPDATE ON archaeological_candidates
    FOR EACH ROW
    EXECUTE FUNCTION update_candidates_updated_at();

CREATE OR REPLACE VIEW priority_candidates AS
SELECT
    id, candidate_id, zone_id, center_lat, center_lon, area_km2,
    multi_instrumental_score, convergence_count, convergence_ratio,
    recommended_action, status, temporal_persistence, temporal_years,
    generation_date,
    (
        SELECT COUNT(*)
        FROM jsonb_each(signals)
        WHERE (value->>'detected')::boolean = true
    ) AS instruments_detected
FROM archaeological_candidates
WHERE status = 'pending'
  AND recommended_action IN ('field_validation', 'detailed_analysis')
ORDER BY multi_instrumental_score DESC, convergence_ratio DESC;

CREATE OR REPLACE VIEW candidates_statistics AS
SELECT
    COUNT(*) AS total_candidates,
    COUNT(*) FILTER (WHERE status = 'pending') AS pending,
    COUNT(*) FILTER (WHERE status = 'analyzing') AS analyzing,
    COUNT(*) FILTER (WHERE status = 'analyzed') AS analyzed,
    COUNT(*) FILTER (WHERE status = 'field_validated') AS field_validated,
    COUNT(*) FILTER (WHERE status = 'rejected') AS rejected,
    COUNT(*) FILTER (WHERE recommended_action = 'field_validation') AS field_validation_priority,
    COUNT(*) FILTER (WHERE recommended_action = 'detailed_analysis') AS detailed_analysis,
    COUNT(*) FILTER (WHERE temporal_persistence = true) AS with_temporal_persistence,
    AVG(multi_instrumental_score) AS avg_score,
    AVG(convergence_ratio) AS avg_convergence,
    AVG(temporal_years) FILTER (WHERE temporal_persistence = true) AS avg_temporal_years
FROM archaeological_candidates;

-- ----------------------------------------------------------------------------
-- 4. TIMT (Territorial Inferential Multi-modal Tomography) tables
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS timt_analyses (
    id SERIAL PRIMARY KEY,
    analysis_id VARCHAR(255) UNIQUE NOT NULL,
    lat_min DECIMAL(10, 6) NOT NULL,
    lat_max DECIMAL(10, 6) NOT NULL,
    lon_min DECIMAL(10, 6) NOT NULL,
    lon_max DECIMAL(10, 6) NOT NULL,
    center_lat DECIMAL(10, 6),
    center_lon DECIMAL(10, 6),
    region_name VARCHAR(500),
    analysis_objective VARCHAR(100),
    analysis_radius_km DECIMAL(10, 2),
    resolution_m DECIMAL(10, 2),
    territorial_coherence_score DECIMAL(5, 4),
    scientific_rigor_score DECIMAL(5, 4),
    analysis_timestamp TIMESTAMP DEFAULT NOW(),
    created_at TIMESTAMP DEFAULT NOW(),
    CONSTRAINT timt_analyses_bounds_check CHECK (lat_min < lat_max AND lon_min < lon_max)
);

CREATE INDEX IF NOT EXISTS idx_timt_analyses_coords ON timt_analyses(center_lat, center_lon);
CREATE INDEX IF NOT EXISTS idx_timt_analyses_timestamp ON timt_analyses(analysis_timestamp DESC);

CREATE TABLE IF NOT EXISTS tcp_profiles (
    id SERIAL PRIMARY KEY,
    timt_analysis_id INTEGER REFERENCES timt_analyses(id) ON DELETE CASCADE,
    tcp_id VARCHAR(255) UNIQUE NOT NULL,
    dominant_lithology VARCHAR(100),
    geological_age VARCHAR(100),
    tectonic_context VARCHAR(200),
    hydrographic_features_count INTEGER DEFAULT 0,
    water_availability VARCHAR(50),
    external_sites_count INTEGER DEFAULT 0,
    nearest_site_distance_km DECIMAL(10, 2),
    human_traces_count INTEGER DEFAULT 0,
    preservation_potential VARCHAR(50),
    historical_biome VARCHAR(100),
    priority_instruments TEXT[],
    recommended_resolution_m DECIMAL(10, 2),
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_tcp_timt_analysis ON tcp_profiles(timt_analysis_id);

CREATE TABLE IF NOT EXISTS territorial_hypotheses (
    id SERIAL PRIMARY KEY,
    tcp_profile_id INTEGER REFERENCES tcp_profiles(id) ON DELETE CASCADE,
    hypothesis_type VARCHAR(100) NOT NULL,
    hypothesis_explanation TEXT,
    plausibility_score DECIMAL(5, 4),
    recommended_instruments TEXT[],
    validation_status VARCHAR(50),
    supporting_evidence_score DECIMAL(5, 4),
    contradicting_evidence_score DECIMAL(5, 4),
    validation_confidence DECIMAL(5, 4),
    validation_explanation TEXT,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_hypotheses_tcp ON territorial_hypotheses(tcp_profile_id);
CREATE INDEX IF NOT EXISTS idx_hypotheses_validation ON territorial_hypotheses(validation_status);

CREATE TABLE IF NOT EXISTS etp_profiles (
    id SERIAL PRIMARY KEY,
    timt_analysis_id INTEGER REFERENCES timt_analyses(id) ON DELETE CASCADE,
    territory_id VARCHAR(255) NOT NULL,
    resolution_m DECIMAL(10, 2),
    ess_superficial DECIMAL(5, 4),
    ess_subsuperficial DECIMAL(5, 4),
    ess_volumetrico DECIMAL(5, 4),
    ess_temporal DECIMAL(5, 4),
    coherencia_3d DECIMAL(5, 4),
    persistencia_temporal DECIMAL(5, 4),
    densidad_arqueologica_m3 DECIMAL(10, 6),
    geological_compatibility_score DECIMAL(5, 4),
    water_availability_score DECIMAL(5, 4),
    external_consistency_score DECIMAL(5, 4),
    confidence_level VARCHAR(50),
    recommended_action VARCHAR(100),
    narrative_explanation TEXT,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_etp_timt_analysis ON etp_profiles(timt_analysis_id);
CREATE INDEX IF NOT EXISTS idx_etp_ess_volumetrico ON etp_profiles(ess_volumetrico DESC);

CREATE TABLE IF NOT EXISTS volumetric_anomalies (
    id SERIAL PRIMARY KEY,
    etp_profile_id INTEGER REFERENCES etp_profiles(id) ON DELETE CASCADE,
    center_x DECIMAL(10, 2),
    center_y DECIMAL(10, 2),
    center_z DECIMAL(10, 2),
    volume_m3 DECIMAL(15, 2),
    depth_min_m DECIMAL(10, 2),
    depth_max_m DECIMAL(10, 2),
    anomaly_type VARCHAR(100),
    archaeological_type VARCHAR(100),
    temporal_range_start INTEGER,
    temporal_range_end INTEGER,
    confidence DECIMAL(5, 4),
    instruments_supporting TEXT[],
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_anomalies_etp ON volumetric_anomalies(etp_profile_id);

CREATE TABLE IF NOT EXISTS transparency_reports (
    id SERIAL PRIMARY KEY,
    timt_analysis_id INTEGER REFERENCES timt_analyses(id) ON DELETE CASCADE,
    analysis_process TEXT[],
    key_decisions TEXT[],
    known_limitations TEXT[],
    system_boundaries TEXT[],
    hypotheses_evaluated INTEGER,
    hypotheses_validated INTEGER,
    hypotheses_rejected INTEGER,
    hypotheses_uncertain INTEGER,
    hypotheses_discarded INTEGER,
    validation_recommendations TEXT[],
    future_work_suggestions TEXT[],
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_transparency_timt ON transparency_reports(timt_analysis_id);

CREATE TABLE IF NOT EXISTS multilevel_communications (
    id SERIAL PRIMARY KEY,
    timt_analysis_id INTEGER REFERENCES timt_analyses(id) ON DELETE CASCADE,
    level1_what_measured TEXT,
    level2_why_measured TEXT,
    level3_what_inferred TEXT,
    level4_what_cannot_affirm TEXT,
    executive_summary TEXT,
    technical_summary TEXT,
    academic_summary TEXT,
    educational_summary TEXT,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_communications_timt ON multilevel_communications(timt_analysis_id);

CREATE OR REPLACE VIEW timt_analyses_complete AS
SELECT
    ta.id, ta.analysis_id, ta.region_name, ta.center_lat, ta.center_lon,
    ta.territorial_coherence_score, ta.scientific_rigor_score, ta.analysis_timestamp,
    tcp.tcp_id, tcp.dominant_lithology, tcp.preservation_potential, tcp.external_sites_count,
    etp.ess_volumetrico, etp.coherencia_3d, etp.confidence_level, etp.recommended_action,
    COUNT(DISTINCT th.id) AS total_hypotheses,
    COUNT(DISTINCT CASE WHEN th.validation_status = 'validated' THEN th.id END) AS validated_hypotheses,
    COUNT(DISTINCT va.id) AS volumetric_anomalies_count
FROM timt_analyses ta
LEFT JOIN tcp_profiles tcp ON tcp.timt_analysis_id = ta.id
LEFT JOIN etp_profiles etp ON etp.timt_analysis_id = ta.id
LEFT JOIN territorial_hypotheses th ON th.tcp_profile_id = tcp.id
LEFT JOIN volumetric_anomalies va ON va.etp_profile_id = etp.id
GROUP BY ta.id, tcp.id, etp.id;

-- ----------------------------------------------------------------------------
-- 5. Legacy compatibility & raw instrument measurement tables
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS archaeological_candidate_analyses (
    id SERIAL PRIMARY KEY,
    candidate_id VARCHAR(255) NOT NULL,
    candidate_name VARCHAR(500),
    region VARCHAR(500),
    archaeological_probability DOUBLE PRECISION DEFAULT 0.0,
    anomaly_score DOUBLE PRECISION DEFAULT 0.0,
    result_type VARCHAR(100),
    recommended_action VARCHAR(100) DEFAULT 'no_action',
    environment_type VARCHAR(100),
    confidence_level DOUBLE PRECISION DEFAULT 0.0,
    latitude DOUBLE PRECISION,
    longitude DOUBLE PRECISION,
    lat_min DOUBLE PRECISION,
    lat_max DOUBLE PRECISION,
    lon_min DOUBLE PRECISION,
    lon_max DOUBLE PRECISION,
    scientific_explanation TEXT,
    explanation_type VARCHAR(50) DEFAULT 'deterministic',
    analysis_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_analyses_coordinates
    ON archaeological_candidate_analyses(latitude, longitude);
CREATE INDEX IF NOT EXISTS idx_analyses_candidate_id
    ON archaeological_candidate_analyses(candidate_id);

CREATE TABLE IF NOT EXISTS measurements (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    measurement_timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    analysis_id VARCHAR(255),
    latitude DOUBLE PRECISION NOT NULL,
    longitude DOUBLE PRECISION NOT NULL,
    lat_min DOUBLE PRECISION,
    lat_max DOUBLE PRECISION,
    lon_min DOUBLE PRECISION,
    lon_max DOUBLE PRECISION,
    region_name VARCHAR(500),
    instrument_name VARCHAR(150) NOT NULL,
    measurement_type VARCHAR(100) NOT NULL,
    value DOUBLE PRECISION,
    unit VARCHAR(50),
    source VARCHAR(255),
    acquisition_date TIMESTAMP,
    resolution_m INTEGER,
    confidence DOUBLE PRECISION DEFAULT 0.0,
    data_mode VARCHAR(50),
    environment_type VARCHAR(100),
    environment_confidence DOUBLE PRECISION,
    threshold DOUBLE PRECISION,
    exceeds_threshold BOOLEAN,
    anomaly_detected BOOLEAN,
    additional_data JSONB
);

CREATE INDEX IF NOT EXISTS idx_measurements_analysis_id ON measurements(analysis_id);
CREATE INDEX IF NOT EXISTS idx_measurements_instrument ON measurements(instrument_name);
CREATE INDEX IF NOT EXISTS idx_measurements_coords ON measurements(latitude, longitude);

CREATE TABLE IF NOT EXISTS instrument_measurements (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    site_id UUID NOT NULL,
    instrument_name VARCHAR(150) NOT NULL,
    measurement_type VARCHAR(100) NOT NULL,
    value DOUBLE PRECISION,
    unit VARCHAR(50),
    confidence DOUBLE PRECISION DEFAULT 0.0,
    quality_flags JSONB,
    raw_measurements JSONB,
    acquisition_date TIMESTAMP,
    source VARCHAR(255),
    processing_notes TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_inst_meas_site ON instrument_measurements(site_id);
CREATE INDEX IF NOT EXISTS idx_inst_meas_name ON instrument_measurements(instrument_name);

CREATE TABLE IF NOT EXISTS sar_cache (
    id SERIAL PRIMARY KEY,
    region_hash VARCHAR(64) UNIQUE NOT NULL,
    lat_min DOUBLE PRECISION NOT NULL,
    lat_max DOUBLE PRECISION NOT NULL,
    lon_min DOUBLE PRECISION NOT NULL,
    lon_max DOUBLE PRECISION NOT NULL,
    payload JSONB,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    expires_at TIMESTAMP,
    CONSTRAINT sar_cache_region_check CHECK (lat_min < lat_max AND lon_min < lon_max)
);

CREATE INDEX IF NOT EXISTS idx_sar_cache_hash ON sar_cache(region_hash);
CREATE INDEX IF NOT EXISTS idx_sar_cache_region ON sar_cache(lat_min, lat_max, lon_min, lon_max);
CREATE INDEX IF NOT EXISTS idx_sar_cache_expires ON sar_cache(expires_at);
