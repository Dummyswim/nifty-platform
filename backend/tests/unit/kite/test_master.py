from datetime import date

from nifty.contracts import Instrument
from nifty.marketdata.kite.master import (
    COLUMNS,
    front_month_future,
    index_of,
    option_universe,
    parse_master,
)
from nifty.underlyings import get

ROWS = [
    # token, exch_token, symbol, name, ltp, expiry, strike, tick, lot, type, segment, exchange
    (256265, 1001, "NIFTY 50", "NIFTY 50", 0, "", 0, 0, 0, "EQ", "INDICES", "NSE"),
    (265, 1, "SENSEX", "SENSEX", 0, "", 0, 0, 0, "EQ", "INDICES", "BSE"),
    (266, 2, "SENSEX NEXT 30", "SENSEX NEXT 30", 0, "", 0, 0, 0, "EQ", "INDICES", "BSE"),
    (1, 11, "NIFTY26NOVFUT", "NIFTY", 0, "2026-11-24", 0, 0.1, 75, "FUT", "NFO-FUT", "NFO"),
    (2, 12, "NIFTY26NOV25000CE", "NIFTY", 0, "2026-11-24", 25000, 0.05, 75, "CE", "NFO-OPT", "NFO"),
    (3, 13, "SENSEX26NOVFUT", "SENSEX", 0, "2026-11-19", 0, 0.2, 20, "FUT", "BFO-FUT", "BFO"),
    (4, 14, "SENSEX26NOV80000PE", "SENSEX", 0, "2026-11-19", 80000, 0.05, 20, "PE", "BFO-OPT", "BFO"),
    (5, 15, "BANKNIFTY26NOV50000CE", "BANKNIFTY", 0, "2026-11-24", 50000, 0.05, 30, "CE", "NFO-OPT", "NFO"),
]  # fmt: skip


def master() -> list[Instrument]:
    lines = [",".join(COLUMNS)] + [",".join(str(c) for c in r) for r in ROWS]
    return parse_master("\n".join(lines) + "\n", "v1")


def test_keeps_registry_rows_only() -> None:
    ins = master()
    syms = {i.tradingsymbol for i in ins}
    assert len(ins) == 7 and "BANKNIFTY26NOV50000CE" not in syms
    pe = next(i for i in ins if i.tradingsymbol == "SENSEX26NOV80000PE")
    assert pe.underlying == "SENSEX" and pe.strike == 80000.0
    assert option_universe(ins, underlying="SENSEX") == [pe]
    assert len(option_universe(ins)) == 2


def test_index_of_and_front_month_per_underlying() -> None:
    ins = master()
    sx = index_of(ins, get("SENSEX"))
    assert sx and sx.instrument_id == "kite:BSE:SENSEX" and sx.tick_size is None
    nf = index_of(ins, get("NIFTY"))
    assert nf and nf.instrument_id == "kite:NSE:NIFTY 50"
    fut = front_month_future(ins, date(2026, 11, 1), get("NIFTY"))
    assert fut and fut.tradingsymbol == "NIFTY26NOVFUT"
    fut = front_month_future(ins, date(2026, 11, 1), get("SENSEX"))
    assert fut and fut.tradingsymbol == "SENSEX26NOVFUT"


def test_expiries_and_step_per_underlying() -> None:
    from nifty.marketdata.kite.master import expiries, strike_step

    extra = [
        (6, 16, "NIFTY26NOV25050CE", "NIFTY", 0, "2026-11-24", 25050, 0.05, 75, "CE", "NFO-OPT", "NFO"),
        (7, 17, "SENSEX26NOV80500PE", "SENSEX", 0, "2026-11-19", 80500, 0.05, 20, "PE", "BFO-OPT", "BFO"),
        (8, 18, "SENSEX26DEC80000PE", "SENSEX", 0, "2026-12-03", 80000, 0.05, 20, "PE", "BFO-OPT", "BFO"),
    ]  # fmt: skip
    lines = [",".join(COLUMNS)] + [",".join(str(c) for c in r) for r in [*ROWS, *extra]]
    ins = parse_master("\n".join(lines) + "\n")
    assert expiries(ins, "CE", "NIFTY") == [date(2026, 11, 24)]
    assert expiries(ins, "PE", "SENSEX") == [date(2026, 11, 19), date(2026, 12, 3)]
    assert strike_step(ins, date(2026, 11, 24), "NIFTY") == 50.0
    assert strike_step(ins, date(2026, 11, 19), "SENSEX") == 500.0


def test_master_keeps_listed_stocks_only() -> None:
    stocks = [
        (9, 19, "TCS", "TATA CONSULTANCY", 0, "", 0, 0.1, 1, "EQ", "NSE", "NSE"),
        (10, 20, "WIPRO", "WIPRO", 0, "", 0, 0.01, 1, "EQ", "NSE", "NSE"),
        (11, 21, "TCS", "TATA CONSULTANCY", 0, "", 0, 0.05, 1, "EQ", "BSE", "BSE"),
    ]  # fmt: skip
    text = "\n".join([",".join(COLUMNS)] + [",".join(str(c) for c in r) for r in [*ROWS, *stocks]])
    eq = [i for i in parse_master(text + "\n", stocks=["TCS"]) if i.instrument_type == "EQ"]
    assert [i.instrument_id for i in eq] == ["kite:NSE:TCS"]
    assert eq[0].underlying is None and eq[0].provider_token == 9
    assert not [i for i in parse_master(text + "\n") if i.instrument_type == "EQ"]
