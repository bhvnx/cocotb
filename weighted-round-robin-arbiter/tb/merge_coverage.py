#!/usr/bin/env python3
"""
Merge per-test coverage JSON files and print a combined report.

Each 'make TESTNAME=...' run writes  coverage_out/<TESTNAME>.json.
This script reads every file in that directory, groups them by the N
parameter they were run with, merges within each group, and prints one
report per group.

Usage (run from tb/):
    python merge_coverage.py                   # reads tb/coverage_out/
    python merge_coverage.py path/to/cov_dir   # custom directory
    python merge_coverage.py --N 4             # only the N=4 group
"""

import json
import pathlib
import sys
from collections import defaultdict

# Make tb/ importable so we can reuse WRRCoverageCollector + its report()
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from env.coverage import WRRCoverageCollector  # noqa: E402


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def load_files(cov_dir: pathlib.Path) -> list[tuple[pathlib.Path, dict]]:
    files = sorted(cov_dir.glob("*.json"))
    if not files:
        print(f"[merge_coverage] No JSON files found in {cov_dir}/")
        print("  Run at least one test first:  make TESTNAME=RST01Test")
        sys.exit(1)
    return [(f, json.loads(f.read_text())) for f in files]


def group_by_N(entries: list[tuple[pathlib.Path, dict]]) -> dict[int, list]:
    """Return {N_value: [(path, data), ...]} so we merge within matching N."""
    groups: dict[int, list] = defaultdict(list)
    for path, data in entries:
        groups[data.get("N", 32)].append((path, data))
    return dict(groups)


def merge_group(
    entries: list[tuple[pathlib.Path, dict]],
    N: int,
    priority_w: int,
) -> tuple[WRRCoverageCollector, list[str]]:
    """Merge all entries into one collector; return (collector, test_names)."""
    collector = WRRCoverageCollector(N=N, priority_w=priority_w)
    names: list[str] = []
    for _, data in entries:
        collector.merge_dict(data)
        names.append(data.get("test_name", "unknown"))
    return collector, names


def report_group(
    collector: WRRCoverageCollector,
    test_names: list[str],
    N: int,
) -> None:
    sep  = "=" * 72
    thin = "-" * 72
    print(sep)
    print(f"  MERGED COVERAGE REPORT  —  N={N}  (spec WRR-MAS-001)")
    print(sep)
    print(f"  Tests merged ({len(test_names)}):")
    for n in test_names:
        print(f"    • {n}")
    print(thin)
    print(collector.report())


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    # Parse minimal CLI args
    args = sys.argv[1:]
    filter_N: int | None = None
    cov_dir = pathlib.Path(__file__).parent / "coverage_out"

    i = 0
    while i < len(args):
        if args[i] == "--N" and i + 1 < len(args):
            filter_N = int(args[i + 1])
            i += 2
        else:
            cov_dir = pathlib.Path(args[i])
            i += 1

    entries = load_files(cov_dir)
    groups  = group_by_N(entries)

    if filter_N is not None:
        if filter_N not in groups:
            print(f"[merge_coverage] No files with N={filter_N} in {cov_dir}/")
            sys.exit(1)
        groups = {filter_N: groups[filter_N]}

    # Sort groups: primary (most files) first
    sorted_groups = sorted(groups.items(), key=lambda kv: -len(kv[1]))

    for N_val, grp_entries in sorted_groups:
        # Determine priority_w from the first file in this group
        priority_w = grp_entries[0][1].get("priority_w", 4)
        collector, test_names = merge_group(grp_entries, N_val, priority_w)
        report_group(collector, test_names, N_val)

    if len(sorted_groups) > 1:
        print()
        print("NOTE: Multiple N values found in coverage_out/.")
        print("      Each group above is merged independently.")
        print("      Use  --N <value>  to report a single group.")


if __name__ == "__main__":
    main()
