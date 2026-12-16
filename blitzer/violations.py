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


def blitz_sample(samples, stretch, size=None, margin=0.01):
    """The sample inside `stretch` with the largest box (best licence plate).

    With size=(width, height), boxes touching the image border are skipped:
    a car leaving the picture has its biggest box while its front (and plate)
    is already cut off.
    """
    inside = [s for s in samples if stretch[0] <= s[0] <= stretch[1]] or samples
    if size is not None:
        mx, my = size[0] * margin, size[1] * margin
        whole = [s for s in inside if s[2] > mx and s[3] > my and s[4] < size[0] - mx and s[5] < size[1] - my]
        if not whole:
            whole = [s for s in samples if s[2] > mx and s[3] > my and s[4] < size[0] - mx and s[5] < size[1] - my]
        inside = whole or inside
    return max(inside, key=lambda s: (s[4] - s[2]) * (s[5] - s[3]))
