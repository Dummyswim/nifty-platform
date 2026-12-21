"""Colour codes (those of pine.flow_candles) and candle shape names shared by zone_reader and the
GTI formulas; a leaf module so neither imports the other."""

BUY, SELL, OPERATOR, EXHAUST = 1, 2, 3, 4
HAMMER, STAR, DOJI = "hammer", "shooting star", "doji"
STRONG_DOJI, MASTER_DOJI, BELAN = "strong doji", "master doji", "belan"
DOJIS = frozenset({DOJI, STRONG_DOJI, MASTER_DOJI})  # read at a zone as a doji
