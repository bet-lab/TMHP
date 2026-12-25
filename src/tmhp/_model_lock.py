"""One solve at a time per model object.

A solve keeps part of its state on the model while it runs (the superheat the
discharge control moves, the frost and room-air state of the point, the
borehole temperatures of a run), so two threads inside one model would read
each other's. The public methods that change that state therefore hold the
model's lock: a second thread waits for the first. Different models do not
wait for each other. The lock is re-entrant, because these methods call one
another.

The lock is made at the first call and lives in the model's ``__dict__``. It
pickles and deep-copies as a new, free lock, so a model still goes to another
process. A shallow copy keeps the original's lock, as it keeps the
original's ground coupler and subsystems.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from functools import wraps
from typing import Any, cast

__all__ = ["model_lock", "serialized"]

_ATTRIBUTE = "_solve_lock"


class _SolveLock:
    """A re-entrant lock that pickles and deep-copies as a new one."""

    __slots__ = ("_lock",)

    def __init__(self) -> None:
        self._lock = threading.RLock()

    def __enter__(self) -> None:
        self._lock.acquire()

    def __exit__(self, *exc_info: object) -> None:
        self._lock.release()

    def __reduce__(self) -> tuple[type[_SolveLock], tuple[()]]:
        return (_SolveLock, ())


def model_lock(model: Any) -> _SolveLock:
    """The lock of ``model``, made on first use; hold it with ``with``."""
    attributes = model.__dict__
    lock = attributes.get(_ATTRIBUTE)
    if lock is None:
        lock = attributes.setdefault(_ATTRIBUTE, _SolveLock())  # atomic: two first calls get the same lock
    return cast(_SolveLock, lock)


def serialized[F: Callable[..., Any]](method: F) -> F:
    """Decorate a public model method that changes the model: it holds :func:`model_lock` while it runs.

    Outermost decorator. ``__wrapped__`` stays the undecorated method, as
    under the other decorators.
    """

    @wraps(method)
    def wrapped(self: Any, *args: Any, **kwargs: Any) -> Any:
        with model_lock(self):
            return method(self, *args, **kwargs)

    wrapped.__wrapped__ = getattr(method, "__wrapped__", method)  # type: ignore[attr-defined]
    return cast(F, wrapped)
