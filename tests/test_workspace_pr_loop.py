"""The Coder Agents harness hands back instead of watching the open PR: its rendered instructions
carry the hand-back model and none of the watch text, while the other three harnesses keep it."""

import sys
import tempfile
import unittest
from pathlib import Path

from wslib import ROOT

sys.path.insert(0, str(ROOT))
import build  # noqa: E402

INSTRUCTION_FILE = {"claude-code": "CLAUDE.md", "codex": "AGENTS.md",
                    "opencode": "AGENTS.md", "coder-agents": "AGENTS.md"}


def render(harness):
    with tempfile.TemporaryDirectory() as out:
        build.build(harness, out)
        return (Path(out) / INSTRUCTION_FILE[harness]).read_text()


class TestPrLoopRendering(unittest.TestCase):

    def test_coder_agents_renders_the_hand_back_model(self):
        text = render("coder-agents")
        for needle in ("end your turn: never promise to watch it, poll in the background, or wait for events",
                       "one bounded sweep",
                       "### The open PR"):
            with self.subTest(needle=needle):
                self.assertIn(needle, text)
        for banned in ("keep watching", "Every 2 minutes", "Watch it (below)"):
            with self.subTest(banned=banned):
                self.assertNotIn(banned, text)

    def test_the_other_harnesses_keep_the_watch_model(self):
        for harness in ("claude-code", "codex", "opencode"):
            with self.subTest(harness=harness):
                text = render(harness)
                self.assertIn("keep watching it until it is merged or closed.", text)
                self.assertIn("Every 2 minutes poll", text)
                self.assertIn("Watch it (below) until it is merged.", text)


class TestPrLoopDocs(unittest.TestCase):

    def test_the_pr_loop_doc_pins_the_coder_agents_section_and_caps_line(self):
        text = (ROOT / "docs" / "pr-loop.md").read_text()
        self.assertIn("## Coder Agents", text)
        self.assertIn("Coder Agents: 10 fix pushes per PR; no waiting cap, since it sweeps once per ping.", text)


if __name__ == "__main__":
    unittest.main()
