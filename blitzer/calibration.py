"""Pixel-to-metre calibration of the road plane (Phase 2, not built yet).

Planned:
- calibrate.py lets you click 4 road points of a rectangle with known size,
  on a frame at the same --width as processing.
- cv2.findHomography maps image pixels to a top-down view in metres.
- Saved as calib/<video>.json with image points, world points, image width
  and the matrix; main.py loads it with --calib and checks the width.
"""
