"""Persist observation-derived IBH totals across device sessions."""

from math import isfinite


def _number(value: object) -> float | None:
    """Accept only finite nonnegative native counter values.

    Returns
    -------
    Valid native counter value, or None.

    """
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    try:
        result = float(value)
    except OverflowError:
        return None
    return result if isfinite(result) and result >= 0 else None


class IbhPersistentCounter:
    """Combine independent monotonic session counters without double counting."""

    def __init__(self) -> None:
        """Start without an observed total or session."""
        self.total: float | None = None
        self.session: str | None = None
        self.last_value: float | None = None

    def restore(self, data: object) -> None:
        """Restore the total and its corresponding session checkpoint."""
        if not isinstance(data, dict):
            return
        total = _number(data.get("total"))
        raw = _number(data.get("last_value"))
        session = data.get("session")
        if (
            total is not None
            and raw is not None
            and total >= raw
            and isinstance(session, str)
            and session
        ):
            self.total = total
            self.session = session
            self.last_value = raw

    def checkpoint(self) -> dict[str, float | str | None]:
        """Return native-unit values independent of HA display conversion.

        Returns
        -------
        Serializable native counter checkpoint.

        """
        return {
            "total": self.total,
            "session": self.session,
            "last_value": self.last_value,
        }

    def observe(self, session: object, value: object) -> bool:
        """Add a new sample, ignoring missing or backwards same-session values.

        Returns
        -------
        Whether the observation was accepted.

        """
        raw = _number(value)
        if not isinstance(session, str) or not session or raw is None:
            return False
        if session == self.session and self.last_value is not None:
            if raw < self.last_value:
                return False
            delta = raw - self.last_value
        else:
            delta = raw
        total = (self.total or 0.0) + delta
        if not isfinite(total):
            return False
        self.total = total
        self.session = session
        self.last_value = raw
        return True
