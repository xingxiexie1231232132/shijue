import math
import pathlib
import sys
import unittest


PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from ball_position import (  # noqa: E402
    AdaptiveAlphaBetaFilter,
    AdaptiveBallScale,
    AxisTransform,
    MotionKinematics,
    position_from_pixel,
    project_onto_axis,
    validate_calibration,
    velocity_from_pixel,
)


class BallPositionTests(unittest.TestCase):
    def test_axis_center_is_zero(self):
        position, ratio, distance = position_from_pixel(
            (240.0, 80.0),
            (5.0, 80.0),
            (475.0, 80.0),
            -12.5,
            12.5,
        )
        self.assertAlmostEqual(position, 0.0)
        self.assertAlmostEqual(ratio, 0.5)
        self.assertAlmostEqual(distance, 0.0)

    def test_projection_supports_a_rotated_axis(self):
        ratio, distance = project_onto_axis((50.0, 60.0), (0.0, 0.0), (100.0, 100.0))
        self.assertAlmostEqual(ratio, 0.55)
        self.assertAlmostEqual(distance, math.sqrt(50.0), places=6)

    def test_pixel_velocity_converts_to_axis_velocity(self):
        velocity = velocity_from_pixel(
            47.0,
            0.0,
            (5.0, 80.0),
            (475.0, 80.0),
            -12.5,
            12.5,
        )
        self.assertAlmostEqual(velocity, 2.5)

    def test_filter_resets_after_missing_timeout(self):
        tracker = AdaptiveAlphaBetaFilter(reset_ms=250)
        tracker.update(100.0, 80.0, 0)
        tracker.mark_missing(249)
        self.assertIsNotNone(tracker.x)
        tracker.mark_missing(250)
        self.assertIsNone(tracker.x)

    def test_hybrid_scale_averages_small_gap_and_uses_dynamic_large_gap(self):
        nearby = AdaptiveBallScale(
            10.0,
            ball_diameter_cm=1.0,
            alpha=1.0,
            average_gap_ratio=0.08,
            dynamic_only_gap_ratio=0.15,
        )
        self.assertAlmostEqual(nearby.update(10.4), 10.2)

        transition = AdaptiveBallScale(
            10.0,
            ball_diameter_cm=1.0,
            alpha=1.0,
            average_gap_ratio=0.08,
            dynamic_only_gap_ratio=0.15,
        )
        self.assertAlmostEqual(transition.update(11.15), 10.8625)

        distant = AdaptiveBallScale(
            10.0,
            ball_diameter_cm=1.0,
            alpha=1.0,
            average_gap_ratio=0.08,
            dynamic_only_gap_ratio=0.15,
        )
        self.assertAlmostEqual(distant.update(12.0), 12.0)

    def test_velocity_uses_the_same_hybrid_scale_as_position(self):
        transform = AxisTransform((0.0, 0.0), (100.0, 0.0), -5.0, 5.0)
        self.assertAlmostEqual(transform.velocity_cm_s(20.0, 0.0, 12.5), 1.6)
    def test_motion_kinematics_reports_signed_acceleration_and_resets(self):
        motion = MotionKinematics(alpha=1.0, reset_ms=250)
        velocity, acceleration = motion.update(1.0, 0)
        self.assertEqual(velocity, 1.0)
        self.assertEqual(acceleration, 0.0)
        velocity, acceleration = motion.update(3.0, 100)
        self.assertEqual(velocity, 3.0)
        self.assertAlmostEqual(acceleration, 20.0)
        motion.mark_missing(350)
        self.assertIsNone(motion.last_velocity)

    def test_invalid_axis_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_calibration((5, 80), (480, 80), -12.5, 12.5, 480, 160)


if __name__ == "__main__":
    unittest.main()

