=======
Install
=======

Requirements
============

- Python **3.11 – 3.14**
- `Git <https://git-scm.com/>`_, which both ways of installing use to fetch
  the repository
- pip, to install into an environment you already have, or the
  `uv <https://docs.astral.sh/uv/>`_ package manager, to work in a clone of
  the repository

Install into an existing environment
====================================

TMHP is not on PyPI. Install it into an activated virtual environment from
the repository:

.. code-block:: bash

   python -m pip install "git+https://github.com/bet-lab/TMHP.git" "dartwork-mpl>=0.7.1,<0.8"
   python -c "from tmhp import AirSourceHeatPumpBoiler"

Keep the ``dartwork-mpl`` range. TMHP lists the package without a version,
so without the range pip keeps a release the environment already has, whatever
its version, and installs the newest release where there is none. The plots
need a release in the range: on the newest release a P–h or T–h diagram of an
operating point fails with
``AttributeError: module 'dartwork_mpl' has no attribute 'make_offset'``
(`issue #350 <https://github.com/bet-lab/TMHP/issues/350>`_). To build or run
the FMUs, add the ``integrations`` extra:

.. code-block:: bash

   python -m pip install "tmhp[integrations] @ git+https://github.com/bet-lab/TMHP.git" "dartwork-mpl>=0.7.1,<0.8"

Clone and install
=================

Work in a clone to run the examples and tests or to change the code.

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

To run the lint, type, test and documentation checks CI runs, see
:doc:`/contributing/dev-checks`.
