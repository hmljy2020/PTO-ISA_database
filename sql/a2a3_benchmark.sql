/**
Copyright (c) 2025 Huawei Technologies Co., Ltd.
This program is free software, you can redistribute it and/or modify it under the terms and conditions of
CANN Open Software License Agreement Version 2.0 (the "License").
Please refer to the License for details. You may not use this file except in compliance with the License.
THIS SOFTWARE IS PROVIDED ON AN "AS IS" BASIS, WITHOUT WARRANTIES OF ANY KIND, EITHER EXPRESS OR IMPLIED,
INCLUDING BUT NOT LIMITED TO NON-INFRINGEMENT, MERCHANTABILITY, OR FITNESS FOR A PARTICULAR PURPOSE.
See LICENSE in the root of the software repository for the full text of the License.
*/

CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE catalog_snapshot (
    catalog_snapshot_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    catalog_sha256 TEXT NOT NULL UNIQUE CHECK (catalog_sha256 ~ '^[0-9a-f]{64}$'),
    catalog_json JSONB NOT NULL CHECK (jsonb_typeof(catalog_json) = 'object'),
    imported_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE type_definition (
    type_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    catalog_sha256 TEXT NOT NULL REFERENCES catalog_snapshot(catalog_sha256),
    namespace TEXT NOT NULL DEFAULT '',
    name TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('primitive', 'struct', 'alias', 'union', 'pointer', 'constant', 'enum')),
    cpp_symbol TEXT,
    constant_value JSONB,
    UNIQUE (catalog_sha256, namespace, name)
);

CREATE TABLE type_definition_ref (
    type_id BIGINT NOT NULL REFERENCES type_definition(type_id),
    ref_index INTEGER NOT NULL CHECK (ref_index >= 0),
    referenced_type_id BIGINT NOT NULL REFERENCES type_definition(type_id),
    PRIMARY KEY (type_id, ref_index)
);

CREATE TABLE type_field (
    field_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    type_id BIGINT NOT NULL REFERENCES type_definition(type_id),
    field_kind TEXT NOT NULL CHECK (field_kind IN ('field', 'fixed')),
    position INTEGER NOT NULL CHECK (position >= 0),
    name TEXT NOT NULL,
    binding TEXT CHECK (binding IN ('template', 'constructor')),
    default_value JSONB,
    fixed_value JSONB,
    when_condition JSONB,
    is_variadic BOOLEAN NOT NULL DEFAULT FALSE,
    UNIQUE (type_id, field_kind, position),
    UNIQUE (type_id, field_kind, name),
    CHECK (
        (field_kind = 'field' AND binding IS NOT NULL AND fixed_value IS NULL)
        OR
        (field_kind = 'fixed' AND binding IS NULL AND default_value IS NULL AND fixed_value IS NOT NULL
            AND when_condition IS NULL AND is_variadic = FALSE)
    )
);

CREATE TABLE type_field_type_ref (
    field_id BIGINT NOT NULL REFERENCES type_field(field_id),
    ref_index INTEGER NOT NULL CHECK (ref_index >= 0),
    referenced_type_id BIGINT REFERENCES type_definition(type_id),
    dependent_ref TEXT,
    PRIMARY KEY (field_id, ref_index),
    CHECK ((referenced_type_id IS NULL) <> (dependent_ref IS NULL))
);

CREATE TABLE enum_value (
    enum_value_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    type_id BIGINT NOT NULL REFERENCES type_definition(type_id),
    position INTEGER NOT NULL CHECK (position >= 0),
    name TEXT NOT NULL,
    cpp_symbol TEXT NOT NULL,
    value BIGINT NOT NULL,
    UNIQUE (type_id, position),
    UNIQUE (type_id, name)
);

CREATE TABLE api (
    api_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    catalog_sha256 TEXT NOT NULL REFERENCES catalog_snapshot(catalog_sha256),
    namespace TEXT NOT NULL DEFAULT '',
    name TEXT NOT NULL,
    UNIQUE (catalog_sha256, namespace, name),
    UNIQUE (api_id, catalog_sha256)
);

CREATE TABLE api_overload (
    overload_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    api_id BIGINT NOT NULL,
    catalog_sha256 TEXT NOT NULL REFERENCES catalog_snapshot(catalog_sha256),
    overload_index INTEGER NOT NULL CHECK (overload_index >= 0),
    signature_id TEXT NOT NULL CHECK (signature_id ~ '^sha256:[0-9a-f]{64}$'),
    signature_json JSONB NOT NULL CHECK (jsonb_typeof(signature_json) = 'object'),
    call_template_arguments JSONB NOT NULL DEFAULT '[]'::JSONB
        CHECK (jsonb_typeof(call_template_arguments) = 'array'),
    FOREIGN KEY (api_id, catalog_sha256) REFERENCES api(api_id, catalog_sha256),
    UNIQUE (overload_id, catalog_sha256),
    UNIQUE (api_id, overload_index),
    UNIQUE (api_id, signature_id)
);

CREATE TABLE api_parameter (
    parameter_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    overload_id BIGINT NOT NULL REFERENCES api_overload(overload_id),
    parameter_kind TEXT NOT NULL CHECK (parameter_kind IN ('template', 'runtime')),
    position INTEGER NOT NULL CHECK (position >= 0),
    name TEXT NOT NULL,
    default_value JSONB,
    is_variadic BOOLEAN NOT NULL DEFAULT FALSE,
    UNIQUE (overload_id, parameter_kind, position),
    UNIQUE (overload_id, parameter_kind, name)
);

CREATE TABLE api_parameter_type_ref (
    parameter_id BIGINT NOT NULL REFERENCES api_parameter(parameter_id),
    ref_index INTEGER NOT NULL CHECK (ref_index >= 0),
    referenced_type_id BIGINT REFERENCES type_definition(type_id),
    dependent_ref TEXT,
    PRIMARY KEY (parameter_id, ref_index),
    CHECK ((referenced_type_id IS NULL) <> (dependent_ref IS NULL))
);

CREATE TABLE soc (
    soc_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name TEXT NOT NULL UNIQUE CHECK (name <> '')
);

CREATE TABLE input_case (
    input_case_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    catalog_sha256 TEXT NOT NULL REFERENCES catalog_snapshot(catalog_sha256),
    overload_id BIGINT NOT NULL,
    case_id TEXT NOT NULL CHECK (case_id ~ '^[0-9a-f]{64}$'),
    case_format INTEGER NOT NULL CHECK (case_format IN (1, 2)),
    input_values JSONB NOT NULL,
    normalized_input JSONB NOT NULL CHECK (jsonb_typeof(normalized_input) = 'object'),
    source_file TEXT,
    source_case_index INTEGER CHECK (source_case_index IS NULL OR source_case_index >= 0),
    input_hash BYTEA GENERATED ALWAYS AS (digest(normalized_input::TEXT, 'sha256')) STORED,
    FOREIGN KEY (overload_id, catalog_sha256) REFERENCES api_overload(overload_id, catalog_sha256),
    UNIQUE (input_case_id, catalog_sha256),
    UNIQUE (catalog_sha256, case_id),
    UNIQUE (catalog_sha256, overload_id, input_hash)
);

CREATE TABLE benchmark_session (
    benchmark_session_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    soc_id BIGINT NOT NULL REFERENCES soc(soc_id),
    pto_revision TEXT NOT NULL,
    pto_dirty BOOLEAN NOT NULL,
    source_state_sha256 TEXT NOT NULL CHECK (source_state_sha256 ~ '^[0-9a-f]{64}$'),
    catalog_sha256 TEXT NOT NULL REFERENCES catalog_snapshot(catalog_sha256),
    case_set_sha256 TEXT NOT NULL CHECK (case_set_sha256 ~ '^[0-9a-f]{64}$'),
    generator_sha256 TEXT NOT NULL CHECK (generator_sha256 ~ '^[0-9a-f]{64}$'),
    importer_sha256 TEXT NOT NULL CHECK (importer_sha256 ~ '^[0-9a-f]{64}$'),
    generator_version INTEGER NOT NULL CHECK (generator_version > 0),
    run_mode TEXT NOT NULL CHECK (run_mode IN ('sim', 'npu', 'unknown')),
    device_id INTEGER NOT NULL CHECK (device_id >= 0),
    cann_version TEXT NOT NULL,
    compiler_version TEXT NOT NULL,
    driver_version TEXT NOT NULL,
    warmup_count INTEGER NOT NULL CHECK (warmup_count >= 0),
    sample_count INTEGER NOT NULL CHECK (sample_count > 0),
    sys_cnt_hz NUMERIC CHECK (sys_cnt_hz IS NULL OR sys_cnt_hz > 0),
    environment JSONB NOT NULL DEFAULT '{}'::JSONB CHECK (jsonb_typeof(environment) = 'object'),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (benchmark_session_id, catalog_sha256)
);

CREATE TABLE benchmark_sample (
    benchmark_sample_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    benchmark_session_id BIGINT NOT NULL,
    input_case_id BIGINT NOT NULL,
    catalog_sha256 TEXT NOT NULL REFERENCES catalog_snapshot(catalog_sha256),
    sample_index INTEGER NOT NULL CHECK (sample_index >= 0),
    sys_cnt_ticks BIGINT NOT NULL CHECK (sys_cnt_ticks >= 0),
    time_ns NUMERIC CHECK (time_ns IS NULL OR time_ns >= 0),
    FOREIGN KEY (benchmark_session_id, catalog_sha256)
        REFERENCES benchmark_session(benchmark_session_id, catalog_sha256),
    FOREIGN KEY (input_case_id, catalog_sha256) REFERENCES input_case(input_case_id, catalog_sha256),
    UNIQUE (benchmark_session_id, input_case_id, sample_index)
);

CREATE VIEW benchmark_summary AS
SELECT
    CASE WHEN api.namespace = '' THEN api.name ELSE api.namespace || '::' || api.name END AS api,
    api_overload.overload_index,
    input_case.input_case_id,
    benchmark_session.benchmark_session_id,
    soc.name AS soc,
    benchmark_session.pto_revision,
    benchmark_session.cann_version,
    benchmark_session.compiler_version,
    benchmark_session.driver_version,
    benchmark_session.run_mode,
    COUNT(*) AS samples,
    MIN(benchmark_sample.sys_cnt_ticks) AS min_ticks,
    ROUND(AVG(benchmark_sample.sys_cnt_ticks), 2) AS avg_ticks,
    MAX(benchmark_sample.sys_cnt_ticks) AS max_ticks,
    MIN(benchmark_sample.time_ns) AS min_ns,
    ROUND(AVG(benchmark_sample.time_ns), 2) AS avg_ns,
    MAX(benchmark_sample.time_ns) AS max_ns
FROM benchmark_sample
JOIN input_case USING (input_case_id)
JOIN benchmark_session USING (benchmark_session_id)
JOIN api_overload USING (overload_id)
JOIN api USING (api_id)
JOIN soc USING (soc_id)
GROUP BY
    api.namespace,
    api.name,
    api_overload.overload_index,
    input_case.input_case_id,
    benchmark_session.benchmark_session_id,
    soc.name;

CREATE INDEX benchmark_sample_session_input_idx ON benchmark_sample (benchmark_session_id, input_case_id);

INSERT INTO soc (name)
VALUES ('910B1'), ('910B2'), ('910B3'), ('910C')
ON CONFLICT (name) DO NOTHING;
