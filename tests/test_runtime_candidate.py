"""Development-only P05 fixture; no real Release, platform settings or installation.
Uses the actual candidate source and existing validator, not a production loader.
"""
import copy
import hashlib
import importlib.util
import io
import json
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("validate_srf", ROOT / "scripts/validate_srf.py")
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)


def digest(data):
    return hashlib.sha256(data).hexdigest()


class RuntimeCandidate(unittest.TestCase):
    def setUp(self):
        self.root = ROOT / "framework"
        self.manifest = v.strict_json((self.root / "manifest.json").read_bytes())
        self.nodes = {n["id"]: n for n in self.manifest["modules"]}
        self.extension = "srf.extension.batch-observation"
        self.config = {"schema_version": 1, "framework": {"version": "1.0.0-rc.1",
                       "artifact_ref": "sha256:" + "a" * 64},
                       "state": {"kind": "file", "path": ".srf-project/state.json"}}

    def test_extension_structure_and_config(self):
        v.config_check(self.config, self.manifest, True)
        self.assertNotIn(self.extension, self.config.get("extensions", []))
        self.assertEqual(v.closure(self.nodes, "srf.workflow"), v.CORE)
        self.assertEqual(v.closure(self.nodes, self.extension), {self.extension, "srf.governance"})
        selected = copy.deepcopy(self.config)
        selected["extensions"] = [self.extension]
        v.config_check(selected, self.manifest, True)
        for change in ({"extensions": ["srf.unknown"]}, {"extensions": ["srf.workflow"]},
                       {"extensions": [self.extension, self.extension]}, {"write": True},
                       {"repo": "fixture"}):
            with self.subTest(change=change), self.assertRaises(v.Invalid):
                v.config_check({**selected, **change}, self.manifest, True)
        with self.assertRaises(v.Invalid):
            v.config_check(selected, self.manifest)

    def test_assets_and_candidate_bytes(self):
        v.manifest_check(self.root)
        self.assertEqual(len(self.manifest["assets"]), 2)
        self.assertTrue(all(a["owner"] == "srf.professional" for a in self.manifest["assets"]))
        selected = ["manifest.json", self.manifest["entrypoint"]]
        selected += [n["path"] for n in self.manifest["modules"]]
        selected += [a["path"] for a in self.manifest["assets"]]
        v.path_set(selected)
        actual = {str(p.relative_to(self.root)) for p in self.root.rglob("*") if p.is_file()}
        self.assertEqual(set(selected), actual)
        # Internal byte-set specimen only: no license mapping, no release descriptor or installation.
        expected = {p: v.read_file(self.root, p) for p in selected}
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for path, data in sorted(expected.items()):
                archive.writestr(path, data)
        blob = out.getvalue()
        trusted_fixture_digest = digest(blob)
        with zipfile.ZipFile(io.BytesIO(blob)) as archive:
            self.assertEqual(sorted(archive.namelist()), sorted(expected))
            self.assertEqual({p: digest(archive.read(p)) for p in expected},
                             {p: digest(b) for p, b in expected.items()})
        changed = blob[:-1] + bytes([blob[-1] ^ 1])
        self.assertNotEqual(digest(changed), trusted_fixture_digest)
        self.assertEqual({p: v.read_file(self.root, p) for p in selected}, expected)


if __name__ == "__main__":
    unittest.main()
