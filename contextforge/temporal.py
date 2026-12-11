"""Conservative parsing of user-stated UTC calendar periods."""

import calendar
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from .errors import InvalidInput

MONTHS = {name.casefold(): index for index, name in enumerate(calendar.month_name) if name}
MONTH = "|".join(MONTHS)
DATE = rf"(?:\d{{4}}-\d{{2}}-\d{{2}}|(?:{MONTH})\s+\d{{4}}|\d{{4}})"
REFERENCE = re.compile(
    rf"\b(?P<cue>expires? on|from|between|since|until|through|in|during|on|as of)\s+"
    rf"(?P<first>{DATE})(?![\d/-])(?:\s+(?P<join>to|through|until|and)\s+(?P<last>{DATE})(?![\d/-]))?\b",
    re.I,
)
MONTH_ONLY = re.compile(rf"\b(?:in|during|on|since|until|from|as of)\s+({MONTH})\b", re.I)
VAGUE = re.compile(
    r"\b(?:last|next|this)\s+(?:week|month|year|spring|summer|fall|autumn|winter)\b"
    r"|\b(?:recently|sometime|a while ago|back then|for now|yesterday|tomorrow)\b"
    r"|\b(?:in|during|since|until)\s+(?:spring|summer|fall|autumn|winter)\b"
    rf"|\b(?:before|after|around)\s+(?:(?:{MONTH})\b|{DATE}\b)"
    r"|\b(?:in|on|during|since|until|after|before|from)\s+"
    r"(?:\d{1,2}[/.-]\d{1,2}(?:[/.-]\d{2,4})?|\d{4}-\d{1,2}(?:-\d{1,2})?)\b",
    re.I,
)
HISTORICAL_CUE = r"\b(?:used to|formerly|previously|no longer|anymore)\b"
PAST_QUERY = re.compile(HISTORICAL_CUE, re.I)
PAST = re.compile(
    HISTORICAL_CUE + r"|\b(?:was my|were my|did i (?:prefer|like|use|live|work|want|plan|study))\b",
    re.I,
)
CHANGE = re.compile(
    r"\b(?:i|we)\s+(?:have\s+)?(?:switched|changed|moved)\b"
    r"|\b(?:i|we)\s+now\s+(?:prefer|like|dislike|use|live|study|work|want|plan|aim)\b"
    r"|\b(?:my|our)\s+[^.!?]+?\s+(?:is|are)\s+now\b"
    r"|\b(?:i|we)\s+(?:prefer|like|dislike|use|live|study|work|want|plan|aim)\b[^.!?]+\bnow\b",
    re.I,
)
NOW_CHANGE = re.compile(r"\bnow\b", re.I)
SPECULATIVE = re.compile(r"\b(?:if|maybe|might|perhaps|would)\b", re.I)
CORRECTION = re.compile(r"^(?:actually\b|correction\b|i meant\b|i was wrong\b)", re.I)


@dataclass(frozen=True)
class Period:
    mode: str = "current"
    start: str | None = None
    end: str | None = None
    month: int | None = None


def stamp(value):
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    try:
        return value.astimezone(UTC).isoformat(timespec="microseconds")
    except OverflowError:
        raise InvalidInput("Date is outside the supported UTC range") from None


def date_span(value):
    fields = value.casefold().split()
    if len(fields) == 2:
        month, year = MONTHS[fields[0]], int(fields[1])
    elif len(value) == 4:
        year = int(value)
        return stamp(datetime(year, 1, 1, tzinfo=UTC)), stamp(datetime(year + 1, 1, 1, tzinfo=UTC))
    else:
        start = datetime.fromisoformat(value).replace(tzinfo=UTC)
        return stamp(start), stamp(start + timedelta(days=1))
    return month_span(year, month)


def month_span(year, month):
    start = datetime(year, month, 1, tzinfo=UTC)
    if (year, month) == (9999, 12):
        return stamp(start), stamp(datetime.max.replace(tzinfo=UTC))
    return stamp(start), stamp(start + timedelta(days=calendar.monthrange(year, month)[1]))


def explicit_period(text, *, query=False):
    matches = list(REFERENCE.finditer(text))
    if len(matches) != 1:
        return Period("unresolved") if matches else None
    match = matches[0]
    remainder = REFERENCE.sub("", text)
    if VAGUE.search(remainder) or MONTH_ONLY.search(remainder):
        return Period("unresolved")
    cue, first, join, last = match.group("cue", "first", "join", "last")
    cue, join = cue.lower(), join and join.lower()
    try:
        start, end = date_span(first)
        if last:
            if cue not in ("from", "between") or (join == "and") != (cue == "between"):
                return Period("unresolved")
            last_start, last_end = date_span(last)
            end = last_start if join == "until" else last_end
        elif cue == "between" or (cue == "from" and not last and query):
            return Period("unresolved")
        elif cue in ("since", "from", "as of") and not query:
            end = None
        elif cue == "since":
            end = None
        elif cue in ("until", "through", "expire on", "expires on"):
            start, end = None, end if cue in ("through", "expire on", "expires on") else start
        if start and end and start >= end:
            return Period("unresolved")
    except (ValueError, OverflowError):
        return Period("unresolved")
    return Period("dated", start, end)


def fact_timing(text, recorded, *, explicit_update=False):
    period = explicit_period(text)
    change = explicit_update or bool(CHANGE.search(text))
    if (change or period) and SPECULATIVE.search(text):
        return None, None, "conditional temporal claim", False
    # A change "in January" has month precision. It cannot establish a transition instant.
    if period and period.mode == "dated":
        if change and PAST.search(text):
            return None, None, "multiple temporal claims", False
        reference = REFERENCE.search(text)
        boundary = bool(reference and re.fullmatch(r"\d{4}-\d{2}-\d{2}", reference["first"]))
        cue = reference["cue"].lower()
        if change and not (boundary and period.start):
            return None, None, "uncertain change date", False
        if not reference["last"] and (period.start is None or period.end is None):
            if not boundary and cue in ("since", "from", "as of", "until"):
                return None, None, "uncertain open-ended boundary", False
        end = None if change and cue in ("on", "in") else period.end
        return period.start, end, None, change
    if period or VAGUE.search(text) or MONTH_ONLY.search(text):
        return None, None, "unresolved temporal reference", False
    if change and NOW_CHANGE.search(text) and not PAST.search(text):
        return recorded, None, None, True
    if change or CORRECTION.search(text) or PAST.search(text):
        return None, None, "unresolved change or past period", False
    return None, None, None, False


def query_period(text):
    period = explicit_period(text, query=True)
    if period:
        return period
    if VAGUE.search(text):
        return Period("unresolved")
    months = list(MONTH_ONLY.finditer(text))
    if len(months) == 1 and months[0][0].split()[0].lower() in ("in", "during", "on"):
        return Period("month", month=MONTHS[months[0][1].lower()])
    if months:
        return Period("unresolved")
    if PAST_QUERY.search(text):
        return Period("past")
    return Period()


def month_matches(row, month, now):
    start = row["valid_from"]
    if not start or start > now:
        return ()
    year = int(start[:4])
    begin, end = month_span(year, month)
    if end <= start:
        if year >= int(now[:4]):
            return ()
        year += 1
        begin, end = month_span(year, month)
    until = min(row["valid_until"] or now, now)
    if begin >= until:
        return ()
    # Two matching years already show that the question needs clarification.
    return (year, year + 1) if year < int(until[:4]) and month_span(year + 1, month)[0] < until else (year,)


def eligible(row, period, now):
    if row["status"] not in {"active", "superseded"}:
        return False
    start, end = row["valid_from"], row["valid_until"]
    if period.mode == "current":
        return row["status"] == "active" and (not start or start <= now) and (not end or now < end)
    if period.mode == "past":
        return end is not None and end <= now
    if period.mode == "month":
        return bool(month_matches(row, period.month, now))
    if period.mode == "dated":
        # Open-ended facts can support a past query up through the request time.
        query_end = min(period.end or now, now)
        return bool(start and start < query_end
                    and (not period.start or period.start < query_end)
                    and (not end or not period.start or end > period.start))
    return False


def state(row, now):
    if row["status"] != "active":
        return row["status"]
    end = row["valid_until"]
    if end and end <= now:
        return "historical" if end <= row["created"] else "expired"
    if row["valid_from"] and row["valid_from"] > now:
        return "scheduled"
    return "active"
