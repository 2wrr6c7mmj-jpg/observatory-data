"""Every workflow step that publishes with tools/push_retry.sh gives git an identity the rebase can use.

push_retry.sh rebases the local commits onto the newest main; the rebase makes new commits, so a committer identity
has to be in the environment (or git config), not only on the ``git -c ... commit`` line. collect.yml had it only on
that line, and its publish failed every time main had moved during the run (2026-12-04, 2026-12-07).
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
IDENTITY = re.compile(r"GIT_COMMITTER_NAME=|git config user\.name|GIT_CONFIG_GLOBAL")


def push_steps(text: str):
    """The run blocks (split at '- name:' / '- uses:') that call push_retry.sh."""
    for block in re.split(r"\n\s*- (?:name|uses):", text):
        code = "\n".join(l for l in block.splitlines() if not l.lstrip().startswith("#"))
        if re.search(r"bash\s+tools/push_retry\.sh", code):
            yield code


class PushIdentityTest(unittest.TestCase):
    def test_every_push_step_sets_a_committer_identity(self):
        missing = []
        for wf in sorted(WORKFLOWS.glob("*.yml")):
            for block in push_steps(wf.read_text(encoding="utf-8")):
                if not IDENTITY.search(block):
                    missing.append(f"{wf.name}: {block.strip().splitlines()[0][:60]}")
        self.assertEqual(missing, [], "push_retry.sh の rebase に要る committer の名乗りが無い段")


if __name__ == "__main__":
    unittest.main()
