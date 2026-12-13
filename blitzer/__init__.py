"""Blitzer: vehicle detection, tracking and speed measurement.

Modules
-------
video       Reading video files (OpenCV with FFmpeg fallback), MP4 writer.
camera      Live input in a background thread, newest frame only.
overlay     Drawing masks, boxes and labels onto frames.
calibration Pixel-to-metre calibration of the road plane (homography).
speed       Speed per track from the calibrated ground point.
stabilize   Camera shake compensation for hand-held videos.
violations  Speed limit decisions, photos and CSV log (Phase 5, not built yet).
"""
