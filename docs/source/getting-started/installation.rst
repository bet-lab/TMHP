============
Installation
============

Requirements
============

- Python **3.11 – 3.14**
- `uv <https://docs.astral.sh/uv/>`_ package manager

Clone and install
=================

.. code-block:: bash

   git clone https://github.com/bet-lab/TMHP.git
   cd TMHP
   uv sync --locked --no-dev
   uv run --no-dev python -c "from tmhp import AirSourceHeatPumpBoiler"

The ``--locked`` flag checks that ``uv.lock`` matches the project.
Use ``--no-dev`` with both ``sync`` and ``run`` for a runtime-only
environment. By default, uv includes the development group.

Optional dependency groups
==========================

Choose the group for the task. The docs job in CI includes the default
development tools and the docs group. The validation group adds tools
for reading manufacturer catalogues.

.. code-block:: bash

   uv sync --group dev --locked       # Ruff, mypy and pytest
   uv sync --group docs --locked      # development tools and Sphinx
   uv sync --all-groups --locked      # also includes validation tools

Optional integration extras
===========================

The core package does not install co-simulation runtimes by default. Add the
``integrations`` extra when you need the FMI FMU adapters:

.. code-block:: bash

   uv sync --locked --no-dev --extra integrations

This installs ``pythonfmu`` for FMI 2.0 export, ``pythonfmu3`` (1.x) for FMI 3.0
export, and ``fmpy`` for model-description validation and smoke simulation. Both
FMU adapters wrap ``AirSourceHeatPumpBoiler.step()`` but produce separate FMI
major-version artifacts. The EnergyPlus Python Plugin adapter does not have a
pip-installable extra because ``pyenergyplus`` is bundled with EnergyPlus
itself; run that adapter inside EnergyPlus's embedded Python or make the
EnergyPlus Python package visible through ``PythonPlugin:SearchPaths``. See
:doc:`../integrations/fmu` and :doc:`../integrations/energyplus-python` for the
simulator-specific wiring.

What's installed
================

The runtime install pulls in `CoolProp <http://www.coolprop.org>`_
for refrigerant thermodynamics, NumPy / SciPy for numerical work,
pandas for per-timestep result frames, and Matplotlib for plotting,
plus a few smaller libraries for the PV and ground-loop subsystems.
The project declares requirements in ``pyproject.toml`` and records the
resolved versions in ``uv.lock``.

Running the dev checks
======================

CI runs Ruff and mypy on Python 3.12. The test matrix runs on Python
3.11 through 3.14 for main pushes and pull requests with changes beyond
the root license file. The tests include the FMU adapters and executable
documentation examples. Run the checks from the repository root.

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

Building the docs locally
=========================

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
