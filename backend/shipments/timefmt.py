from django.utils import timezone


def fmt_dt(value, year=True):
    """A date and time for text we write on the server (alerts, timeline notes).
    Converted to the project's time zone and labelled, so '08:00 IST' is never shown as UTC."""
    return timezone.localtime(value).strftime('%d %b %Y, %H:%M %Z' if year else '%d %b, %H:%M %Z')
