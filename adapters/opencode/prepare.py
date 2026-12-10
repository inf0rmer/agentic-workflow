#!/usr/bin/env python3
"""Helpers for adapters/opencode/install.sh.

  prepare.py render --dist <dist/opencode> --out <dir> --config <opencode.json>
      Write each role file to <out>/agents/ with its model filled in, so every REPLACE-WITH-OPENCODE-MODEL-*
      placeholder is gone (opencode silently drops a role file whose model it cannot read). The model for a
      tier comes from OPENCODE_MODEL_STRONG / _STANDARD / _FAST, else the adapter's default. A role that the
      global opencode.json gives its own model (agent.<role>.model or agents.<role>.model) is written with no
      model line, so that model applies. The config is only read, and only role names and model values are printed.
  prepare.py check --dest <dir> --dist <dist/opencode>
      Ask opencode which roles it sees and warn about what would not work. Never fails the install.
"""
import argparse
import fnmatch
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", ".."))
import build  # noqa: E402

SAFE_MODEL = re.compile(r"[A-Za-z0-9._:/@+-]+")
TIERS = ("strong", "standard", "fast")
FLOOR = (2, 4, 5)
PLACEHOLDER = re.compile(r"^model: REPLACE-WITH-OPENCODE-MODEL-([A-Z]+)$", re.M)
SNIPPET = '    "team-guard *": "allow"'
COMMAND = "team-guard workspace-path"


def die(msg):
    sys.exit(f"agentic-workflow install: {msg}")


def warn(msg):
    print("warning: " + msg, file=sys.stderr)


def tier_models(adapter):
    models = {}
    for tier in TIERS:
        var = f"OPENCODE_MODEL_{tier.upper()}"
        value = os.environ.get(var, "")
        if value and not SAFE_MODEL.fullmatch(value):
            die(f"{var} may only contain letters, digits and . _ : / @ + - ; nothing was installed")
        models[tier] = (value, var) if value else (adapter["default_models"][tier], "default")
    return models


def config_overrides(path, roles):
    """role -> model string, from the user's own config. Reads the file, never writes it."""
    try:
        with open(path) as f:
            data = json.load(f)
    except FileNotFoundError:
        return {}
    except json.JSONDecodeError as e:
        warn(f"{path} is not plain JSON (line {e.lineno}, column {e.colno}); using the tier models for every role.")
        return {}
    except (OSError, UnicodeDecodeError):
        warn(f"{path} could not be read; using the tier models for every role.")
        return {}
    found = {}
    for key in ("agent", "agents"):
        section = data.get(key) if isinstance(data, dict) else None
        for role in roles:
            entry = section.get(role) if isinstance(section, dict) else None
            model = entry.get("model") if isinstance(entry, dict) else None
            if isinstance(model, str) and model:
                found.setdefault(role, model)
    return found


def render(a):
    with open(os.path.join(HERE, "adapter.json")) as f:
        adapter = json.load(f)
    models = tier_models(adapter)
    if os.path.exists(a.config + "c"):
        warn(f"{a.config}c is not read by this installer: per-role models in it are not read, so a role set there "
             "gets the tier model. Put them in opencode.json to keep them.")
    files = sorted(n for n in os.listdir(os.path.join(a.dist, "agents")) if n.endswith(".md"))
    roles = [n[:-3] for n in files]
    overrides = config_overrides(a.config, roles)
    staged = {}
    for name in files:
        with open(os.path.join(a.dist, "agents", name)) as f:
            text = f.read()
        role = name[:-3]
        if role in overrides:
            text = re.sub(r"^model: REPLACE-WITH-OPENCODE-MODEL-[A-Z]+\n", "", text, count=1, flags=re.M)
        else:
            text = PLACEHOLDER.sub(lambda m: "model: " + models[m.group(1).lower()][0], text, count=1)
        if "REPLACE-WITH-" in text:
            die(f"{name} still has a model placeholder; nothing was installed")
        problems = build.frontmatter_problems(text, flow_keys=("permissions",))
        if problems:
            die(f"{role} would not parse as an opencode role: {problems[0]}; nothing was installed")
        staged[name] = text
    os.makedirs(os.path.join(a.out, "agents"), exist_ok=True)
    for name, text in staged.items():
        with open(os.path.join(a.out, "agents", name), "w") as f:
            f.write(text)
    print("Models: " + "  ".join(f"{t}={m} ({src})" for t, (m, src) in models.items()))
    for role, model in sorted(overrides.items()):
        shown = model if SAFE_MODEL.fullmatch(model) else "unusual value not shown"
        print(f"{role}: model from your opencode.json ({shown})")


def last_effect(rules, command):
    """The effect and resource of the last shell rule that matches, as opencode applies them."""
    hit = None
    for r in rules:
        if r.get("action") in ("*", "shell") and fnmatch.fnmatchcase(command, str(r.get("resource", ""))):
            hit = r
    return hit


def run(argv, env):
    p = subprocess.run(argv, capture_output=True, text=True, env=env, timeout=90)
    if p.returncode != 0:
        raise RuntimeError(f"{' '.join(argv)} exited {p.returncode}")
    return p.stdout


def read_dir():
    """The directory a plain `opencode` reads its config from."""
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "opencode")


def check(a):
    try:
        inspect(a)
    except Exception as e:  # the check is advice: whatever opencode prints, the install stays
        warn(f"could not check the install with opencode ({type(e).__name__}); run `opencode debug agents` yourself.")


def inspect(a):
    if not shutil.which("opencode"):
        return warn("opencode is not on PATH, so I could not check that it sees the roles.")
    env = dict(os.environ)
    if os.path.realpath(a.dest) != os.path.realpath(read_dir()):
        warn(f"opencode does not read {a.dest} on its own (it reads {read_dir()}); start it with "
             f"OPENCODE_CONFIG_DIR={a.dest} to use these roles. The check below sets that variable.")
        env["OPENCODE_CONFIG_DIR"] = a.dest
    version = run(["opencode", "--version"], env).strip().split()[-1]
    agents = {x["id"]: x for x in json.loads(run(["opencode", "debug", "agents", "--standalone"], env))}
    listed = set(run(["opencode", "models", "--standalone"], env).split())
    nums = re.match(r"v?(\d+)\.(\d+)\.(\d+)", version)
    if nums and tuple(map(int, nums.groups())) < FLOOR:
        warn(f"opencode {version} is older than v{'.'.join(map(str, FLOOR))}; the role files may not be read.")
    roles = sorted(n[:-3] for n in os.listdir(os.path.join(a.dist, "agents")) if n.endswith(".md"))
    seen = [r for r in roles if agents.get(r, {}).get("mode") == "subagent"]
    print(f"opencode {version} sees {len(seen)} of {len(roles)} roles.")
    for role in sorted(set(roles) - set(seen)):
        warn(f"opencode does not list the role {role}; its file in {a.dest}/agents probably does not parse.")
    unlisted = []
    for role in seen:
        with open(os.path.join(a.dest, "agents", role + ".md")) as f:
            m = re.search(r"^model: (\S+)$", f.read(), re.M)
        if m:
            got = agents[role].get("model") or {}
            actual = f"{got.get('providerID')}/{got.get('id')}"
            if actual != m.group(1):
                warn(f"{role} runs on {actual}, not {m.group(1)}.")
            if m.group(1) not in listed and m.group(1) not in unlisted:
                unlisted.append(m.group(1))
                warn(f"{m.group(1)} is not listed by opencode models; check the model name and your provider.")
    for role in seen:
        hit = last_effect(agents[role].get("permissions", []), COMMAND)
        if hit and hit.get("effect") != "allow":
            what = "ask before running" if hit["effect"] == "ask" else "refuse to run"
            warn(f'your opencode permissions would {what} team-guard (shell rule "{hit["resource"]}": {hit["effect"]}).\n'
                 f'Add this entry under "permission" > "bash" in {a.dest}/opencode.json, after your other bash rules '
                 f"(create the block if you have none):\n{SNIPPET}")
            break


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("render")
    for n in ("dist", "out", "config"):
        r.add_argument("--" + n, required=True)
    c = sub.add_parser("check")
    for n in ("dest", "dist"):
        c.add_argument("--" + n, required=True)
    a = p.parse_args()
    {"render": render, "check": check}[a.cmd](a)


if __name__ == "__main__":
    main()
