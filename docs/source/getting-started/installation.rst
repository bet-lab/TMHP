=======
Install
=======

Requirements
============

- Python **3.12 – 3.14**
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

   python -m pip install "git+https://github.com/bet-lab/TMHP.git"
   python -c "from tmhp import AirSourceHeatPumpBoiler"

The compressor plots and Mollier diagrams are drawn with dartwork-mpl, which
pip installs with TMHP. To build or run the FMUs, add the ``integrations``
extra:

.. code-block:: bash

   python -m pip install "tmhp[integrations] @ git+https://github.com/bet-lab/TMHP.git"

Fix or update the version
=========================

The commands above install the current main branch. To keep one version for a
study, name its tag or a commit after an ``@``:

.. code-block:: bash

   python -m pip install "git+https://github.com/bet-lab/TMHP.git@v0.1.0"

pip does not replace an installed copy that has the same version number, not
even with ``--upgrade``. All commits before ``v0.1.0`` have the number 0.1.0,
and all commits between two later tags share one. Where a copy is already
installed, replace it with the command below. Without the ``@v0.1.0`` it
updates a copy of the main branch.

.. code-block:: bash

   python -m pip install --force-reinstall --no-deps "git+https://github.com/bet-lab/TMHP.git@v0.1.0"

If the new version needs other packages, run ``python -m pip uninstall tmhp``
and install it again. Do not leave out ``--no-deps`` instead: pip would then
update every package TMHP needs, and another CoolProp changes results.

``python -m pip freeze`` prints the commit of the installed copy. With your
results, give the version if you installed a tag and this commit otherwise:
any version can change results, and the
`changelog <https://github.com/bet-lab/TMHP/blob/main/CHANGELOG.md>`_ names
each change. The README lists the
`paper to cite <https://github.com/bet-lab/TMHP#cite>`_.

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

TMHP uses `CoolProp <http://www.coolprop.org>`_ for refrigerant properties.
To reproduce the published catalogue results, use CoolProp 7.2.0. The
repository pins this version for uv. With pip, add ``"coolprop==7.2.0"`` to
the install command. Other versions can change the predictions.

The runtime install also includes NumPy and SciPy for numerical work,
pandas for per-timestep result frames, Matplotlib for plotting and
libraries for the PV and ground-loop subsystems.
The project declares requirements in ``pyproject.toml`` and records the
resolved versions in ``uv.lock``.

To run the lint, type, test and documentation checks CI runs, see
:doc:`/contributing/dev-checks`.
