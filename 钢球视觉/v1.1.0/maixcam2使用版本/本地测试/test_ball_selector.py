import pathlib
import sys
import unittest


PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from ball_selector import ball_geometry, select_ball  # noqa: E402


class FakeObject:
    def __init__(self, class_id, score):
        self.class_id = class_id
        self.score = score


class DetectionLogicTests(unittest.TestCase):
    def test_highest_confidence_target_wins(self):
        low = FakeObject(0, 0.01)
        high = FakeObject(0, 0.20)
        self.assertIs(select_ball([low, high], 0), high)

    def test_other_classes_are_ignored(self):
        other = FakeObject(1, 0.99)
        target = FakeObject(0, 0.02)
        self.assertIs(select_ball([other, target], 0), target)

    def test_none_allows_any_class(self):
        first = FakeObject(3, 0.1)
        second = FakeObject(4, 0.2)
        self.assertIs(select_ball([first, second], None), second)

    def test_empty_results_return_none(self):
        self.assertIsNone(select_ball([], 0))
        self.assertIsNone(select_ball(None, 0))


if __name__ == "__main__":
    unittest.main()
