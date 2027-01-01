# ABOUTME: Converts times between the time zone of this computer and other zones, for each year.
# ABOUTME: Windows itself knows the local time only from 1970 on.
from datetime import datetime, timedelta, timezone, tzinfo


def convert(moment: datetime, zone: tzinfo | None = None) -> datetime:
    """Like `moment.astimezone(zone)`. If the system does not know the local time, it is the one without summer time."""
    try:
        return moment.astimezone(zone)
    except OSError:
        # One of these months has no summer time, in the north or in the south.
        local = timezone(min(datetime(2001, month, 1).astimezone().utcoffset() or timedelta() for month in (1, 7)))
        return (moment if moment.tzinfo else moment.replace(tzinfo=local)).astimezone(zone or local)
