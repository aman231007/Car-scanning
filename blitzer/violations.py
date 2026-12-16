"""Speed limit decisions for the "Blitzerfoto".

A car counts as too fast when its measured pass speed is above the limit (the
same rule as the result table). Its red stretch runs from the first to the last
detected frame whose shown km/h is above the limit; if the live value never
crossed it, the whole measured stretch is used. The photo is taken in that
stretch where the car's box is largest, so the licence plate is as big as it
gets.
"""


def over_limit(kmh, limit):
    return kmh > limit


def over_stretch(samples, kmh, limit):
    """(from_s, to_s) while the car is too fast, or None if it keeps the limit.

    samples: [t_s, shown km/h, x1, y1, x2, y2] per detected frame.
    """
    if not over_limit(kmh, limit) or not samples:
        return None
    above = [s for s in samples if s[1] > limit] or samples
    return above[0][0], above[-1][0]


def blitz_sample(samples, stretch):
    """The sample inside `stretch` with the largest box (best licence plate)."""
    inside = [s for s in samples if stretch[0] <= s[0] <= stretch[1]] or samples
    return max(inside, key=lambda s: (s[4] - s[2]) * (s[5] - s[3]))
