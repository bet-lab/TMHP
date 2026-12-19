"""Integration compatibility protocol: shared scenarios, same-commit reference, comparator and receipts.

Every host driver under ``tests/compat/hosts`` feeds the same scenario inputs to its importer, writes the
host's outputs to CSV, and judges them with ``python -m tests.compat check`` against a reference the same
commit computes in-process. See ``docs/source/integrations/compatibility.rst`` for the protocol.
"""
