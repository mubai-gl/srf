"""Local-only delivery specimen. No publishing, network or real task data."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipapp
import zipfile


FIXTURE = Path(__file__).with_name("test_professional_path.py")
RUNNER = '''import hashlib
import json
import sys
import time
from pathlib import Path
import zipfile
archive = Path(sys.argv[0])
with zipfile.ZipFile(archive) as z:
    source = z.read("test_professional_path.py")
    identity = json.loads(z.read("identity.json"))
record = {"version": identity["version"],
          "source_sha256": hashlib.sha256(source).hexdigest(),
          "artifact_sha256": hashlib.sha256(archive.read_bytes()).hexdigest()}
if record["source_sha256"] != identity["source_sha256"]:
    print(json.dumps(dict(record, health=False, error="source_mismatch")))
    raise SystemExit(3)
from test_professional_path import cancel_queued

if sys.argv[1:] == ["--health"]:
    print(json.dumps(dict(record, health=True)))
    raise SystemExit(0)
request = json.loads(sys.stdin.read())
start = time.perf_counter_ns()
try:
    updated, results = cancel_queued(request["states"], request["selected"])
except (ValueError, KeyError, TypeError) as exc:
    print(json.dumps(dict(record, health=True, requests=1, errors=1,
                          elapsed_ns=time.perf_counter_ns()-start,
                          error=type(exc).__name__)))
    raise SystemExit(2)
counts = {}
for _, status in results:
    counts[status] = counts.get(status, 0) + 1
print(json.dumps(dict(record, health=True, requests=1, errors=0,
                      elapsed_ns=time.perf_counter_ns()-start,
                      states=updated, results=results, outcomes=counts)))
'''


def digest(data):
    return hashlib.sha256(data).hexdigest()


def build(root, name, source, version, declared_sha=None):
    folder = root / name
    folder.mkdir()
    (folder / "test_professional_path.py").write_bytes(source)
    (folder / "__main__.py").write_text(RUNNER, encoding="utf-8")
    identity = {"version": version, "source_sha256": declared_sha or digest(source)}
    (folder / "identity.json").write_text(json.dumps(identity), encoding="utf-8")
    archive = root / (name + ".pyz")
    zipapp.create_archive(folder, target=archive, compressed=True)
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None
        assert z.read("test_professional_path.py") == source
    return archive


def run(archive, request=None, health=False):
    p = subprocess.run([sys.executable, str(archive), *(["--health"] if health else [])],
                       input=json.dumps(request) if request is not None else "",
                       text=True, capture_output=True, timeout=10, check=False)
    return p.returncode, json.loads(p.stdout)


def run_verified(archive, expected_sha256, request=None, health=False):
    # Trusted local immutable fixture; not race-free production verification.
    if digest(archive.read_bytes()) != expected_sha256:
        raise ValueError("artifact_mismatch")
    return run(archive, request, health)


class DeliveryPath(unittest.TestCase):
    def test_build_run_diagnose_recover(self):
        source = FIXTURE.read_bytes()
        base = {"a": "queued", "b": "running", "c": "completed"}
        request = {"states": base, "selected": ["a", "b", "a", "c", "unknown"]}
        expected = {"a": "cancelled", "b": "running", "c": "completed"}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            good = build(root, "good", source, "synthetic-good")
            approved_hash = digest(good.read_bytes())
            rc, healthy = run_verified(good, approved_hash, health=True)
            self.assertEqual(rc, 0)
            self.assertTrue(healthy["health"])
            self.assertEqual(healthy["source_sha256"], digest(source))
            self.assertEqual(healthy["artifact_sha256"], approved_hash)
            rc, normal = run_verified(good, approved_hash, request)
            self.assertEqual(rc, 0)
            self.assertEqual(normal["states"], expected)
            self.assertEqual(normal["outcomes"], {"cancelled": 1, "not_cancellable": 2, "missing": 1})
            self.assertEqual((normal["requests"], normal["errors"]), (1, 0))
            self.assertGreaterEqual(normal["elapsed_ns"], 0)
            rc, invalid = run_verified(good, approved_hash, {"states": base, "selected": [None]})
            self.assertEqual(rc, 2)
            self.assertEqual((invalid["requests"], invalid["errors"]), (1, 1))
            self.assertEqual(invalid["error"], "ValueError")
            self.assertNotIn("states", invalid)
            faulty = source.replace(b'if updated[key] == "queued":',
                                    b'if updated[key] in {"queued", "running"}:', 1)
            self.assertNotEqual(faulty, source)
            drift = build(root, "drift", faulty, "synthetic-good", digest(source))
            rc, rejected = run(drift, health=True)
            self.assertEqual(rc, 3)
            self.assertEqual(rejected["error"], "source_mismatch")
            bad = build(root, "bad", faulty, "synthetic-fault")
            self.assertNotEqual(digest(bad.read_bytes()), approved_hash)
            with self.assertRaisesRegex(ValueError, "artifact_mismatch"):
                run_verified(bad, approved_hash, request)
            # Explicitly authorized synthetic diagnostic, outside normal promotion.
            rc, alive = run(bad, health=True)
            self.assertEqual(rc, 0)
            self.assertTrue(alive["health"])
            rc, wrong = run(bad, request)
            self.assertEqual(rc, 0)
            self.assertEqual(wrong["errors"], 0)
            self.assertEqual(wrong["states"]["b"], "cancelled")
            self.assertNotEqual(wrong["states"], expected)
            # Local recovery: select the verified artifact, not an automatic rollback.
            self.assertEqual(digest(good.read_bytes()), approved_hash)
            rc, recovered = run_verified(good, approved_hash, request)
            self.assertEqual(rc, 0)
            self.assertEqual(recovered["states"], expected)
            self.assertEqual(recovered["artifact_sha256"], approved_hash)
            self.assertEqual(recovered["results"], normal["results"])
            self.assertEqual(base, {"a": "queued", "b": "running", "c": "completed"})


if __name__ == "__main__":
    unittest.main()
