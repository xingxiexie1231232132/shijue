import ast
import pathlib
import unittest


PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]


class DrawContractTests(unittest.TestCase):
    def test_ball_marker_is_integer_circle_cross_without_box(self):
        path = PROJECT_ROOT / "renderer.py"
        tree = ast.parse(path.read_text(encoding="utf-8"))
        function = next(
            node
            for node in tree.body
            if isinstance(node, ast.FunctionDef)
            and node.name == "draw_ball_reticle"
        )
        source = ast.unparse(function)
        self.assertIn("int(round(center_x))", source)
        self.assertIn("int(round(center_y))", source)
        self.assertIn("draw_circle", source)
        self.assertIn("draw_cross", source)
        self.assertNotIn("draw_line", source)
        self.assertNotIn("draw_rect", source)

    def test_formal_runtime_delegates_all_drawing(self):
        source = (PROJECT_ROOT / "vision_runtime.py").read_text(
            encoding="utf-8"
        )
        self.assertIn("VisionRenderer", source)
        self.assertIn("render_frame(", source)
        self.assertNotIn("img.draw_rect", source)
        self.assertNotIn("img.draw_line", source)
        self.assertNotIn("ball.x, ball.y, ball.w, ball.h", source)


    def test_normal_mode_draws_fps(self):
        source = (PROJECT_ROOT / "renderer.py").read_text(encoding="utf-8")
        self.assertIn('"FPS:{:.1f}"', source)
        self.assertIn("loop_fps", source)

if __name__ == "__main__":
    unittest.main()
