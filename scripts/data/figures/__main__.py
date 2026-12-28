"""Compute the figures whose sources changed, and write the data files that no longer hold their numbers.

uv run python -m scripts.data.figures              # the figures whose sources changed
uv run python -m scripts.data.figures first-day    # this one, whether or not they did
"""

from __future__ import annotations

import argparse
import os
from concurrent.futures import ProcessPoolExecutor, as_completed

from scripts.data.figures import figure_names, is_current, record, write


def main() -> None:
    parser = argparse.ArgumentParser(description="Compute the figures whose sources changed.")
    parser.add_argument("names", nargs="*", help="figures to compute even if their sources did not change")
    parser.add_argument("--jobs", type=int, default=min(4, os.cpu_count() or 1))
    options = parser.parse_args()
    known = figure_names()
    if unknown := sorted(set(options.names) - set(known)):
        parser.error(f"no such figure: {', '.join(unknown)}; there are {', '.join(known)}")
    due = options.names or [name for name in known if not is_current(name)]
    if not due:
        print(f"{len(known)} figure data files hold what the library gives")
        return
    # The workers inherit this: a progress bar per simulation would bury the lines below.
    os.environ.setdefault("TQDM_DISABLE", "1")
    with ProcessPoolExecutor(max_workers=max(1, min(options.jobs, len(due)))) as pool:
        jobs = {pool.submit(write, name): name for name in due}
        for done in as_completed(jobs):
            print(done.result(), flush=True)
            record(jobs[done])


if __name__ == "__main__":
    main()
