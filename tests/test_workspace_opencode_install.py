"""The opencode installer: it fills in each role's model, never writes the user's opencode.json,
and tells the user when opencode would not run the roles or `team-guard` as intended.

Every run uses a throwaway HOME and OPENCODE_HOME. opencode.json files here carry a fake token to
prove the installer never echoes anything it reads from that file. The installer is run from a copy
of the repo with a stand-in for the self-test it runs first, and a stand-in `opencode` on PATH that
prints recorded output (one test runs the real binary, and skips when it is missing).
"""

import json
import os
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

from wslib import ROOT, WSTestCase

TEAM = json.loads((ROOT / "core" / "team.json").read_text())["roles"]
ADAPTER = json.loads((ROOT / "adapters" / "opencode" / "adapter.json").read_text())
DEFAULTS = ADAPTER["default_models"]
FAKE_TOKEN = "tok-FAKE-0123456789abcdef"
ROLES = sorted(TEAM)

FAKE_OPENCODE = """#!/usr/bin/env bash
case "$1" in
  --version) echo "opencode ${FAKE_VERSION:-v2.5.1}" ;;
  debug) cat "$FAKE_AGENTS" ;;
  models) cat "$FAKE_MODELS" ;;
  *) exit 2 ;;
esac
"""


def tier_model(role, models=DEFAULTS):
    return models[TEAM[role]["tier"]]


def agents_json(models=DEFAULTS, missing=(), extra_rules=(), wrong=None):
    """What `opencode debug agents` prints for the installed roles."""
    out = [{"id": "build", "mode": "primary", "permissions": [{"action": "*", "resource": "*", "effect": "allow"}]}]
    for role in ROLES:
        if role in missing:
            continue
        provider, _, rest = ((wrong or {}).get(role) or tier_model(role, models)).partition("/")
        out.append({"id": role, "mode": "subagent", "model": {"providerID": provider, "id": rest},
                    "permissions": [{"action": "*", "resource": "*", "effect": "allow"}, *extra_rules]})
    return json.dumps(out)


def shell_rule(resource, effect):
    return {"action": "shell", "resource": resource, "effect": effect}


class InstallCase(WSTestCase):

    def setUp(self):
        super().setUp()
        self.repo = self.sb.tmp / "repo"
        for part in ("adapters", "dist", "scripts", "core"):
            shutil.copytree(ROOT / part, self.repo / part, symlinks=True)
        shutil.copy(ROOT / "build.py", self.repo / "build.py")
        (self.repo / "tests").mkdir()
        stub = self.repo / "tests" / "run.sh"
        stub.write_text("#!/usr/bin/env bash\n# stands in for the self-test the installer runs first\nexit 0\n")
        stub.chmod(0o755)
        self.home = self.sb.tmp / "h"
        self.home.mkdir()
        self.dest = self.home / ".config" / "opencode"
        self.fakebin = self.sb.tmp / "fakebin"
        self.fakebin.mkdir()
        fake = self.fakebin / "opencode"
        fake.write_text(FAKE_OPENCODE)
        fake.chmod(0o755)
        self.agents_file = self.sb.tmp / "agents.json"
        self.models_file = self.sb.tmp / "models.txt"
        self.set_recorded(agents_json())

    def set_recorded(self, agents, models=None):
        self.agents_file.write_text(agents)
        self.models_file.write_text("\n".join(models if models is not None else sorted(set(DEFAULTS.values()))) + "\n")

    def install(self, env=None, expect=0, with_fake=True, repo=None):
        shutil.rmtree(self.dest / "backups", ignore_errors=True)
        e = {"HOME": str(self.home), "OPENCODE_HOME": str(self.dest),
             "FAKE_AGENTS": str(self.agents_file), "FAKE_MODELS": str(self.models_file),
             "XDG_CONFIG_HOME": str(self.home / ".config")}
        path = os.environ["PATH"]
        if with_fake:
            path = f"{self.fakebin}{os.pathsep}{path}"
        else:
            # Python from the running interpreter, and nothing else that could be opencode.
            py = self.sb.tmp / "pybin"
            py.mkdir(exist_ok=True)
            if not (py / "python3").exists():
                os.symlink(sys.executable, py / "python3")
            path = f"{py}{os.pathsep}/usr/bin{os.pathsep}/bin"
        e["PATH"] = path
        e.update(env or {})
        r = self.sb.run(["bash", str(Path(repo or self.repo) / "adapters" / "opencode" / "install.sh")],
                        cwd=self.sb.scratch, env=e)
        self.code(r, expect, "install")
        return r

    def role_text(self, role):
        return (self.dest / "agents" / f"{role}.md").read_text()

    def model_line(self, role):
        m = re.search(r"^model: (.*)$", self.role_text(role), re.M)
        return m.group(1) if m else None

    def config(self, text, name="opencode.json"):
        self.dest.mkdir(parents=True, exist_ok=True)
        p = self.dest / name
        p.write_text(text)
        return p

    def backup(self):
        backups = sorted((self.dest / "backups").glob("agentic-workflow-*"))
        self.assertTrue(backups, "a backup was made")
        return backups[-1]


class TestModels(InstallCase):

    def test_with_no_variables_each_role_gets_its_tiers_default_model(self):
        r = self.install()
        for role in ROLES:
            with self.subTest(role=role):
                self.assertEqual(self.model_line(role), tier_model(role))
        self.has(r.out, "strong=" + DEFAULTS["strong"] + " (default)", r)
        self.assertNotIn("REPLACE-WITH-", "".join(p.read_text() for p in (self.dest / "agents").glob("*.md")))

    def test_each_tier_variable_sets_exactly_that_tiers_roles(self):
        for tier in ("strong", "standard", "fast"):
            with self.subTest(tier=tier):
                value = f"bifrost/test/{tier}-model@v1.2+x:free"
                r = self.install(env={f"OPENCODE_MODEL_{tier.upper()}": value})
                for role in ROLES:
                    want = value if TEAM[role]["tier"] == tier else tier_model(role)
                    self.assertEqual(self.model_line(role), want)
                self.has(r.out, f"{tier}={value} (OPENCODE_MODEL_{tier.upper()})", r)

    def test_an_unsafe_model_value_fails_the_install_and_copies_nothing(self):
        bad = ["a\nb", "a b", "a: b", 'a"b', "a'b", "a\rb", "a b", "a\tb", "a#b", "{a}", "x\npermissions: []",
               "a\\b", "a\u0085b"]
        for value in bad:
            with self.subTest(value=repr(value)):
                r = self.install(env={"OPENCODE_MODEL_STRONG": value}, expect=1)
                self.has(r.err, "OPENCODE_MODEL_STRONG", r)
                self.assertFalse((self.dest / "agents").exists(), "nothing was copied")
                self.assertFalse((self.dest / "AGENTS.md").exists())

    def test_a_role_file_that_fails_the_frontmatter_check_stops_the_install(self):
        arch = self.repo / "dist" / "opencode" / "agents" / "architect.md"
        arch.write_text(arch.read_text().replace("mode: subagent\n", "mode: subagent\nthis line is not a key\n", 1))
        r = self.install(expect=1)
        self.has(r.err, "architect", r)
        self.assertFalse((self.dest / "agents").exists())


class TestOverrides(InstallCase):

    def test_a_role_set_in_the_global_config_has_no_model_line_and_the_others_keep_theirs(self):
        for key in ("agent", "agents"):
            with self.subTest(key=key):
                self.config(json.dumps({key: {"architect": {"model": "bifrost/mine/own-model"}},
                                        "mcp": {"x": {"environment": {"HA_TOKEN": FAKE_TOKEN}}}}))
                r = self.install()
                self.assertIsNone(self.model_line("architect"))
                self.assertIn("mode: subagent", self.role_text("architect"))
                for role in ROLES:
                    if role != "architect":
                        self.assertEqual(self.model_line(role), tier_model(role))
                self.has(r.out, "architect: model from your opencode.json (bifrost/mine/own-model)", r)

    def test_nothing_else_from_the_config_is_ever_printed_and_the_file_is_not_changed(self):
        text = json.dumps({"agent": {"reviewer": {"model": "bifrost/mine/own", "prompt": "secret prompt"}},
                           "provider": {"bifrost": {"options": {"apiKey": FAKE_TOKEN}}}}, indent=1)
        cfg = self.config(text)
        os.chmod(cfg, 0o640)
        before = (cfg.read_bytes(), cfg.stat().st_mtime_ns, cfg.stat().st_mode)
        r = self.install()
        for needle in (FAKE_TOKEN, "secret prompt", "apiKey"):
            self.lacks(r.out + r.err, needle, r)
        self.assertEqual((cfg.read_bytes(), cfg.stat().st_mtime_ns, cfg.stat().st_mode), before)
        self.assertNotIn(FAKE_TOKEN, "".join(p.read_text() for p in self.dest.rglob("*") if p.is_file() and p != cfg))

    def test_a_config_that_is_not_plain_json_gives_one_warning_with_line_and_column_only(self):
        self.config('{\n  // my notes\n  "provider": {"k": "%s"}\n}\n' % FAKE_TOKEN)
        r = self.install()
        self.assertEqual((r.out + r.err).count("not plain JSON"), 1, self.show(r))
        self.has(r.err, "line 2, column 3", r)
        for needle in (FAKE_TOKEN, "my notes", "provider"):
            self.lacks(r.out + r.err, needle, r)
        for role in ROLES:
            self.assertEqual(self.model_line(role), tier_model(role))

    def test_an_override_with_unusual_characters_is_never_echoed(self):
        self.config(json.dumps({"agent": {"architect": {"model": "x y\n" + FAKE_TOKEN}}}))
        r = self.install()
        self.lacks(r.out + r.err, FAKE_TOKEN, r)
        self.assertIsNone(self.model_line("architect"))

    def test_the_config_is_unchanged_with_no_permission_block_a_block_and_a_symlink(self):
        cases = {"none": json.dumps({"model": "bifrost/x/y"}),
                 "block": json.dumps({"permission": {"bash": {"*": "ask"}}})}
        for name, text in cases.items():
            with self.subTest(case=name):
                cfg = self.config(text)
                self.install()
                self.assertEqual(cfg.read_text(), text)
        with self.subTest(case="symlink"):
            store = self.sb.tmp / "store.json"
            store.write_text('{"model": "a/b"}\n')
            (self.dest / "opencode.json").unlink()
            os.symlink(store, self.dest / "opencode.json")
            self.install()
            self.assertTrue(os.path.islink(self.dest / "opencode.json"))
            self.assertEqual(store.read_text(), '{"model": "a/b"}\n')

    def test_a_jsonc_config_gets_one_warning_that_its_role_models_are_not_read(self):
        self.config('{\n // mine\n "agent": {"architect": {"model": "bifrost/mine/own"}}\n}\n', "opencode.jsonc")
        r = self.install()
        self.assertEqual((r.out + r.err).count("opencode.jsonc"), 1, self.show(r))
        self.has(r.err, "per-role models in it are not read", r)
        self.lacks(r.out + r.err, "bifrost/mine/own", r)
        self.assertEqual(self.model_line("architect"), tier_model("architect"))

    def test_no_config_file_is_created_when_there_was_none(self):
        self.install()
        self.assertEqual(sorted(p.name for p in self.dest.iterdir() if p.name.startswith("opencode")), [])


class TestInstall(InstallCase):

    def test_it_installs_instructions_roles_tools_and_skills_and_writes_a_manifest(self):
        r = self.install()
        dist = ROOT / "dist" / "opencode"
        self.assertEqual((self.dest / "AGENTS.md").read_bytes(), (dist / "AGENTS.md").read_bytes())
        self.assertTrue(os.access(self.dest / "team" / "bin" / "team-guard", os.X_OK))
        self.assertTrue((self.dest / "skills" / "tdd" / "SKILL.md").is_file())
        manifest = json.loads((self.dest / "team" / "installed.json").read_text())
        self.assertEqual(manifest["harness"], "opencode")
        paths = {e["path"] for e in manifest["entries"]}
        self.assertTrue({"AGENTS.md", "agents/architect.md", "team/bin/team-guard", "tdd"} <= paths)
        self.has(r.out, "opencode v2.5.1 sees 7 of 7 roles.", r)

    def test_existing_and_symlinked_skills_are_backed_up_and_never_written_through(self):
        skills = self.dest / "skills"
        (skills / "grilling").mkdir(parents=True)
        (skills / "grilling" / "mine.md").write_text("my own notes\n")
        store = self.sb.tmp / "store"
        store.mkdir()
        (store / "marker.txt").write_text("store copy\n")
        os.symlink(store, skills / "handoff")
        (self.dest / "AGENTS.md").write_text("my old rules\n")
        (self.dest / "agents").mkdir()
        (self.dest / "agents" / "architect.md").write_text("my old architect\n")
        self.install()
        b = self.backup()
        self.assertEqual((b / "skills" / "grilling" / "mine.md").read_text(), "my own notes\n")
        self.assertTrue(os.path.islink(b / "skills" / "handoff"))
        self.assertFalse(os.path.islink(skills / "handoff"))
        self.assertTrue((skills / "handoff" / "SKILL.md").is_file())
        self.assertEqual(sorted(p.name for p in store.iterdir()), ["marker.txt"])
        self.assertEqual((b / "AGENTS.md").read_text(), "my old rules\n")
        self.assertEqual((b / "agents" / "architect.md").read_text(), "my old architect\n")

    def test_a_symlinked_instructions_or_role_file_is_replaced_not_written_through(self):
        outside = self.sb.tmp / "outside"
        outside.mkdir()
        (outside / "rules.md").write_text("their rules\n")
        (outside / "arch.md").write_text("their architect\n")
        (self.dest / "agents").mkdir(parents=True)
        os.symlink(outside / "rules.md", self.dest / "AGENTS.md")
        os.symlink(outside / "arch.md", self.dest / "agents" / "architect.md")
        self.install()
        self.assertEqual((outside / "rules.md").read_text(), "their rules\n")
        self.assertEqual((outside / "arch.md").read_text(), "their architect\n")
        self.assertFalse(os.path.islink(self.dest / "AGENTS.md"))
        self.assertFalse(os.path.islink(self.dest / "agents" / "architect.md"))
        self.assertEqual((self.dest / "AGENTS.md").read_bytes(), (ROOT / "dist" / "opencode" / "AGENTS.md").read_bytes())
        b = self.backup()
        self.assertEqual((b / "AGENTS.md").read_text(), "their rules\n")
        self.assertEqual((b / "agents" / "architect.md").read_text(), "their architect\n")

    def test_a_second_install_retires_a_file_the_new_build_no_longer_ships(self):
        self.install()
        (self.dest / "agents" / "gone.md").write_text("old role\n")
        manifest = self.dest / "team" / "installed.json"
        data = json.loads(manifest.read_text())
        data["entries"].append({"root": "dest", "path": "agents/gone.md"})
        manifest.write_text(json.dumps(data))
        r = self.install()
        self.assertFalse((self.dest / "agents" / "gone.md").exists())
        self.assertEqual((self.backup() / "retired" / "dest" / "agents" / "gone.md").read_text(), "old role\n")
        self.has(r.out, "retired", r)

    def test_a_first_install_does_not_retire_the_claude_code_leftovers(self):
        (self.dest / "agents").mkdir(parents=True)
        (self.dest / "agents" / "tester.md").write_text("my own tester\n")
        self.install()
        self.assertEqual((self.dest / "agents" / "tester.md").read_text(), "my own tester\n")

    def test_a_retired_file_the_user_config_still_names_stays_and_the_config_is_not_shown(self):
        self.install()
        (self.dest / "agents" / "gone.md").write_text("old role\n")
        manifest = self.dest / "team" / "installed.json"
        data = json.loads(manifest.read_text())
        data["entries"].append({"root": "dest", "path": "agents/gone.md"})
        manifest.write_text(json.dumps(data))
        self.config(json.dumps({"instructions": [str(self.dest / "agents" / "gone.md")], "k": FAKE_TOKEN}))
        r = self.install()
        self.assertTrue((self.dest / "agents" / "gone.md").exists())
        self.has(r.err, "still mentions", r)
        self.lacks(r.out + r.err, FAKE_TOKEN, r)

    def test_a_failing_self_test_stops_before_anything_is_copied(self):
        (self.repo / "tests" / "run.sh").write_text("#!/usr/bin/env bash\nexit 1\n")
        self.install(expect=1)
        self.assertFalse(self.dest.exists())


class TestChecks(InstallCase):

    def test_with_no_opencode_the_install_completes_with_one_warning(self):
        r = self.install(with_fake=False)
        self.assertEqual((r.out + r.err).count("opencode is not on PATH"), 1, self.show(r))
        self.assertTrue((self.dest / "agents" / "architect.md").is_file())

    def test_an_opencode_older_than_the_floor_warns_and_the_install_is_kept(self):
        r = self.install(env={"FAKE_VERSION": "v2.4.4"})
        self.has(r.err, "v2.4.4 is older than v2.4.5", r)
        quiet = self.install(env={"FAKE_VERSION": "v2.4.5"})
        self.lacks(quiet.err, "older than", quiet)

    def test_a_role_opencode_drops_is_named(self):
        self.set_recorded(agents_json(missing=("architect",)))
        r = self.install()
        self.has(r.out, "sees 6 of 7 roles", r)
        self.has(r.err, "architect", r)

    def test_a_model_opencode_does_not_list_or_does_not_use_is_reported(self):
        self.set_recorded(agents_json(wrong={"reviewer": "bifrost/other/model"}), models=[DEFAULTS["standard"]])
        r = self.install()
        self.has(r.err, DEFAULTS["strong"] + " is not listed by opencode models", r)
        self.has(r.err, "reviewer runs on bifrost/other/model", r)

    def test_a_role_with_a_model_from_the_users_config_is_not_checked_against_the_tier(self):
        self.config(json.dumps({"agent": {"architect": {"model": "bifrost/mine/own"}}}))
        self.set_recorded(agents_json(wrong={"architect": "bifrost/mine/own"}),
                          models=sorted(set(DEFAULTS.values())) + ["bifrost/mine/own"])
        r = self.install()
        self.lacks(r.err, "architect runs on", r)

    def test_the_permission_check(self):
        snippet = '"team-guard *": "allow"'
        cases = [
            ("ask", [shell_rule("*", "ask")], "would ask before running team-guard"),
            ("deny", [shell_rule("*", "deny")], "would refuse to run team-guard"),
            ("allowed after the ask", [shell_rule("*", "ask"), shell_rule("team-guard *", "allow")], None),
            ("asked again after the allow", [shell_rule("team-guard *", "allow"), shell_rule("*", "ask")],
             "would ask before running team-guard"),
            ("an unrelated rule", [shell_rule("rm *", "deny")], None),
            ("only the default allow", [], None),
        ]
        for name, rules, warning in cases:
            with self.subTest(case=name):
                self.set_recorded(agents_json(extra_rules=rules))
                r = self.install()
                if warning:
                    self.has(r.err, warning, r)
                    self.has(r.err, snippet, r)
                    self.has(r.err, 'under "permission" > "bash"', r)
                else:
                    self.lacks(r.err, "team-guard", r)

    def test_output_of_an_unexpected_shape_degrades_to_a_warning_and_keeps_the_install(self):
        for text in ('{"a": 1}', '["x", "y"]', '[{"id": "architect", "mode": "subagent", "model": 5}]',
                     '[{"id": "architect", "mode": "subagent", "permissions": 3}]', "null"):
            with self.subTest(output=text):
                self.set_recorded(text)
                r = self.install()
                self.has(r.err, "warning:", r)
                self.assertNotIn("Traceback", r.err)
                self.assertTrue((self.dest / "agents" / "architect.md").is_file())

    def test_a_destination_opencode_does_not_read_is_called_out(self):
        other = self.sb.tmp / "elsewhere" / "oc"
        r = self.install(env={"OPENCODE_HOME": str(other)})
        self.has(r.err, "OPENCODE_CONFIG_DIR", r)
        quiet = self.install()
        self.lacks(quiet.err, "OPENCODE_CONFIG_DIR", quiet)
        r = self.install(env={"OPENCODE_HOME": "", "XDG_CONFIG_HOME": str(self.home / "xdg")})
        self.assertTrue((self.home / "xdg" / "opencode" / "agents" / "architect.md").is_file(),
                        "the default destination follows XDG_CONFIG_HOME, as opencode does")

    def test_the_unlisted_model_warning_names_each_model_once(self):
        self.set_recorded(agents_json(), models=["other/model"])
        r = self.install()
        self.assertEqual(r.err.count(DEFAULTS["strong"] + " is not listed"), 1, self.show(r))

    @unittest.skipUnless(shutil.which("opencode"), "opencode is not installed")
    def test_the_real_opencode_sees_every_role_with_its_model_and_the_reviewers_denials(self):
        real = shutil.which("opencode")
        env = {"PATH": f"{Path(real).parent}{os.pathsep}{os.environ['PATH']}",
               "XDG_CONFIG_HOME": str(self.home / ".config"), "XDG_DATA_HOME": str(self.home / ".local" / "share"),
               "XDG_CACHE_HOME": str(self.home / ".cache"), "XDG_STATE_HOME": str(self.home / ".state")}
        shutil.rmtree(self.dest / "backups", ignore_errors=True)
        r = self.sb.run(["bash", str(self.repo / "adapters" / "opencode" / "install.sh")], cwd=self.sb.scratch,
                        env={"HOME": str(self.home), "OPENCODE_HOME": str(self.dest), **env})
        self.ok(r, "install with the real opencode")
        self.has(r.out, "sees 7 of 7 roles", r)
        out = self.sb.run(["opencode", "debug", "agents", "--standalone"], cwd=self.sb.scratch,
                          env={"HOME": str(self.home), **env})
        self.ok(out)
        agents = {a["id"]: a for a in json.loads(out.out)}
        for role in ROLES:
            model = agents[role]["model"]
            self.assertEqual(f"{model['providerID']}/{model['id']}", tier_model(role))
        denied = {p["action"] for p in agents["security-reviewer"]["permissions"] if p["effect"] == "deny"}
        self.assertTrue({"edit", "webfetch", "websearch", "subagent"} <= denied)
        self.assertFalse(any(p["action"] == "edit" and p["effect"] == "deny"
                             for p in agents["architect"]["permissions"]))


class TestSandboxEnv(unittest.TestCase):

    def test_the_test_sandbox_drops_opencode_and_coder_model_variables_so_an_install_with_them_set_still_passes(self):
        from unittest import mock
        from wslib import Sandbox
        leaked = {"OPENCODE_MODEL_STANDARD": "bifrost/x/y", "OPENCODE_CONFIG": "/real/opencode.json",
                  "OPENCODE_CONFIG_CONTENT": "{}", "OPENCODE_CONFIG_DIR": "/real", "CODER_MODEL_STRONG": "id"}
        with mock.patch.dict(os.environ, leaked):
            sb = Sandbox()
            self.addCleanup(sb.cleanup)
            self.assertEqual([k for k in leaked if k in sb.env], [])


class TestDocs(WSTestCase):

    def test_the_docs_say_how_the_models_are_chosen_and_that_hand_copying_fails(self):
        harnesses = (ROOT / "docs" / "harnesses.md").read_text()
        for needle in ("OPENCODE_MODEL_STRONG", "adapters/opencode/install.sh", "opencode.json",
                       "v2.4.5", "does not work", "lead"):
            self.assertIn(needle, harnesses)
        readme = (ROOT / "README.md").read_text()
        self.assertIn("opencode", readme)
        self.assertIn("adapters/opencode/install.sh", readme)


if __name__ == "__main__":
    unittest.main()
