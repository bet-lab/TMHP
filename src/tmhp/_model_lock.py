"""One solve at a time per model object.

A solve keeps part of its state on the model while it runs (the superheat the
discharge control moves, the frost and room-air state of the point, the
borehole temperatures of a run), so two threads inside one model would read
each other's. The public methods that change that state therefore hold the
model's lock: a second thread waits for the first. Different models do not
wait for each other. The lock is re-entrant, because these methods call one
another. Two models whose own methods solve each other can wait for each other
for ever when two threads start from both ends; share neither of them. A
subclass that overrides such a method is protected inside its ``super()``
call only; :func:`serialized` on the override protects all of it.

A copy or a pickle of a model (:func:`state_between_solves`) waits for the
lock too: taken in the middle of a solve it would carry that solve's state
into another process. It gets a new, free lock. A shallow copy keeps the
original's lock, as it keeps the original's ground coupler and subsystems.

A process forked while another thread solves inherits the lock, held by a
thread it does not have, and the model as that solve had it. The child
refuses such a model instead of waiting for ever.
"""

from __future__ import annotations

import os
import threading
import weakref
from collections.abc import Callable
from functools import wraps
from typing import Any, cast

__all__ = ["model_lock", "serialized", "state_between_solves"]

_ATTRIBUTE = "_solve_lock"


class _SolveLock:
    """A re-entrant lock that pickles and deep-copies as a new one."""

    __slots__ = ("__weakref__", "_left_held", "_lock")

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._left_held = False
        _LOCKS.add(self)

    def __enter__(self) -> None:
        if self._left_held:
            raise RuntimeError(
                "this model was being solved in another thread when the process was forked, so its state is that of "
                "an unfinished solve: build the model in the new process, or fork while no thread solves it"
            )
        self._lock.acquire()

    def __exit__(self, *exc_info: object) -> None:
        self._lock.release()

    def __reduce__(self) -> tuple[type[_SolveLock], tuple[()]]:
        return (_SolveLock, ())

    def after_fork(self) -> None:
        """In the child: the lock is free or this thread's own, or its holder did not come along."""
        if self._lock.acquire(blocking=False):
            self._lock.release()
        else:
            self._left_held = True


_LOCKS: weakref.WeakSet[_SolveLock] = weakref.WeakSet()


def _after_fork_in_child() -> None:
    for lock in _LOCKS:
        lock.after_fork()


if hasattr(os, "register_at_fork"):  # not on Windows, which has no fork
    os.register_at_fork(after_in_child=_after_fork_in_child)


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


def state_between_solves(self: Any) -> Any:
    """The ``__getstate__`` of a model: its attributes as they are between two solves, for a copy or a pickle.

    The parts of the model go along as they are, so that a battery the caller holds beside its model is one battery in
    the copy too. A run sets anew what it changes inside a part, such as the history of the ground coupler.
    """
    with model_lock(self):
        state: Any = object.__getstate__(self)
        # A copy of the names, because they are read after the lock is free again.
        if isinstance(state, dict):
            return dict(state)
        attributes, slots = state  # of a subclass with slots
        return dict(attributes), slots
