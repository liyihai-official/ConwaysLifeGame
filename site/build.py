#!/usr/bin/env python3
"""Assemble the ConwayExtreme website into _site/ (Python standard library only).

    python3 site/build.py                 # page + data + source files
    python3 site/build.py --doxygen       # also the API reference under _site/api/
    python3 -m http.server -d _site 8000  # preview at http://localhost:8000

The page reads code excerpts from _site/code/ (copies of the sources) and the
Aurora measurements from _site/data/aurora.json (built from the analysis tables),
so what it shows always matches the repository. The GitHub Pages workflow runs
the same command.
"""
import argparse
import csv
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SITE = Path(__file__).resolve().parent
REPO = SITE.parent
PROJECT = REPO / "ConwaysLifeGame"
RESULTS = PROJECT / "results" / "Aurora"
TABLES = RESULTS / "analysis" / "tables"
REPO_URL = "https://github.com/liyihai-official/ConwaysLifeGame"

# Sources the page may show; paths relative to PROJECT.
CODE_GLOBS = ["*.cc", "CMakeLists.txt", "include/**/*.hpp", "include/**/*.inl",
              "src/**/*.cc", "tests/*.cc"]

# Doxygen settings layered over the project's Doxyfile, so it builds anywhere
# (no machine-specific DOT_PATH, no LaTeX/XML, no missing extra files).
DOXYGEN_OVERRIDES = """
PROJECT_BRIEF          = "Parallel 2D/3D Game of Life: C++20, MPI, OpenMP, SIMD"
INPUT                  = README.md conway2D.cc conway3D.cc include src tests/conway_correctness.cc
FILE_PATTERNS          = *.cc *.hpp *.inl *.md
RECURSIVE              = YES
IMAGE_PATH             = results/Aurora/analysis/figures
HTML_EXTRA_FILES       =
HTML_COLORSTYLE        = LIGHT
SOURCE_BROWSER         = YES
GENERATE_LATEX         = NO
GENERATE_XML           = NO
DOT_PATH               =
DIA_PATH               =
QUIET                  = YES
"""


def number(text):
    """CSV cell -> int, float or None (empty)."""
    if text is None or text == "":
        return None
    try:
        return int(text)
    except ValueError:
        try:
            return float(text)
        except ValueError:
            return text


def read_table(name, columns):
    path = TABLES / name
    with path.open(newline="") as handle:
        return [{c: number(row[c]) for c in columns} for row in csv.DictReader(handle)]


def read_checks():
    """Correctness checks run on Aurora before timing each process count."""
    status = {}
    for path in sorted((RESULTS / "conway").glob("checks_*.csv")):
        with path.open(newline="") as handle:
            for row in csv.DictReader(handle):
                status[int(row["np"])] = row["status"]
    return {"np": sorted(status), "passed": sum(s == "pass" for s in status.values()),
            "total": len(status)}


def build_data(out):
    data = {
        "platform": "Aurora (ALCF)",
        "strong": read_table("strong_scaling.csv", ["dim", "np", "nodes", "ppn", "reps", "t_median",
                                                     "cv_pct", "speedup", "efficiency", "gcups"]),
        "weak": read_table("weak_scaling.csv", ["dim", "np", "nodes", "ppn", "shape", "reps",
                                                 "t_median", "cv_pct", "efficiency", "gcups"]),
        "nodes": read_table("node_scaling.csv", ["scaling", "dim", "ppn", "nodes", "np",
                                                  "efficiency", "eff_intra", "eff_inter"]),
        "decomposition": read_table("decomposition.csv", ["scaling", "dim", "np", "dims",
                                                           "owned_max", "halo_pct", "inter_pct"]),
        "checks": read_checks(),
    }
    target = out / "data" / "aurora.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(data, separators=(",", ":")))
    return data


def copy_code(out):
    files = sorted({p for pattern in CODE_GLOBS for p in PROJECT.glob(pattern) if p.is_file()})
    for source in files:
        target = out / "code" / source.relative_to(PROJECT)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    return len(files)


def git_commit():
    sha = os.environ.get("GITHUB_SHA")
    if sha:
        return sha
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, check=True,
                              capture_output=True, text=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "master"


def build_doxygen(out):
    if shutil.which("doxygen") is None:
        sys.exit("doxygen not found: install doxygen and graphviz, or drop --doxygen")
    with tempfile.TemporaryDirectory() as tmp:
        config = (PROJECT / "Doxyfile").read_text() + DOXYGEN_OVERRIDES + \
            f"OUTPUT_DIRECTORY = {tmp}\nWARN_LOGFILE = {tmp}/warnings.log\n"
        subprocess.run(["doxygen", "-"], cwd=PROJECT, input=config, text=True, check=True)
        shutil.copytree(Path(tmp) / "html", out / "api")
        warnings = Path(tmp, "warnings.log")
        count = len(warnings.read_text().splitlines()) if warnings.exists() else 0
    linked = link_back_to_site(out / "api")
    print(f"  api/      Doxygen HTML ({count} warning lines, {linked} pages linked back to the site)")


# A cell added to Doxygen's title bar on every page, leading back to the website.
SITE_LINK = """<td id="site-links" style="text-align:right;padding:0 20px;white-space:nowrap;font-size:14px">
   <a href="../" style="font-weight:600">&larr; Project website</a>
   &nbsp;&middot;&nbsp;<a href="../?lang=zh" lang="zh-CN">中文网站</a>
  </td>"""


def link_back_to_site(api):
    """Put a link to the website in the title bar of each top-level Doxygen page."""
    linked = 0
    for page in api.glob("*.html"):
        html = page.read_text(encoding="utf-8")
        start = html.find('<td id="projectalign">')
        end = html.find("</td>", start)
        if start < 0 or end < 0 or 'id="site-links"' in html:
            continue
        end += len("</td>")
        page.write_text(html[:end] + "\n  " + SITE_LINK + html[end:], encoding="utf-8")
        linked += 1
    return linked


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=REPO / "_site")
    parser.add_argument("--doxygen", action="store_true", help="also build the API reference")
    args = parser.parse_args()
    out = args.out.resolve()

    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(SITE, out, ignore=shutil.ignore_patterns("build.py", "__pycache__", ".*"))
    if (REPO / "CNAME").exists():
        shutil.copy2(REPO / "CNAME", out / "CNAME")
    (out / ".nojekyll").touch()

    data = build_data(out)
    count = copy_code(out)
    meta = {"commit": git_commit(), "repo": REPO_URL, "project_dir": PROJECT.name,
            "built": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d"),
            "api": args.doxygen}
    (out / "data" / "meta.json").write_text(json.dumps(meta))

    print(f"Site in {out}")
    print(f"  data/     {len(data['strong'])} strong, {len(data['weak'])} weak points; "
          f"checks {data['checks']['passed']}/{data['checks']['total']}")
    print(f"  code/     {count} source files @ {meta['commit'][:7]}")
    if args.doxygen:
        build_doxygen(out)


if __name__ == "__main__":
    main()
