"""低开销的视觉循环分段性能统计。"""


class PerformanceStats:
    """累计多帧后一次性打印，避免逐帧日志拖慢循环。"""

    __slots__ = (
        "report_frames",
        "frames",
        "display_frames",
        "window_start_ms",
        "capture_total",
        "inference_total",
        "process_total",
        "draw_total",
        "show_total",
        "candidate_total",
    )

    def __init__(self, report_frames=0):
        self.report_frames = max(0, int(report_frames))
        self._reset(None)

    def _reset(self, now_ms):
        self.frames = 0
        self.display_frames = 0
        self.window_start_ms = now_ms
        self.capture_total = 0
        self.inference_total = 0
        self.process_total = 0
        self.draw_total = 0
        self.show_total = 0
        self.candidate_total = 0

    def record(
        self,
        now_ms,
        capture_ms,
        inference_ms,
        process_ms,
        draw_ms,
        show_ms,
        candidate_count,
    ):
        if self.report_frames <= 0:
            return

        if self.window_start_ms is None:
            self.window_start_ms = now_ms

        self.frames += 1
        self.capture_total += capture_ms
        self.inference_total += inference_ms
        self.process_total += process_ms
        self.draw_total += draw_ms
        self.show_total += show_ms
        self.candidate_total += candidate_count
        if draw_ms or show_ms:
            self.display_frames += 1

        if self.frames < self.report_frames:
            return

        elapsed_ms = max(1, now_ms - self.window_start_ms)
        frame_count = self.frames
        shown = self.display_frames
        display_divisor = shown if shown else 1
        print(
            (
                "PERF fps={:.1f} capture={:.2f}ms infer={:.2f}ms "
                "process={:.2f}ms draw={:.2f}ms show={:.2f}ms "
                "candidates={:.1f} display={}/{}"
            ).format(
                frame_count * 1000.0 / elapsed_ms,
                self.capture_total / frame_count,
                self.inference_total / frame_count,
                self.process_total / frame_count,
                self.draw_total / display_divisor,
                self.show_total / display_divisor,
                self.candidate_total / frame_count,
                shown,
                frame_count,
            )
        )
        self._reset(now_ms)
