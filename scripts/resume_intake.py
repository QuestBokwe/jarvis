#!/usr/bin/env python3
"""Step 1 of onboarding: read the user's resume and set up data/.

  python scripts/resume_intake.py                 read the resume you put in the my-resume/ folder
  python scripts/resume_intake.py <file> [--force]  or give the file's path (.pdf, .docx, .md, .txt)

- Copies the sample files from examples/data into data/ (never overwrites).
- Writes the resume text to data/onboard/resume.txt for the onboard agents.
- Writes data/master_resume.md from it, unless one exists (--force replaces it; the old one is kept as
  master_resume.bak.md). Edit master_resume.md afterwards: every tailored resume is built only from it.
Nothing leaves this PC.
"""
import re
import shutil
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
ONBOARD = DATA / "onboard"
DROP = ROOT / "my-resume"  # the folder people put their resume in by hand
MAX_BYTES = 5_000_000
TYPES = (".pdf", ".docx", ".md", ".txt")
BULLET = re.compile(r"(?m)^[ \t]*[\x7f\u2022\u25cf\u25aa\u25a0\u25e6\u2023\u2043\u00b7\u27a2\u2713\u2714"
                    r"\uf0b7\uf0a7\uf076\uf0d8\uf0fc\uf02d*\u2013-]+[ \t]*(?=\S)")
SAMPLE_ONLY = {"master_resume.md", "profile.json"}  # written by onboarding, not copied from the samples


def pick(folder=None):
    """The resume in my-resume/: the newest readable file. Raises ValueError when there is none."""
    folder = Path(folder or DROP)
    files = [p for p in folder.glob("*") if p.is_file() and p.suffix.lower() in TYPES
             and p.name.lower() != "readme.md" and not p.name.startswith(("~$", "."))]  # ~$ = Word's lock file
    if not files:
        raise ValueError(f"no resume in {folder.name}/. Put your .pdf, .docx, .md or .txt file there, "
                         "or run: jarvis setup <path to your resume>")
    return max(files, key=lambda p: p.stat().st_mtime)


def read_pdf(path):
    from pypdf import PdfReader
    return "\n".join((p.extract_text() or "") for p in PdfReader(str(path)).pages)


def read_docx(path):
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with zipfile.ZipFile(path) as z:
        root = ElementTree.fromstring(z.read("word/document.xml"))
    lines = []
    for para in root.iter(ns + "p"):
        lines.append("".join(t.text or "" for t in para.iter(ns + "t")))
    return "\n".join(lines)


def read_resume(path):
    """-> plain text of the resume. Raises ValueError for a file it will not read."""
    path = Path(path)
    if not path.is_file():
        raise ValueError(f"{path} not found")
    if path.suffix.lower() not in TYPES:
        raise ValueError(f"use a {', '.join(TYPES)} file")
    if path.stat().st_size > MAX_BYTES:
        raise ValueError("file is over 5 MB")
    ext = path.suffix.lower()
    text = read_pdf(path) if ext == ".pdf" else read_docx(path) if ext == ".docx" else path.read_text(encoding="utf-8", errors="replace")
    # Bullets come out of PDFs and Word as many different symbols, some invisible (DEL, private-use glyphs):
    # make every one a plain "- " list item.
    text = BULLET.sub("- ", text)
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)
    text = re.sub(r"[ \t ]+", " ", text)
    text = re.sub(r"\n\s*\n\s*\n+", "\n\n", text).strip()
    if len(text) < 200:
        raise ValueError("found almost no text. A scanned (image) PDF cannot be read: export the resume as text or Word")
    return text


def seed(examples=None, data=None):
    """Copy sample files that do not exist yet. -> list of files copied."""
    examples, data = Path(examples or ROOT / "examples" / "data"), Path(data or DATA)
    out = []
    for src in examples.rglob("*"):
        rel = src.relative_to(examples)
        dst = data / rel
        if src.is_file() and not dst.exists() and rel.as_posix() not in SAMPLE_ONLY:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            out.append(rel.as_posix())
    return out


def to_markdown(text):
    """A first master_resume.md: the resume text as is, with short all-caps lines as headings."""
    out = []
    for line in text.splitlines():
        s = line.strip()
        if s and len(s) <= 40 and s.upper() == s and re.search(r"[A-Z]{3}", s):
            out.append(f"\n# {s}")
        else:
            out.append(s)
    return "\n".join(out).strip() + "\n"


def intake(path, force=False, data=None):
    data = Path(data or DATA)
    text = read_resume(path)
    copied = seed(data=data)
    (data / "onboard").mkdir(parents=True, exist_ok=True)
    (data / "onboard" / "resume.txt").write_text(text, encoding="utf-8")
    master = data / "master_resume.md"
    wrote = False
    if force and master.exists():
        shutil.copy2(master, data / "master_resume.bak.md")
    if force or not master.exists():
        master.write_text(to_markdown(text), encoding="utf-8")
        wrote = True
    profile = data / "profile.json"
    if not profile.exists():
        shutil.copy2(ROOT / "examples" / "data" / "profile.json", profile)
        copied.append("profile.json")
    return {"words": len(text.split()), "copied": copied, "master_written": wrote}


def main(argv):
    if argv and argv[0] in ("-h", "--help"):
        print(__doc__)
        return 1
    files = [a for a in argv if not a.startswith("--")]
    try:
        src = Path(files[0]) if files else pick()
        if not files:
            others = [p.name for p in DROP.glob("*") if p.is_file() and p.suffix.lower() in TYPES
                      and p.name.lower() != "readme.md" and p != src and not p.name.startswith(("~$", "."))]
            print(f"Using {DROP.name}/{src.name}" + (f" (newest; also there: {', '.join(others)})" if others else ""))
        res = intake(src, force="--force" in argv)
    except (ValueError, zipfile.BadZipFile, KeyError) as e:
        print(f"Could not read the resume: {e}")
        return 2
    except ImportError as e:
        print(f"A Python package is missing ({e.name}). From the jarvis folder, run: pip install -e .")
        return 2
    print(f"Read {res['words']} words into data/onboard/resume.txt.")
    print("Wrote data/master_resume.md: check it, every tailored resume uses only what is in it."
          if res["master_written"] else "Kept the existing data/master_resume.md (use --force to replace it).")
    if res["copied"]:
        print(f"Sample files added to data/: {', '.join(res['copied'])}")
    print("Next: jarvis onboard   (or open Claude here and say: onboard me)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
