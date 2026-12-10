"""vendor-check rejects names that could steer a path outside its temp or clone directories.

Source and skill names become directory names, and a record's upstream_path and the upstream
tree entries become file paths, so all are checked before use. The malicious upstream tree is
built with git plumbing, which accepts entry names that a checkout would refuse.
"""

import json
import subprocess
import unittest

from test_workspace_vendor_check import ALPHA, VendorCase


class TestHostileNames(VendorCase):

    def git_out(self, *args, inp=b""):
        # The sandbox env carries the test identity, so commit-tree works on a machine
        # with no git identity configured, as on the CI runners.
        p = subprocess.run(["git", "-C", str(self.U), *args], input=inp, capture_output=True, env=self.sb.env)
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout.decode().strip()

    def raw_tree(self, name, mode, sha):
        """A one-entry tree written byte for byte, since mktree refuses a name with a slash."""
        raw = f"{mode} {name}".encode() + b"\0" + bytes.fromhex(sha)
        return self.git_out("hash-object", "-t", "tree", "-w", "--literally", "--stdin", inp=raw)

    def hostile_ref(self, entry_name, kind):
        blob = self.git_out("hash-object", "-w", "--stdin", inp=b"owned\n")
        if kind == "tree":
            inner = self.git_out("mktree", inp=f"100644 blob {blob}\tx\n".encode())
        evil = self.raw_tree(entry_name, "40000" if kind == "tree" else "100644", inner if kind == "tree" else blob)
        lic = self.git_out("hash-object", "-w", "--stdin", inp=b"MIT\n")
        root = self.git_out("mktree", inp=f"040000 tree {evil}\tevil\n100644 blob {lic}\tLICENSE\n".encode())
        return self.git_out("commit-tree", root, "-m", "hostile")

    def pin_skill_at(self, pin):
        """Make the only skill one whose upstream path holds the hostile tree, and pin the source there."""
        data = json.loads((self.F / "UPSTREAM.json").read_text())
        data["sources"]["main"]["sha"] = pin
        data["skills"] = {"evil": {"source": "main", "upstream_path": "evil", "status": "as-is"}}
        self.upstream_json(data)

    def test_a_source_name_outside_lowercase_letters_digits_and_hyphens_cannot_run(self):
        good = json.loads((self.F / "UPSTREAM.json").read_text())
        for bad in ("../escape", "a/b", "Upper", "sp ace", "dot.name", ""):
            with self.subTest(name=bad):
                data = json.loads(json.dumps(good))
                data["sources"][bad] = data["sources"].pop("main")
                for e in data["skills"].values():
                    e["source"] = bad
                self.upstream_json(data)
                r = self.code(self.check(), 2)
                self.assertEqual(r.out, "")
                self.assertTrue(r.err.startswith("vendor-check: "), r.err)
                self.assertIn(f"source name {bad!r} must match [a-z0-9-]+", r.err)
                self.no_traceback(r)

    def test_an_upstream_entry_with_a_dotdot_component_cannot_run(self):
        pin = self.hostile_ref("..", "tree")
        self.pin_skill_at(pin)
        r = self.code(self.check(ref=pin), 2)
        self.assertEqual(r.out, "")
        self.assertIn("vendor-check: upstream path 'evil/../x' is not a safe relative path", r.err)
        self.no_traceback(r)

    def test_an_upstream_entry_starting_with_a_slash_cannot_run(self):
        pin = self.hostile_ref("/abs", "blob")
        self.pin_skill_at(pin)
        r = self.code(self.check(ref=pin), 2)
        self.assertEqual(r.out, "")
        self.assertIn("vendor-check: upstream path 'evil//abs' is not a safe relative path", r.err)
        self.no_traceback(r)

    def test_a_skill_name_outside_lowercase_letters_digits_and_hyphens_cannot_run(self):
        good = json.loads((self.F / "UPSTREAM.json").read_text())
        for bad in ("../evil", "Evil", "ev il", "ev.il", ""):
            with self.subTest(name=bad):
                data = json.loads(json.dumps(good))
                data["skills"][bad] = data["skills"].pop("alpha")
                self.upstream_json(data)
                r = self.code(self.check(), 2)
                self.assertEqual(r.out, "")
                self.assertTrue(r.err.startswith("vendor-check: "), r.err)
                self.assertIn(f"skill name {bad!r} must match [a-z0-9-]+", r.err)
                self.no_traceback(r)

    def test_an_absolute_upstream_path_cannot_run(self):
        data = json.loads((self.F / "UPSTREAM.json").read_text())
        data["skills"]["alpha"]["upstream_path"] = str(self.U / ALPHA)
        self.upstream_json(data)
        r = self.code(self.check(), 2)
        self.assertEqual(r.out, "")
        self.assertTrue(r.err.startswith("vendor-check: "), r.err)
        self.assertIn(f"upstream path {str(self.U / ALPHA)!r} is not a safe relative path", r.err)
        self.no_traceback(r)

    def test_an_upstream_path_with_a_dotdot_component_cannot_run(self):
        for bad in ("../top", "skills/engineering/../../top", "sub/../top"):
            with self.subTest(path=bad):
                data = json.loads((self.F / "UPSTREAM.json").read_text())
                data["skills"]["alpha"]["upstream_path"] = bad
                self.upstream_json(data)
                r = self.code(self.check(), 2)
                self.assertEqual(r.out, "")
                self.assertTrue(r.err.startswith("vendor-check: "), r.err)
                self.assertIn(f"upstream path {bad!r} is not a safe relative path", r.err)
                self.no_traceback(r)

    def test_an_upstream_entry_with_an_empty_component_cannot_run(self):
        pin = self.hostile_ref("a//b", "blob")
        self.pin_skill_at(pin)
        r = self.code(self.check(ref=pin), 2)
        self.assertEqual(r.out, "")
        self.assertIn("vendor-check: upstream path 'evil/a//b' is not a safe relative path", r.err)
        self.no_traceback(r)


if __name__ == "__main__":
    unittest.main()
