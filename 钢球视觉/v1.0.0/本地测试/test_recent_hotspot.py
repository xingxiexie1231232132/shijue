import pathlib
import sys
import unittest


PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from ball_selector import BallSelector  # noqa: E402


class FakeObject:
    def __init__(self, score, x, y, class_id=0, w=10, h=10):
        self.class_id = class_id
        self.score = score
        self.x = x
        self.y = y
        self.w = w
        self.h = h


class RecentHotspotTests(unittest.TestCase):
    def test_weaker_nearby_candidate_beats_distant_candidate(self):
        selector = BallSelector(0, hotspot_boost=0.30)
        seed = FakeObject(0.80, 100, 50)
        nearby = FakeObject(0.18, 105, 51)
        distant = FakeObject(0.40, 220, 50)
        self.assertIs(selector.select([seed]), seed)
        self.assertIs(selector.select([distant, nearby]), nearby)

    def test_hotspot_survives_short_detection_loss(self):
        selector = BallSelector(0, hotspot_boost=0.30, hotspot_hold_frames=2)
        seed = FakeObject(0.80, 100, 50)
        nearby = FakeObject(0.18, 105, 51)
        distant = FakeObject(0.40, 220, 50)
        selector.select([seed])
        selector.select([])
        selector.select([])
        self.assertIs(selector.select([distant, nearby]), nearby)

    def test_hotspot_expires_after_hold_window(self):
        selector = BallSelector(0, hotspot_boost=0.30, hotspot_hold_frames=2)
        selector.select([FakeObject(0.80, 100, 50)])
        selector.select([])
        selector.select([])
        selector.select([])
        nearby = FakeObject(0.18, 105, 51)
        distant = FakeObject(0.40, 220, 50)
        self.assertIs(selector.select([distant, nearby]), distant)

    def test_last_position_handles_direction_reversal(self):
        selector = BallSelector(0, hotspot_boost=0.30)
        selector.select([FakeObject(0.80, 100, 50)])
        selector.select([FakeObject(0.80, 112, 50)])
        reversed_candidate = FakeObject(0.18, 103, 50)
        distant = FakeObject(0.40, 220, 50)
        self.assertIs(selector.select([distant, reversed_candidate]), reversed_candidate)


if __name__ == "__main__":
    unittest.main()
