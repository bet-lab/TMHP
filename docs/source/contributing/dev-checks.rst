.. _dev-checks:

==================
Development checks
==================

Run the checks CI runs before you open a pull request. Run every command
from the repository root.

Run them all at once
====================

``scripts/ci-local.sh`` runs the lint, format, type and test steps of the
``tests`` workflow in order, the 3.12 coverage floor included, and ends with
a receipt: the commit, the Python version and each step's exit code. It
exits non-zero if any step failed. Add ``--docs`` to build the
documentation and check it in Chromium as well, and ``--no-sync`` to skip
installing the environment again.

.. code-block:: bash

   scripts/ci-local.sh
   scripts/ci-local.sh --docs

Lint, types and tests
=====================

CI runs Ruff and mypy on Python 3.12. The test matrix runs on Python
3.11 through 3.14 for main pushes and pull requests with changes beyond
the root license file. The tests include the FMU adapters and executable
documentation examples.

.. code-block:: bash

   uv sync --group dev --extra integrations --locked
   uv run ruff check src/tmhp tests scripts validation
   uv run ruff format --check src/tmhp tests scripts validation
   uv run mypy src/tmhp
   uv run pytest -q -n auto --dist loadgroup

On Python 3.12, CI runs pytest with coverage and requires 88 percent.

.. code-block:: bash

   COVERAGE_CORE=sysmon uv run pytest -q -n auto --dist loadgroup \
       --cov=tmhp --cov-report=term --cov-report=xml --cov-fail-under=88

Build the docs
==============

Use the CI data profile and treat Sphinx warnings as errors.

.. code-block:: bash

   uv sync --group docs --locked
   make -C docs html SPHINXOPTS="-W --keep-going" DOCS_DATA_PROFILE="ci" DOCS_FRESH_DATA=1

Open ``docs/build/html/index.html`` after the build. The hosted docs job
also checks the rendered pages at desktop and mobile sizes using
Chromium. To run the browser checks locally, install the browser through
the check script.

.. code-block:: bash

   uv run scripts/check_docs_ui.py --install chromium
