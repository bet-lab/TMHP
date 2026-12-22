"""Write the figures' data files whose inputs changed since they were written.

uv run python -m scripts.data.figures              # the figures whose inputs changed
uv run python -m scripts.data.figures first-day    # this one, whether or not they did
"""

from __future__ import annotations

import argparse
import os
from concurrent.futures import ProcessPoolExecutor, as_completed

from scripts.data.figures import figure_names, is_current, write


def main() -> None:
    parser = argparse.ArgumentParser(description="Write the figures' data files whose inputs changed.")
    parser.add_argument("names", nargs="*", help="figures to write even if their inputs did not change")
    parser.add_argument("--jobs", type=int, default=min(4, os.cpu_count() or 1))
    options = parser.parse_args()
    known = figure_names()
    if unknown := sorted(set(options.names) - set(known)):
        parser.error(f"no such figure: {', '.join(unknown)}; there are {', '.join(known)}")
    due = options.names or [name for name in known if not is_current(name)]
    if not due:
        print(f"{len(known)} figure data files match their inputs")
        return
    # The workers inherit this: a progress bar per simulation would bury the lines below.
    os.environ.setdefault("TQDM_DISABLE", "1")
    with ProcessPoolExecutor(max_workers=max(1, min(options.jobs, len(due)))) as pool:
        for done in as_completed([pool.submit(write, name) for name in due]):
            print(done.result(), flush=True)


if __name__ == "__main__":
    main()
