"""One place to ask for today's date, so tests can set it."""
import datetime as dt


def today() -> dt.date:
    return dt.datetime.now(dt.timezone.utc).date()
