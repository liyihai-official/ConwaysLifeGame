#!/usr/bin/env python3
"""Assemble the Conways Life Game website into _site/ (Python standard library only).

    python3 site/build.py                 # page + data + source files
    python3 site/build.py --doxygen       # also the API reference: _site/api/ (English), _site/api/zh/ (Chinese)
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


def read_campaign():
    """Size of the measurement campaign, from the per-point table."""
    with (TABLES / "points.csv").open(newline="") as handle:
        points = list(csv.DictReader(handle))
    jobs = {job for p in points for job in p["jobs"].split()}
    reps = [int(p["reps"]) for p in points]
    cv = sorted(float(p["cv_pct"]) for p in points if int(p["reps"]) > 1)
    middle = len(cv) // 2
    return {"jobs": len(jobs), "runs": sum(reps), "reps": max(set(reps), key=reps.count),
            "cv_median": cv[middle] if len(cv) % 2 else (cv[middle - 1] + cv[middle]) / 2}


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
        "campaign": read_campaign(),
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


def run_doxygen(overrides, html_dir):
    """Run Doxygen over the project with extra settings; copy the HTML to html_dir."""
    with tempfile.TemporaryDirectory() as tmp:
        config = (PROJECT / "Doxyfile").read_text() + DOXYGEN_OVERRIDES + overrides(Path(tmp)) + \
            f"OUTPUT_DIRECTORY = {tmp}\nWARN_LOGFILE = {tmp}/warnings.log\n"
        subprocess.run(["doxygen", "-"], cwd=PROJECT, input=config, text=True, check=True)
        shutil.copytree(Path(tmp) / "html", html_dir)
        warnings = Path(tmp, "warnings.log")
        return len(warnings.read_text().splitlines()) if warnings.exists() else 0


def chinese_overrides(tmp):
    """Chinese interface, a Chinese main page, and doc comments translated on the
    fly by doxygen/zh_filter.py (the sources themselves are not changed)."""
    zh = tmp / "zh-input"
    zh.mkdir()
    for name in ("zh_filter.py", "comments_zh.json", "mainpage_zh.md"):
        shutil.copy2(SITE / "doxygen" / name, zh / name)
    python = sys.executable if sys.executable and " " not in sys.executable else "python3"
    return f"""
OUTPUT_LANGUAGE        = Chinese
PROJECT_BRIEF          = "并行 2D/3D 生命游戏：C++20、MPI、OpenMP、SIMD"
INPUT                  = {zh}/mainpage_zh.md conway2D.cc conway3D.cc include src tests/conway_correctness.cc
USE_MDFILE_AS_MAINPAGE = {zh}/mainpage_zh.md
INPUT_FILTER           = "{python} {zh}/zh_filter.py"
FILTER_SOURCE_FILES    = NO
"""


def build_doxygen(out):
    if shutil.which("doxygen") is None:
        sys.exit("doxygen not found: install doxygen and graphviz, or drop --doxygen")
    count = run_doxygen(lambda tmp: "", out / "api")
    count_zh = run_doxygen(chinese_overrides, out / "api" / "zh")
    linked = link_pages(out / "api", "en") + link_pages(out / "api" / "zh", "zh")
    print(f"  api/      Doxygen HTML, English ({count} warning lines)")
    print(f"  api/zh/   Doxygen HTML, Chinese ({count_zh} warning lines); {linked} pages with site and language links")


# A cell added to Doxygen's title bar on every page: back to the website, and
# the same page in the other language.
LINK_CELL = """<td id="site-links" style="text-align:right;padding:0 20px;white-space:nowrap;font-size:14px">
   <a href="{site}" style="font-weight:600">{back}</a>
   &nbsp;&middot;&nbsp;<a href="{other}" lang="{other_lang}">{other_label}</a>
  </td>"""
LINKS = {
    "en": dict(site="../", back="&larr; Project website", other_lang="zh-CN", other_label="中文文档"),
    "zh": dict(site="../../?lang=zh", back="&larr; 返回项目网站", other_lang="en", other_label="English"),
}


def link_pages(api, lang):
    """Add the link cell to the title bar of each top-level Doxygen page."""
    counterpart = api / "zh" if lang == "en" else api.parent
    prefix = "zh/" if lang == "en" else "../"
    linked = 0
    for page in api.glob("*.html"):
        html = page.read_text(encoding="utf-8")
        start = html.find('<td id="projectalign">')
        end = html.find("</td>", start)
        if start < 0 or end < 0 or 'id="site-links"' in html:
            continue
        end += len("</td>")
        other = page.name if (counterpart / page.name).exists() else "index.html"
        cell = LINK_CELL.format(other=prefix + other, **LINKS[lang])
        page.write_text(html[:end] + "\n  " + cell + html[end:], encoding="utf-8")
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
