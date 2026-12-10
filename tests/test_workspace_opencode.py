"""The opencode harness: role files carry single-line frontmatter with a model placeholder per tier,
only the read-only role restricts tools, and the rendered instructions are complete and small.

Builds go to a temp dir, so these tests don't depend on dist/ being current.
"""

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from wslib import ROOT

sys.path.insert(0, str(ROOT))
import build  # noqa: E402

TEAM = json.loads((ROOT / "core" / "team.json").read_text())["roles"]
ADAPTER = json.loads((ROOT / "adapters" / "opencode" / "adapter.json").read_text())
PLACEHOLDER = {"strong": "REPLACE-WITH-OPENCODE-MODEL-STRONG",
               "standard": "REPLACE-WITH-OPENCODE-MODEL-STANDARD",
               "fast": "REPLACE-WITH-OPENCODE-MODEL-FAST"}


def frontmatter_lines(text):
    parts = build.split_frontmatter(text)
    assert parts is not None, "no frontmatter"
    return parts[0]


def frontmatter_of(text):
    return dict(line.split(": ", 1) for line in frontmatter_lines(text))


class OpencodeCase(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        build.build("opencode", cls.tmp.name)
        cls.out = Path(cls.tmp.name)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()


class TestOpencodeRoles(OpencodeCase):

    def test_every_role_is_a_subagent_with_a_description_and_its_tier_placeholder(self):
        for role, spec in TEAM.items():
            with self.subTest(role=role):
                fm = frontmatter_of((self.out / "agents" / f"{role}.md").read_text())
                self.assertEqual(fm["mode"], "subagent")
                self.assertEqual(json.loads(fm["description"]), spec["description"])
                self.assertEqual(fm["model"], PLACEHOLDER[spec["tier"]])

    def test_every_frontmatter_line_passes_the_strict_single_line_check(self):
        for path in sorted((self.out / "agents").glob("*.md")):
            with self.subTest(role=path.stem):
                self.assertEqual(build.frontmatter_problems(path.read_text(), flow_keys=("permissions",)), [])

    def test_only_the_read_only_role_restricts_tools_and_it_denies_four_actions(self):
        for role, spec in TEAM.items():
            fm = frontmatter_of((self.out / "agents" / f"{role}.md").read_text())
            with self.subTest(role=role):
                if spec.get("access") != "read-only":
                    self.assertNotIn("permissions", fm)
                    continue
                rules = json.loads(fm["permissions"])
                self.assertEqual({(r["action"], r["resource"], r["effect"]) for r in rules},
                                 {(a, "*", "deny") for a in ("edit", "webfetch", "websearch", "subagent")})

    def test_the_adapter_defaults_cover_every_tier(self):
        for tier in PLACEHOLDER:
            self.assertRegex(ADAPTER["default_models"][tier], r"^[A-Za-z0-9._/-]+$")
            self.assertEqual(ADAPTER["models"][tier], PLACEHOLDER[tier])


class TestOpencodeInstructions(OpencodeCase):

    def test_the_instructions_stay_under_the_size_limit(self):
        size = len((self.out / "AGENTS.md").read_bytes())
        self.assertLess(size, build.INSTRUCTIONS_LIMIT)

    def test_no_placeholder_is_left_anywhere_in_the_build(self):
        for f in sorted(self.out.rglob("*")):
            if not f.is_file():
                continue
            try:
                body = f.read_text()
            except UnicodeDecodeError:
                continue
            with self.subTest(file=str(f.relative_to(self.out))):
                self.assertIsNone(re.search(r"\{\{[a-z_]+\}\}", body))

    def test_the_instructions_point_at_opencode_paths(self):
        body = (self.out / "AGENTS.md").read_text()
        self.assertIn("~/.config/opencode/team/docs", body)
        self.assertIn("~/.config/opencode/agents/", body)

    def test_the_build_ships_team_guard_and_skills(self):
        self.assertTrue((self.out / "bin" / "team-guard").is_file())
        self.assertTrue((self.out / "skills" / "tdd" / "SKILL.md").is_file())


class TestFlowValues(unittest.TestCase):

    def test_only_the_permissions_key_may_hold_a_json_flow_value(self):
        ok = '---\ndescription: "x"\npermissions: [{"action": "edit"}]\n---\nbody\n'
        self.assertEqual(build.frontmatter_problems(ok, flow_keys=("permissions",)), [])
        for key in ("name", "description"):
            with self.subTest(key=key):
                self.assertTrue(build.frontmatter_problems(f'---\n{key}: [{{"a": "b"}}]\n---\nbody\n'))

    def test_a_broken_or_duplicate_key_flow_value_is_reported(self):
        for bad in ("[a, b", '[{"a": 1, "a": 2}]'):
            with self.subTest(bad=bad):
                self.assertTrue(build.frontmatter_problems(f"---\npermissions: {bad}\n---\nbody\n", flow_keys=("permissions",)))
        self.assertIn("block or flow value", build.value_problem("|"))
        self.assertIn("block or flow value", build.value_problem("[1]"))


class TestOpencodeBadFrontmatter(unittest.TestCase):

    def test_the_build_exits_non_zero_and_names_the_role_when_frontmatter_is_bad(self):
        adapter = json.loads(json.dumps(ADAPTER))
        adapter["models"]["standard"] = "a: b"
        adapter["vars"] = {**build.load("core/vars.json"), **adapter["vars"]}
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(SystemExit) as cm:
            build.build_opencode(adapter, build.load("core/team.json"), tmp)
        self.assertRegex(str(cm.exception), r"agents/(software-engineer|doc-writer|product-owner)\.md")


class TestOpencodeCheck(unittest.TestCase):

    def test_the_committed_build_is_up_to_date(self):
        p = subprocess.run([str(ROOT / "build.py"), "--check", "opencode"], cwd=str(ROOT),
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("up to date", p.stdout + p.stderr)


if __name__ == "__main__":
    unittest.main()
