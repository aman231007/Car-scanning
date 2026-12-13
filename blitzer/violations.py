"""Speed limit decisions, "Blitzerfoto" and CSV log (Phase 5, not built yet).

Planned:
- --limit and --tolerance (German rule: 3 km/h up to 100 km/h, 3 % above).
- One decision per track, so a car is flashed only once.
- Crop of the car with timestamp, id and km/h as JPG in output/violations/.
- CSV row per car: id, class, entry/exit time, mean and max speed, violation.
"""
