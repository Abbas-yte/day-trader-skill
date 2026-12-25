"""Instrument profiles: which clock a symbol trades on, and which Yahoo ticker
answers for it.

The equity profile is the default and is built from the calling tool's own NYSE
calendar, so the US-equity path is unchanged. The gold profile covers spot
XAUUSD (Yahoo: XAUUSD=X) and COMEX futures (GC=F): a 24/5 market, of which this
pack watches the liquid New York window, 08:00 to 17:00 ET, with CME's three
metals closures a year (New Year's Day, Good Friday, Christmas Day).

Two things the gold profile does not pretend to do: it does not watch the
Sunday 18:00 ET reopen or the overnight session, and it does not model CME's
early closes on half days. Both are named in the tool's output so a plan is
never quietly wrong about when it can be filled.

Each skill folder ships its own copy of this file, because the folders install
one at a time; tests/test_instruments.py fails if the copies drift apart.
"""

import datetime

EQUITY = "equity"
GOLD = "xauusd"
KINDS = (EQUITY, GOLD)

# CME metals full closures. Metals stay open on the other US holidays, which is
# why this is not the NYSE list: an NYSE holiday is a normal gold day.
CME_GOLD_CLOSED = {
    "2026-01-01": "New Year's Day",
    "2026-04-03": "Good Friday",
    "2026-12-25": "Christmas Day",
    "2027-01-01": "New Year's Day",
    "2027-03-26": "Good Friday",
    "2027-12-24": "Christmas Day (observed)",
}
GOLD_CALENDAR_YEARS = (2026, 2027)

# the tickers people type, and the Yahoo ticker each one maps to
SPOT_TICKERS = {
    "XAUUSD": "XAUUSD=X",
    "XAU": "XAUUSD=X",
    "XAGUSD": "XAGUSD=X",
    "XAG": "XAGUSD=X",
}
FUTURES_TICKERS = {
    "GC=F": "GC=F",
    "GC": "GC=F",
    "MGC=F": "MGC=F",
    "SI=F": "SI=F",
    "SI": "SI=F",
}
GOLD_TICKERS = {}
GOLD_TICKERS.update(SPOT_TICKERS)
GOLD_TICKERS.update(FUTURES_TICKERS)
GOLD_CANONICAL = {"XAU": "XAUUSD", "XAUUSD=X": "XAUUSD", "XAG": "XAGUSD", "XAGUSD=X": "XAGUSD",
                  "GC": "GC=F", "SI": "SI=F", "MGC=F": "MGC=F"}

GOLD_OPEN = datetime.time(8, 0)
GOLD_CLOSE = datetime.time(17, 0)
GOLD_LIMITS = {"no_entries_before": "08:30", "no_entries_after": "16:30", "flat_by": "16:45"}
GOLD_NOTE = ("gold trades 18:00 to 17:00 ET from Sunday evening; this watches the New York "
             "window 08:00 to 17:00, where the volume is, and is flat before the 17:00 break")


class Profile(object):
    """One instrument's clock: its session, its closures and its Yahoo ticker."""

    def __init__(self, kind, subject, venue, open_time, close_time, holidays, early_close,
                 calendar_years, tickers=None, early_time=None, limits=None, note="",
                 calendar_note="check nyse.com for this date"):
        self.kind = kind
        self.subject = subject          # "the NYSE" / "gold's New York session"
        self.venue = venue              # "NYSE" / "CME metals"
        self.open = open_time
        self.close = close_time
        self.holidays = dict(holidays)
        self.early_close = dict(early_close)
        self.early_time = early_time
        self.calendar_years = tuple(calendar_years)
        self.tickers = dict(tickers or {})
        self.limits = dict(limits or {})
        self.note = note
        self.calendar_note = calendar_note

    # ---------------------------------------------------------------- clock

    def with_session(self, open_time=None, close_time=None):
        """A copy on a different clock (--session-open / --session-close)."""
        return Profile(self.kind, self.subject, self.venue, open_time or self.open,
                       close_time or self.close, self.holidays, self.early_close,
                       self.calendar_years, self.tickers, self.early_time, self.limits,
                       self.note, self.calendar_note)

    def trading_day(self, d):
        """(is_trading_day, reason). Weekends and this market's holiday list."""
        if d.weekday() >= 5:
            return False, "weekend"
        name = self.holidays.get(d.isoformat())
        if name:
            return False, "%s holiday: %s" % (self.venue, name)
        return True, ""

    def session(self, d):
        """(open_time, close_time) in New York time, or None if closed all day."""
        ok, _ = self.trading_day(d)
        if not ok:
            return None
        close = self.close
        if self.early_time and d.isoformat() in self.early_close:
            close = self.early_time
        return self.open, close

    def next_open(self, d):
        nd = d + datetime.timedelta(days=1)
        for _ in range(15):
            if self.session(nd):
                return "%s %s" % (nd.isoformat(), self.open.strftime("%H:%M"))
            nd += datetime.timedelta(days=1)
        return None

    def closed_reason(self, why):
        """The sentence a tool uses when the market is shut."""
        if self.kind == EQUITY:
            return "the NYSE is closed today (%s)" % why
        return "gold does not trade today (%s)" % why

    # ---------------------------------------------------------------- symbol

    def ticker(self, sym):
        """The Yahoo ticker for a symbol on this market."""
        sym = str(sym).upper()
        if sym in self.tickers:
            return self.tickers[sym]
        return sym.replace(".", "-")

    def canonical(self, sym):
        sym = str(sym).upper()
        return GOLD_CANONICAL.get(sym, sym) if self.kind == GOLD else sym


def equity(holidays, early_close, calendar_years, open_time, close_time, early_time=None):
    """The US-equity profile, from the calling tool's own NYSE calendar."""
    return Profile(kind=EQUITY, subject="the NYSE", venue="NYSE", open_time=open_time,
                   close_time=close_time, holidays=holidays, early_close=early_close,
                   calendar_years=calendar_years, early_time=early_time,
                   calendar_note="check nyse.com for this date")


def gold(open_time=GOLD_OPEN, close_time=GOLD_CLOSE):
    """Spot gold and COMEX futures: the New York window of a 24/5 market."""
    return Profile(kind=GOLD, subject="gold's New York session", venue="CME metals",
                   open_time=open_time, close_time=close_time, holidays=CME_GOLD_CLOSED,
                   early_close={}, calendar_years=GOLD_CALENDAR_YEARS, tickers=GOLD_TICKERS,
                   limits=GOLD_LIMITS, note=GOLD_NOTE, calendar_note="check cmegroup.com for this date")


def is_gold(sym):
    return str(sym).upper() in GOLD_TICKERS


def for_symbol(sym, override="auto", equity_profile=None, open_time=None, close_time=None):
    """The profile for `sym`.

    override: "auto" (a gold ticker gets the gold clock, everything else the
    NYSE), "equity", or "xauusd". open_time/close_time move the session.
    """
    if override in (None, "", "auto"):
        kind = GOLD if is_gold(sym) else EQUITY
    elif override in KINDS:
        kind = override
    else:
        raise ValueError("instrument is auto, equity or xauusd, not %r" % (override,))
    if kind == GOLD:
        return gold(open_time or GOLD_OPEN, close_time or GOLD_CLOSE)
    if equity_profile is None:
        raise ValueError("the equity profile needs the calling tool's NYSE calendar")
    if open_time or close_time:
        return equity_profile.with_session(open_time, close_time)
    return equity_profile


def describe_note(profile):
    """One line for a report, or "" for plain US equities."""
    if profile.kind == EQUITY:
        return ""
    return ("Instrument: %s on %s, session %s to %s New York. %s."
            % (profile.kind.upper(), profile.venue, profile.open.strftime("%H:%M"),
               profile.close.strftime("%H:%M"), profile.note))
