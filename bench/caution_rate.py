#!/usr/bin/env python3
"""How often does a verified memory carry a caution (an early check, unreachable code,
swallowed errors, decorator or base-class order, class options changed)?

Same replay as StaleBench. A caution never changes whether a memory is flagged,
so this measures only how much extra reading it asks for.

    python bench/caution_rate.py repo [repo ...]            # Python
    python bench/caution_rate.py --typescript repo [repo ...]
"""

import argparse
from pathlib import Path

import stalebench as sb

from cogni.detectors import check


def verified(anchor, tree) -> bool:
    return check(anchor, tree).trusted


def cautioned(anchor, tree) -> bool:
    verdict = check(anchor, tree)
    return verdict.trusted and bool(verdict.cautions)


def share(rows) -> str:
    kept = [r for r in rows if r["flag"]["verified"]]
    noted = sum(r["flag"]["cautioned"] for r in kept)
    return f"{noted} of {len(kept)} ({noted / max(1, len(kept)):.1%})"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("repos", nargs="+", type=Path)
    ap.add_argument("--typescript", action="store_true")
    args = ap.parse_args()
    if args.typescript:
        import stalebench_ts as language
    else:
        language = sb
    sb.DETECTORS.clear()
    sb.DETECTORS.update(verified=verified, cautioned=cautioned)

    rows = []
    for path in args.repos:
        got = language.run_repo(path, 8, [25, 100, 400], 25, 0)
        rows += got
        print(f"{path.name}: {share([r for r in got if r['style'] == 'exact'])}", flush=True)
    print("\nVerified memories that carried a caution:")
    for style in sb.CITATION_STYLES:
        print(f"  {style}: {share([r for r in rows if r['style'] == style])}")
    exact = [r for r in rows if r["style"] == "exact"]
    print("  by kind of claim, exact citations:")
    for kind in sorted({r["kind"] for r in exact}):
        print(f"    {kind}: {share([r for r in exact if r['kind'] == kind])}")


if __name__ == "__main__":
    main()
