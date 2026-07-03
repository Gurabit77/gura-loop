from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from gura_loop.skill_installer import install_repo_skill


class SkillInstallTests(unittest.TestCase):
    def test_install_repo_skill_to_destination(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            skill = root / "skills" / "gura-loop"
            skill.mkdir(parents=True)
            (skill / "SKILL.md").write_text(
                "---\nname: gura-loop\ndescription: Test skill\n---\n",
                encoding="utf-8",
            )
            dest = Path(tmp) / "dest"

            result = install_repo_skill(root, dest_root=dest)
            installed = dest / "gura-loop" / "SKILL.md"
            self.assertTrue(installed.exists())
            self.assertTrue(result["installed"])

            with self.assertRaises(FileExistsError):
                install_repo_skill(root, dest_root=dest)

            result = install_repo_skill(root, dest_root=dest, force=True)
            self.assertTrue(result["force"])


if __name__ == "__main__":
    unittest.main()

