"""Speed per tracked vehicle (Phase 3, not built yet).

Planned:
- Ground point per vehicle = bottom centre of the box (add y_offset first),
  mapped to metres with the calibration homography.
- History per track id: deque of (time, x_m, y_m) over the last 1 to 1.5 s.
- Time from frame number / fps for files, from the grab timestamp for live
  cameras; never from processing time.
- Speed from a linear fit over the window, median-smoothed; nothing shown
  before ~10 frames of track age; below ~3 km/h counts as standing.
"""
