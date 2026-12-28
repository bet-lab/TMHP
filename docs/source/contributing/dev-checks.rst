.. _dev-checks:

==================
Development checks
==================

Run the checks CI runs before you open a pull request. Run every command
from the repository root.

.. _run-them-all-at-once:

Run the local CI script
=======================

``scripts/ci-local.sh`` installs the environment and runs Ruff, the format
check, mypy and pytest, in that order; pytest runs with the coverage floor
of the Python 3.12 step of the ``tests`` workflow. It then prints the
commit, the Python version and each step's exit code, and exits non-zero
if any step failed. Add ``--docs`` to build the documentation and
check it in Chromium as well, and ``--no-sync`` to skip installing the
environment again.

.. code-block:: bash

   scripts/ci-local.sh
   scripts/ci-local.sh --docs

.. _lint-types-and-tests:

Run lint, type checks and tests
===============================

CI runs Ruff and mypy on Python 3.12.

.. code-block:: bash

   uv sync --group dev --extra integrations --locked
   uv run ruff check src/tmhp tests scripts validation
   uv run ruff format --check src/tmhp tests scripts validation
   uv run mypy src/tmhp

The test matrix runs on Python 3.12 through 3.14 for main pushes, monthly
runs, manual runs and releases. For a pull request, a job that runs only
there selects the versions from the changed files. Two kinds of pull
request run Python 3.12 and 3.14:

- Changes confined to the root README, changelog, third-party notices, the
  documentation tree ``docs/``, its UI checker, Python files and data
  fixtures under ``tests/`` and the root license. A change to the root
  license alone skips pytest.
- Edits of existing modules directly in ``src/tmhp/``, alone or with new or
  edited unit tests (``tests/test_*.py``), ``.rst`` and ``.md`` pages under
  ``docs/``, the README, the changelog and the third-party notices. None of
  the changed modules, tests and pages, nor the README, may contain code
  that depends on the Python version or on installed packages, such as
  ``sys.version_info`` or ``except ImportError``. Files whose name or
  folder points to such code or to CI, such as ``version``, ``fmu`` or
  ``integrations``, do not qualify.

All other pull requests run all three versions: for example those that
change dependencies, workflows, integrations, validation data or
unrecognized paths, that add, move or delete a module, or that combine
model code with any other file. If a pull request that ran two versions
breaks only Python 3.13, the run on ``main`` after the merge fails.

Each job first checks that the package imports with its runtime
dependencies alone. It then installs
the development group and the integrations extra again and checks that the
FMU tools import: the tests include the FMU adapters and executable
documentation examples, and some of them are skipped without those tools.

.. code-block:: bash

   uv sync --locked --no-dev
   uv run --no-dev python -c "from tmhp import AirSourceHeatPumpBoiler"
   uv sync --group dev --extra integrations --locked
   uv run --no-sync python -c "import fmpy, pythonfmu, pythonfmu3"
   uv run pytest -q -n auto --dist loadgroup

On Python 3.12, CI runs pytest with coverage and requires at least 88 %
coverage.

.. code-block:: bash

   COVERAGE_CORE=sysmon uv run pytest -q -n auto --dist loadgroup \
       --cov=tmhp --cov-report=term --cov-report=xml --cov-fail-under=88

Tag a version
=============

The third number rises with each version. The second rises instead when a
version adds a major feature or removes a deprecated name.

1. In ``CHANGELOG.md``, give the *Unreleased* section the number and the date
   and start a new one above it. Add the hash of the closed section to
   ``TAGGED_VERSIONS`` in ``tests/test_docs_alignment.py``.
2. Set the number in ``pyproject.toml`` and, with the date, in
   ``CITATION.cff``, and run ``uv lock``.
3. Merge this, tag the merge commit, such as ``v0.1.1``, and publish a GitHub
   release from the tag, which runs the tests again.
4. Set ``pyproject.toml`` to the next number with ``.dev0`` and run
   ``uv lock``.

A branch from before the tag puts its changelog entry into the closed section.
Move the entry up to *Unreleased* before you merge it.

Review dependency updates
=========================

Each month, Dependabot opens one pull request with uv updates and one with
updates of the workflow actions, for manual review.
Keep the lock and the CoolProp 7.2.0 reproduction constraint until a
reviewed change explains any effect on the published results. Each year,
review the Python 3.12 minimum against upstream support, wheel availability
and downstream users. Change the minimum, classifiers, lock, matrix and
installation guide together if the minimum moves.

Run **Scientific dependency regression** manually before accepting a
scientific update. It has no schedule. On Python 3.12 it checks
dependency consistency and reproduces every catalogue twice. The locked
environment is compared with the published CSVs. A fresh consumer install
selects the latest compatible stable packages, including CoolProp outside
the repository constraint, and compares with both sets of results using
the existing tolerances. Any difference fails the job. Inspect the
``catalogue-comparison`` artifact for exact versions, outputs and differences.
A failure is a reason to investigate before updating the lock.

A separate Python 3.15 preflight requires wheels for the locked runtime
dependencies and checks installation and import. Support remains verified
through Python 3.14 until the full suite passes on a newer interpreter.

Build the docs
==============

Use the CI data profile and treat Sphinx warnings as errors.

.. code-block:: bash

   uv sync --group docs --locked
   make -C docs html SPHINXOPTS="-W --keep-going" DOCS_DATA_PROFILE="ci" DOCS_FRESH_DATA=1

Open ``docs/build/html/index.html`` after the build.

Where the library changed, the build computes the numbers of the charts
again. It writes a data file only if a number in it moved by more than
the last digit it is printed with. Commit such a file with the change
that moved it: the hosted docs job compares the files after its own
build.

.. code-block:: bash

   git diff --exit-code -- docs/source/_static/data/figures

The hosted docs job also checks the rendered pages at desktop and mobile
sizes using Chromium. To run the browser checks locally, install the
browser through the check script.

.. code-block:: bash

   uv run scripts/check_docs_ui.py --install chromium

Change a figure
===============

Most figures are drawn in the browser from numbers the library computes.
None of those numbers is typed by hand.

- **A chart** (``.. chart::``) reads ``_static/data/figures/<name>.json``.
  ``scripts/data/figures/<name>.py`` computes that file, in most cases by
  running the code its page prints. After you change the library, that
  code or the script, run the command below. It computes the figures
  whose sources changed and writes the files whose numbers moved. Its
  first run in a clone, or the first docs build, computes every figure
  and takes about ten minutes.

  .. code-block:: bash

     uv run python -m scripts.data.figures

  The description of a chart for a screen reader (``:alt:``) is typed by
  hand. Write its figures with their units, and a value of a curve next
  to its place, as in "4.5 kW at −15 °C": ``tests/test_docs_figures.py``
  fails for a figure that the chart does not have, and reads two
  neighbouring figures without a comma between them as a point of a curve.
  It does not know which curve a sentence means, so a wrong figure that is
  another number of the chart passes. A figure from elsewhere, such as a
  setting of the run, goes into the table ``GIVEN`` there.

- **A line drawing** (``.. drawing::``) is an SVG file in
  ``docs/source/_drawings``, without colours or fonts of its own: the page
  gives it both. The cycle on the :doc:`quick start
  </getting-started/quickstart>` shows the run the page prints. If its
  states move, draw it again:

  .. code-block:: bash

     uv run python -m scripts.visualization.first_cycle

``make -C docs html`` computes outdated chart data before it builds.
