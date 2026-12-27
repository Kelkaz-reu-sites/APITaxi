#!/usr/bin/env python3
"""Apply the reviewed PG17 and Redis images on the existing data volumes.

No migration, restore or volume creation/deletion is performed. An activation
failure returns to the previous engine-identical images on the SAME data volumes.
"""

import argparse
import datetime as dt
import fcntl
import hashlib
import json
import os
import re
import subprocess
import tempfile
import urllib.request
from pathlib import Path

import cutover_postgres

ROOT = Path("/opt/rezo-taxi-core")
BASE = "60923a360ffc29766972e4175588df36b8222c3a"
SOURCE = "sha256:43dd7b5273b3c4b2631de89a4df6202fdddc895746b164b927591d24c2856b27"
CANDIDATE = "sha256:fa555157421b9ac6473862a9972a3fc8ebfb11734b14e696fecbd2dc4bb946c1"
REDIS = "rezo-taxi-core-taxi-redis-1"
REDIS_SOURCE = "sha256:57e4255cc971b1c8d6f8a6ca283ac01bc3ecdd914273ef6bfaede87aaecd6541"
REDIS_CANDIDATE = (
    "sha256:d941dbfe10560bf1307e01c9236109648af11b4b20be2c2a74a7f5ee4d646659"
)
REDIS_VOLUME = "rezo-taxi-core_taxi-redis-data"
VOLUME = "rezo-taxi-core_taxi-postgres-17-data"
DATABASE = "rezo-taxi-core-taxi-postgres-1"
WRITERS = ("taxi-web", "taxi-worker", "taxi-beat")
STATE = Path("/var/backups/rezo-taxi-core/dependency-patch-20261227")
ROLLBACK_TAG = "rollback-20261227"
COMPOSE = [
    "docker",
    "compose",
    "-p",
    "rezo-taxi-core",
    "-f",
    "docker-compose.production.yml",
]
ENGINES = {
    "/usr/lib/postgresql/17/bin/postgres": "08243b402581cded406b3b619921021537a81e74fc99c80a499c468a2e3144c3",
    "/usr/lib/postgresql/17/lib/timescaledb-2.31.0.so": "35c96370b9e4854ff5f64dcd37fe0fbcad8f3f876bc76df32dacfebf744705af",
    "/usr/lib/postgresql/17/lib/postgis-3.so": "f91bf098ab06f8e3016fc42acb0ab2e680241d223ec2b6b93b92188f0852a27f",
}


def command(*args, input=None):
    result = subprocess.run(
        args, input=input, capture_output=True, text=True, check=False, timeout=1200
    )
    if result.returncode:
        # Command output can contain environment/configuration: keep it private.
        raise RuntimeError(f"{args[0]} failed (exit {result.returncode})")
    return result.stdout.strip()


def git(*args):
    return command("git", "-c", f"safe.directory={ROOT}", "-C", str(ROOT), *args)


def validate_ci(run, sha):
    if not (
        run.get("head_sha") == sha
        and run.get("head_branch") == "rezo/internal-service-base"
        and run.get("event") in {"push", "workflow_dispatch", "schedule"}
        and run.get("status") == "completed"
        and run.get("conclusion") == "success"
        and run.get("path") == ".github/workflows/rezo-taxi-core-ci.yml"
    ):
        raise ValueError("A successful full CI run for this exact source is required")


def validate_compose(before, after):
    old_redis = "image: redis:7.4-alpine"
    if (
        before.count(SOURCE) != 1
        or before.count(old_redis) != 1
        or after
        != before.replace(SOURCE, CANDIDATE).replace(
            old_redis, f"image: {REDIS_CANDIDATE}"
        )
    ):
        raise ValueError(
            "Only the reviewed PG17 and Redis image replacements are allowed"
        )


def add_validation_arguments(parser):
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--ci-run", type=int)
    group.add_argument("--manual-validation-proof", type=Path)
    parser.add_argument("--manual-validation-sha256")


def validate_release(sha, ci_run, manual_proof, manual_digest):
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("An exact source SHA is required")
    if manual_proof is None:
        if not ci_run or manual_digest is not None:
            raise ValueError("Supply a complete GitHub or manual validation")
        with urllib.request.urlopen(
            f"https://api.github.com/repos/Kelkaz-reu-sites/APITaxi/actions/runs/{ci_run}",
            timeout=30,
        ) as response:
            validate_ci(json.load(response), sha)
        return
    expected = Path("/var/backups/rezo-taxi-core/manual-validation") / sha
    if (
        ci_run is not None
        or manual_proof != expected / "manual-validation.json"
        or not re.fullmatch(r"[0-9a-f]{64}", manual_digest or "")
    ):
        raise ValueError("The exact operator validation and its digest are required")
    cutover_postgres.verify_manual_validation(manual_proof, manual_digest, sha)


def validate_backup(root, basename, expected_digest, now):
    if not re.fullmatch(r"apitaxi-full-\d{8}T\d{6}Z\.tar\.age", basename):
        raise ValueError("Unexpected encrypted backup name")
    archive = root / basename
    metadata = archive.with_suffix(".age.json")
    if archive.is_symlink() or metadata.is_symlink():
        raise ValueError("Backup symlinks are forbidden")
    proof = json.loads(metadata.read_text())
    created = dt.datetime.strptime(proof["created_at"], "%Y%m%dT%H%M%SZ").replace(
        tzinfo=dt.UTC
    )
    if not (
        proof.get("complete_database") is True
        and proof.get("database_image_id") == SOURCE
        and -300 <= (now - created).total_seconds() <= 3600
        and proof.get("encrypted_sha256") == expected_digest
        and hashlib.sha256(archive.read_bytes()).hexdigest() == expected_digest
    ):
        raise ValueError(
            "A complete, fresh backup matching the PC-verified ciphertext is required"
        )


def inspect_database():
    info = json.loads(
        command(
            "docker",
            "inspect",
            "--format",
            '{"image":{{json .Image}},"mounts":{{json .Mounts}}}',
            DATABASE,
        )
    )
    volumes = [
        m for m in info["mounts"] if m["Destination"] == "/home/postgres/pgdata/data"
    ]
    if (
        len(volumes) != 1
        or volumes[0].get("Type") != "volume"
        or volumes[0].get("Name") != VOLUME
    ):
        raise ValueError("The existing PG17 data volume must be preserved")
    return info["image"]


def inspect_redis(expected):
    info = cutover_postgres.inspect(REDIS)
    mounts = [m for m in info["Mounts"] if m["Destination"] == "/data"]
    if (
        info["Image"] != expected
        or info["State"]["Health"]["Status"] != "healthy"
        or len(mounts) != 1
        or mounts[0].get("Type") != "volume"
        or mounts[0].get("Name") != REDIS_VOLUME
    ):
        raise ValueError("Redis image, health or existing volume mismatch")
    info = redis("INFO", "persistence").splitlines()
    if not {"aof_enabled:1", "aof_last_write_status:ok"}.issubset(info):
        raise ValueError("Redis AOF must be enabled and healthy")


def redis(*args):
    return command("docker", "exec", REDIS, "redis-cli", "-e", "--raw", *args)


def redis_inventory():
    # Bound this one-off check to the small Taxi instance. No keys or values
    # leave Redis. Absolute expirations let us distinguish normal TTL expiry.
    script = """
    if redis.call('DBSIZE') > 10000 then return redis.error_reply('too large') end
    local rows = {}
    for _, key in ipairs(redis.call('KEYS', '*')) do
        local dump
        if redis.call('TYPE', key).ok == 'set' then
            -- Redis can choose a different hash table order after AOF replay.
            -- Sort fixed-width member digests so even binary values are unambiguous.
            if redis.call('SCARD', key) > 10000 then return redis.error_reply('too large') end
            local members = redis.call('SMEMBERS', key)
            for i, member in ipairs(members) do members[i] = redis.sha1hex(member) end
            table.sort(members)
            dump = 'set:'..table.concat(members)
        else
            dump = redis.call('DUMP', key)
        end
        if dump then
            local expiry = redis.call('PEXPIRETIME', key)
            table.insert(rows, redis.sha1hex(key)..':'..redis.sha1hex(dump)..':'..expiry)
        end
    end
    return rows
    """
    rows = {}
    databases = re.findall(r"^db(\d+):", redis("INFO", "keyspace"), re.MULTILINE)
    if not databases:
        raise ValueError("Empty Redis keyspace before or after restart")
    for database in databases:
        output = redis("-n", database, "EVAL_RO", script, "0")
        for row in output.splitlines():
            if not re.fullmatch(r"[a-f0-9]{40}:[a-f0-9]{40}:(-1|\d+)", row):
                raise ValueError("Invalid Redis fingerprint")
            key, value, expires = row.split(":")
            rows[(database, key)] = (value, int(expires))
    if not rows:
        raise ValueError("No Redis fingerprints")
    return rows


def verify_redis_inventory(before, after, now_ms):
    def live(rows):
        return {k: v for k, v in rows.items() if v[1] == -1 or v[1] > now_ms}

    if live(before) != live(after):
        raise ValueError("Redis data changed beyond expected key expiration")


def check_idle():
    count = command(
        "docker",
        "exec",
        "-u",
        "postgres",
        DATABASE,
        "psql",
        "-XAtw",
        "-v",
        "ON_ERROR_STOP=1",
        "-U",
        "apitaxi",
        "-d",
        "apitaxi",
        "-c",
        "SELECT count(*) FROM hail WHERE status IS NULL OR status NOT IN "
        "('failure','declined_by_taxi','incident_taxi','timeout_taxi',"
        "'declined_by_customer','incident_customer','timeout_customer',"
        "'timeout_accepted_by_customer','finished')",
    )
    if count != "0":
        raise ValueError("Wait for active taxi requests to finish")


def scan_image(image):
    command(
        "trivy",
        "image",
        "--quiet",
        "--timeout",
        "10m",
        "--scanners",
        "vuln",
        "--severity",
        "HIGH,CRITICAL",
        "--ignorefile",
        "/dev/null",
        "--config",
        "/dev/null",
        "--exit-code",
        "10",
        image,
    )


def data_fingerprint():
    evidence = command(
        "docker",
        "exec",
        "-i",
        "-u",
        "postgres",
        DATABASE,
        "psql",
        "-XqAt",
        "-v",
        "ON_ERROR_STOP=1",
        "-U",
        "apitaxi",
        "-d",
        "apitaxi",
        input=(ROOT / "deploy/maintenance/database_evidence.sql").read_text(),
    )
    tables = sorted(row for row in evidence.splitlines() if row.startswith("TABLE|"))
    if not tables:
        raise ValueError("No application tables were verified")
    return hashlib.sha256(("\n".join(tables) + "\n").encode()).hexdigest()


def patch(sha, ci_run, backup, digest, manual_proof, manual_digest):
    if not re.fullmatch(r"[0-9a-f]{40}", sha) or not re.fullmatch(
        r"[0-9a-f]{64}", digest
    ):
        raise ValueError("Exact source and backup SHA-256 are required")
    os.chdir(ROOT)
    # The existing deploy lock is owned by debian. Open without O_CREAT so
    # Linux protected_regular does not reject root's access in sticky /tmp.
    with Path("/tmp/rezo-production-deploy.lock").open("r") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if git("diff", "--name-only", "HEAD"):
            raise ValueError("Tracked production changes require review")
        git("fetch", "origin", "rezo/internal-service-base")
        if git("rev-parse", "origin/rezo/internal-service-base") != sha:
            raise ValueError("The reviewed source is no longer the current branch head")
        git("merge-base", "--is-ancestor", "HEAD", sha)
        validate_release(sha, ci_run, manual_proof, manual_digest)
        if Path(__file__).read_text().strip() != git(
            "show", f"{sha}:deploy/maintenance/patch_pg17_os.py"
        ):
            raise ValueError("The installer differs from the reviewed source")
        for path in git("diff", "--name-only", BASE, sha).splitlines():
            if not (
                path.endswith(".md")
                or path
                in {
                    "docker-compose.production.yml",
                    "deploy/maintenance/Dockerfile.pg17-ca",
                    "deploy/maintenance/Dockerfile.redis-os",
                    "deploy/maintenance/cutover_postgres.py",
                    "deploy/maintenance/operator_migration_proof.py",
                    "deploy/maintenance/test_cutover_guards.py",
                    "deploy/maintenance/test_operator_migration_proof.py",
                    "deploy/maintenance/patch_pg17_os.py",
                    "deploy/maintenance/test_patch_pg17_os.py",
                }
            ):
                raise ValueError("Unrelated source changes require a normal deployment")
        validate_compose(
            git("show", f"{BASE}:docker-compose.production.yml"),
            git("show", f"{sha}:docker-compose.production.yml"),
        )
        validate_backup(
            Path("/var/backups/rezo-taxi-core/full"),
            backup,
            digest,
            dt.datetime.now(dt.UTC),
        )
        previous_sha = git("rev-parse", "HEAD")
        archive = cutover_postgres.BACKUP_DIRECTORY / backup
        cutover_postgres.verify_backup(
            archive.with_name(archive.name + ".json"),
            digest,
            cutover_postgres.inspect(DATABASE),
            cutover_postgres.inspect(cutover_postgres.WEB),
            previous_sha,
            archive.with_name(archive.name + ".operator-pc.json"),
        )
        if inspect_database() != SOURCE:
            raise ValueError(
                "The expected source database image changed; review before retrying"
            )
        hashes = command(
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            "--entrypoint",
            "sha256sum",
            CANDIDATE,
            *ENGINES,
        )
        if {
            path: value
            for value, path in (line.split() for line in hashes.splitlines())
        } != ENGINES:
            raise ValueError("PostgreSQL or extension engine bytes changed")
        inspect_redis(REDIS_SOURCE)
        for image in (REDIS_SOURCE, REDIS_CANDIDATE):
            fingerprint = command(
                "docker",
                "run",
                "--rm",
                "--network",
                "none",
                "--entrypoint",
                "sha256sum",
                image,
                "/usr/local/bin/redis-server",
            )
            if (
                fingerprint.split()[0]
                != "ecf501301a5791a291eaa57790de60b84afe8efd32481d88e12bf0040fae749e"
            ):
                raise ValueError("Redis engine bytes changed")
        scan_image(CANDIDATE)
        scan_image(REDIS_CANDIDATE)
        for service in WRITERS:
            if (
                command(
                    "docker",
                    "inspect",
                    "--format",
                    "{{.State.Health.Status}}",
                    f"rezo-taxi-core-{service}-1",
                )
                != "healthy"
            ):
                raise ValueError(
                    "Writers must be healthy before this maintenance starts"
                )
        check_idle()
        command(
            "docker", "image", "tag", REDIS_SOURCE, f"rezo-taxi-redis:{ROLLBACK_TAG}"
        )
        command("docker", "image", "tag", SOURCE, f"rezo-taxi-pg17:{ROLLBACK_TAG}")
        STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".activation-", dir=STATE) as temporary:
            rollback = Path(temporary) / "rollback.yml"
            rollback.write_text(
                f"services:\n  taxi-postgres:\n    image: {SOURCE}\n"
                f"  taxi-redis:\n    image: {REDIS_SOURCE}\n"
            )
            switched = False
            git("merge", "--ff-only", sha)
            try:
                command(*COMPOSE, "stop", "-t", "60", *WRITERS)
                check_idle()
                before = data_fingerprint()
                inspect_redis(REDIS_SOURCE)
                if redis("SAVE") != "OK":
                    raise ValueError("Redis snapshot failed")
                command("docker", "exec", REDIS, "redis-check-rdb", "/data/dump.rdb")
                inventory = redis_inventory()
                switched = True
                command(
                    *COMPOSE,
                    "up",
                    "-d",
                    "--no-deps",
                    "--wait",
                    "--wait-timeout",
                    "180",
                    "taxi-postgres",
                    "taxi-redis",
                )
                inspect_redis(REDIS_CANDIDATE)
                verify_redis_inventory(
                    inventory,
                    redis_inventory(),
                    int(dt.datetime.now(dt.UTC).timestamp() * 1000),
                )
                if inspect_database() != CANDIDATE or data_fingerprint() != before:
                    raise ValueError(
                        "Database identity or application data fingerprints differ"
                    )
                command(*COMPOSE, "start", *WRITERS)
                for service in WRITERS:
                    cutover_postgres.wait_healthy(f"rezo-taxi-core-{service}-1")
                cutover_postgres.application_database_smoke()
                command(
                    "docker",
                    "exec",
                    "-w",
                    "/app",
                    "rezo-taxi-core-taxi-web-1",
                    "python",
                    "-B",
                    "/app/deploy/check_runtime.py",
                )
            except BaseException:
                if switched:
                    command(*COMPOSE, "stop", "-t", "60", *WRITERS)
                    command(
                        *COMPOSE,
                        "-f",
                        str(rollback),
                        "up",
                        "-d",
                        "--no-deps",
                        "--wait",
                        "--wait-timeout",
                        "180",
                        "taxi-postgres",
                        "taxi-redis",
                    )
                    inspect_redis(REDIS_SOURCE)
                    if inspect_database() != SOURCE:
                        raise ValueError(
                            "Verify database rollback before restarting writers"
                        )
                git("reset", "--keep", previous_sha)
                command(*COMPOSE, "start", *WRITERS)
                raise
        receipt = {
            "source_sha": sha,
            "ci_run": ci_run,
            "manual_validation_sha256": manual_digest,
            "image_id": CANDIDATE,
            "previous_image_id": SOURCE,
            "data_volume": VOLUME,
            "redis_data_volume": REDIS_VOLUME,
            "redis_image_id": REDIS_CANDIDATE,
            "redis_previous_image_id": REDIS_SOURCE,
            "redis_inventory_verified": True,
            "redis_keys_before": len(inventory),
            "application_fingerprint_sha256": before,
            "encrypted_backup_sha256": digest,
            "engine_bytes_unchanged": True,
            "runtime_checks_passed": True,
            "completed_at": dt.datetime.now(dt.UTC).isoformat(),
        }
        (STATE / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
        print("PG17_OS_PATCH_DEPLOYED=" + sha, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-sha", required=True)
    add_validation_arguments(parser)
    parser.add_argument("--backup", required=True)
    parser.add_argument("--backup-sha256", required=True)
    args = parser.parse_args()
    if os.geteuid() != 0:
        parser.error("Use the reviewed sudo -n operation on the REZO VPS only")
    os.umask(0o077)
    patch(
        args.source_sha,
        args.ci_run,
        args.backup,
        args.backup_sha256,
        args.manual_validation_proof,
        args.manual_validation_sha256,
    )
