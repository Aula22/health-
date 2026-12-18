"""One place to ask for the current date and time, so tests can set them."""
import datetime as dt


def today() -> dt.date:
    return utcnow().date()


def utcnow() -> dt.datetime:
    """Naive UTC time, the way every timestamp column stores it."""
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
