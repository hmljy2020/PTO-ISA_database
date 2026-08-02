#!/usr/bin/env bash
# Copyright (c) 2025 Huawei Technologies Co., Ltd.
# This program is free software, you can redistribute it and/or modify it under the terms and conditions of
# CANN Open Software License Agreement Version 2.0 (the "License").
# Please refer to the License for details. You may not use this file except in compliance with the License.
# THIS SOFTWARE IS PROVIDED ON AN "AS IS" BASIS, WITHOUT WARRANTIES OF ANY KIND, EITHER EXPRESS OR IMPLIED,
# INCLUDING BUT NOT LIMITED TO NON-INFRINGEMENT, MERCHANTABILITY, OR FITNESS FOR A PARTICULAR PURPOSE.
# See LICENSE in the root of the software repository for the full text of the License.

set -euo pipefail

test_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
project_dir=$(cd -- "$test_dir/.." && pwd)
pg_bindir=${PG_BINDIR:-$(pg_config --bindir)}
smoke_root="$project_dir/.work/smoke"
pg_data="$smoke_root/pgdata"
pg_socket="$smoke_root/socket"
pg_log="$smoke_root/postgresql.log"
pg_port=${PTO_SMOKE_PGPORT:-55432}
database=pto_isa_smoke

mkdir -p "$smoke_root" "$pg_socket"
if [[ ! -s "$pg_data/PG_VERSION" ]]; then
    "$pg_bindir/initdb" --auth=trust --encoding=UTF8 --no-locale --pgdata="$pg_data"
fi

stop_server() {
    "$pg_bindir/pg_ctl" --pgdata="$pg_data" --mode=fast stop >/dev/null 2>&1 || true
}
trap stop_server EXIT

"$pg_bindir/pg_ctl" --pgdata="$pg_data" --log="$pg_log" \
    --options="-h '' -k '$pg_socket' -p $pg_port" --wait start

connection=(--host="$pg_socket" --port="$pg_port" --username="$(id -un)")
"$pg_bindir/dropdb" "${connection[@]}" --if-exists "$database"
"$pg_bindir/createdb" "${connection[@]}" "$database"
"$pg_bindir/psql" "${connection[@]}" --quiet --dbname="$database" --set=ON_ERROR_STOP=1 \
    --file="$project_dir/sql/a2a3_benchmark.sql"

python3 "$project_dir/commands/import_database.py" \
    --database="postgresql://$(id -un)@/$database?host=$pg_socket&port=$pg_port" \
    --schema="$project_dir/catalogs/a2a3_api_catalog.json" \
    --cases="$project_dir/cases" \
    --psql="$pg_bindir/psql"

python3 - "$project_dir/catalogs/a2a3_api_catalog.json" "$smoke_root/catalog_v2.json" <<'PY'
import json
import sys
from pathlib import Path

catalog = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
catalog["smoke_snapshot_revision"] = 2
Path(sys.argv[2]).write_text(json.dumps(catalog), encoding="utf-8")
PY

python3 "$project_dir/commands/import_database.py" \
    --database="postgresql://$(id -un)@/$database?host=$pg_socket&port=$pg_port" \
    --schema="$smoke_root/catalog_v2.json" \
    --cases="$project_dir/cases" \
    --psql="$pg_bindir/psql"

python3 "$project_dir/commands/generate_benchmark.py" \
    --schema="$project_dir/catalogs/a2a3_api_catalog.json" \
    --cases="$project_dir/cases" \
    --output="$smoke_root/generated"

python3 - "$smoke_root/generated/manifest.json" "$smoke_root/results.jsonl" <<'PY'
import json
import sys
from pathlib import Path

manifest = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
case = manifest["kernels"][0]["cases"][0]
records = [
    {
        "record_type": "session",
        "format_version": 1,
        "soc": "910B3",
        "run_mode": "sim",
        "device_id": 0,
        "pto_revision": manifest["pto_revision"],
        "pto_dirty": manifest["pto_dirty"],
        "source_state_sha256": manifest["source_state_sha256"],
        "catalog_sha256": manifest["catalog_sha256"],
        "case_set_sha256": manifest["case_set_sha256"],
        "generator_sha256": manifest["generator_sha256"],
        "generator_version": manifest["generator_version"],
        "cann_version": "smoke",
        "compiler_version": "smoke",
        "driver_version": "smoke",
        "warmup_count": manifest["warmup_count"],
        "sample_count": manifest["sample_count"],
        "sys_cnt_hz": 1000000000,
    },
    {
        "record_type": "sample",
        "case_id": case["case_id"],
        "case_name": case["case_name"],
        "signature_id": case["signature_id"],
        "api": case["api"],
        "sample_index": 0,
        "sys_cnt_ticks": 123,
    },
]
Path(sys.argv[2]).write_text("".join(json.dumps(item) + "\n" for item in records), encoding="utf-8")
PY

python3 "$project_dir/commands/import_database.py" \
    --database="postgresql://$(id -un)@/$database?host=$pg_socket&port=$pg_port" \
    --schema="$project_dir/catalogs/a2a3_api_catalog.json" \
    --results="$smoke_root/results.jsonl" \
    --results-only \
    --psql="$pg_bindir/psql"

"$pg_bindir/psql" "${connection[@]}" --dbname="$database" --set=ON_ERROR_STOP=1 <<'SQL'
DO $$
DECLARE
    actual BIGINT;
BEGIN
    SELECT COUNT(*) INTO actual FROM input_case;
    IF actual <> 4 THEN
        RAISE EXCEPTION 'expected 4 input cases across two catalog snapshots, got %', actual;
    END IF;

    SELECT COUNT(*) INTO actual FROM benchmark_session;
    IF actual <> 1 THEN
        RAISE EXCEPTION 'expected one benchmark session, got %', actual;
    END IF;

    SELECT COUNT(*) INTO actual FROM benchmark_sample;
    IF actual <> 1 THEN
        RAISE EXCEPTION 'expected one benchmark sample, got %', actual;
    END IF;

    SELECT COUNT(*) INTO actual FROM benchmark_sample WHERE sys_cnt_ticks = 123 AND time_ns = 123;
    IF actual <> 1 THEN
        RAISE EXCEPTION 'expected ticks and ns conversion to preserve 123 at 1GHz';
    END IF;

    SELECT COUNT(*) INTO actual
    FROM api_overload
    JOIN api USING (api_id)
    WHERE api.namespace = 'pto' AND api.name = 'TGATHER' AND call_template_arguments <> '[]'::JSONB;
    IF actual <> 4 THEN
        RAISE EXCEPTION 'expected TGATHER metadata in both catalog snapshots, got %', actual;
    END IF;

    SELECT COUNT(*) INTO actual FROM catalog_snapshot;
    IF actual <> 2 THEN
        RAISE EXCEPTION 'expected two catalog snapshots, got %', actual;
    END IF;
END
$$;

SELECT 'api' AS relation, COUNT(*) AS rows FROM api
UNION ALL SELECT 'api_overload', COUNT(*) FROM api_overload
UNION ALL SELECT 'benchmark_sample', COUNT(*) FROM benchmark_sample
UNION ALL SELECT 'benchmark_session', COUNT(*) FROM benchmark_session
UNION ALL SELECT 'catalog_snapshot', COUNT(*) FROM catalog_snapshot
UNION ALL SELECT 'input_case', COUNT(*) FROM input_case
ORDER BY relation;
SQL

printf 'Smoke database built successfully at %s (database: %s).\n' "$pg_data" "$database"
