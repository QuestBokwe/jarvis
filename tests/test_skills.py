"""Contract for .claude/skills: frontmatter, no long dashes, and every script a skill names exists.
Standard library only. Run: python jarvis_cli.py test
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILLS = ROOT / ".claude" / "skills"
REVIEW = SKILLS / "tailor-application" / "review.md"
SCRIPT = re.compile(r"scripts/([a-zA-Z0-9_]+\.py)")
DASHES = {"\u2014": "em dash", "\u2013": "en dash"}


def folders():
    return sorted(p for p in SKILLS.iterdir() if p.is_dir())


def frontmatter(text):
    """Top-level `key: value` pairs between the opening and closing `---` lines. ValueError if either is missing."""
    lines = text.splitlines()
    if not lines or lines[0] != "---":
        raise ValueError("the first line must be ---")
    if "---" not in lines[1:]:
        raise ValueError("no closing ---")
    out = {}
    for line in lines[1:lines.index("---", 1)]:
        m = re.match(r"([A-Za-z][\w-]*):(?:\s+(.*))?$", line)
        if m:
            out[m[1]] = (m[2] or "").strip().strip("\"'").strip()
    return out


class SkillContract(unittest.TestCase):
    def texts(self):
        for p in [d / "SKILL.md" for d in folders()] + [REVIEW]:
            yield p.relative_to(ROOT).as_posix(), p.read_text(encoding="utf-8")

    def test_every_folder_has_a_skill_file(self):
        self.assertTrue(folders(), "no skills found")
        for d in folders():
            with self.subTest(skill=d.name):
                self.assertTrue((d / "SKILL.md").is_file())

    def test_frontmatter_name_and_description(self):
        for d in folders():
            with self.subTest(skill=d.name):
                fm = frontmatter((d / "SKILL.md").read_text(encoding="utf-8"))
                self.assertEqual(fm.get("name"), d.name)
                self.assertTrue(fm.get("description"), "description is empty or missing")

    def test_no_long_dashes(self):
        for name, text in self.texts():
            for n, line in enumerate(text.splitlines(), 1):
                for ch, label in DASHES.items():
                    self.assertNotIn(ch, line, f"{label} in {name}:{n}")

    def test_named_scripts_exist(self):
        found = 0
        for name, text in self.texts():
            for script in sorted(set(SCRIPT.findall(text))):
                found += 1
                with self.subTest(file=name, script=script):
                    self.assertTrue((ROOT / "scripts" / script).is_file(), f"{name} names scripts/{script}, which does not exist")
        self.assertTrue(found, "no script references found: is the pattern broken?")

    def test_docs_list_every_skill(self):
        for doc, start, end in [("README.md", "## Skills\n", "\n## "),
                                ("docs/USER_GUIDE.md", "**Skills** live in", "\n## ")]:
            text = (ROOT / doc).read_text(encoding="utf-8")
            self.assertIn(start, text, doc)
            listed = set(re.findall(r"`([a-z-]+)`", text.split(start, 1)[1].split(end, 1)[0]))
            for d in folders():
                with self.subTest(doc=doc, skill=d.name):
                    self.assertIn(d.name, listed)


class FrontmatterParser(unittest.TestCase):
    def test_reads_only_the_block(self):
        self.assertEqual(frontmatter("---\nname: a\ndescription: b: c\n---\nname: body\n"), {"name": "a", "description": "b: c"})

    def test_empty_value(self):
        self.assertEqual(frontmatter('---\nname: ""\ndescription:\n---\n'), {"name": "", "description": ""})

    def test_missing_fences(self):
        for bad in ["", "name: a\n---\n", "\n---\nname: a\n---\n", "---\nname: a\n"]:
            with self.subTest(text=bad), self.assertRaises(ValueError):
                frontmatter(bad)


if __name__ == "__main__":
    unittest.main()
