"""Compensate camera shake for hand-held videos.

Every frame is registered to the first frame with ORB features and a RANSAC
homography. Vehicles and the sky are masked so only the static scene counts.
Ground points are then mapped into first-frame pixels, which is where the
calibration was made. Not needed with a tripod or a fixed live camera.
"""
import cv2
import numpy as np


class Stabilizer:
    def __init__(self, features=2000, sky_fraction=0.15, min_inliers=40):
        self.orb = cv2.ORB_create(features)
        self.matcher = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
        self.sky_fraction = sky_fraction
        self.min_inliers = min_inliers
        self.reference = None
        self.last = np.eye(3)

    def _features(self, frame, boxes):
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        mask = np.full(gray.shape, 255, np.uint8)
        mask[:int(gray.shape[0] * self.sky_fraction)] = 0
        pad = 10
        for x1, y1, x2, y2 in boxes:
            mask[max(0, int(y1) - pad):int(y2) + pad, max(0, int(x1) - pad):int(x2) + pad] = 0
        return self.orb.detectAndCompute(gray, mask)

    def update(self, frame, boxes=()):
        """Homography from this frame's pixels to the first frame's pixels."""
        keypoints, descriptors = self._features(frame, boxes)
        if self.reference is None:
            self.reference = (keypoints, descriptors)
            return self.last
        if descriptors is None or self.reference[1] is None:
            return self.last
        matches = self.matcher.match(descriptors, self.reference[1])
        if len(matches) < self.min_inliers:
            return self.last
        src = np.float32([keypoints[m.queryIdx].pt for m in matches])
        dst = np.float32([self.reference[0][m.trainIdx].pt for m in matches])
        matrix, inliers = cv2.findHomography(src, dst, cv2.RANSAC, 2.0)
        if matrix is not None and inliers.sum() >= self.min_inliers:
            self.last = matrix
        return self.last

    @staticmethod
    def apply(matrix, points):
        pts = np.asarray(points, np.float64).reshape(-1, 1, 2)
        return cv2.perspectiveTransform(pts, matrix).reshape(-1, 2)
