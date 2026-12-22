"""MaixCAM2 YOLO11 钢球视觉主循环。

逐帧热路径固定为：
取帧 -> NPU 推理 -> 候选选择 -> 滤波 -> 一次轴向映射。
绘制与 disp.show 按独立频率执行，不阻塞每一个识别/控制周期。
"""

from maix import app, camera, display, image, nn, time

from ball_position import (
    AdaptiveAlphaBetaFilter,
    AdaptiveBallScale,
    AxisTransform,
    validate_calibration,
)
from ball_selector import BallSelector, ball_geometry
from performance_stats import PerformanceStats
from calibration_store import axis_for_frame, load_calibration
from renderer import VisionRenderer
from serial_comm import SerialComm
from wireless_stream import WirelessWebStream
from config import (
    CONFIDENCE_FLOOR,
    DISPLAY_FPS_LIMIT,
    DRAW_AXIS_ENDPOINTS,
    DRAW_DIAGNOSTICS,
    DRAW_FULL_RULER,
    DRAW_PROJECTED_MARKER,
    DUAL_BUFFER_ENABLE,
    IOU_THRESHOLD,
    LENS_CORR_ENABLE,
    LENS_CORR_STRENGTH,
    MAX_CAMERA_FAILURES,
    MAX_DISPLAY_FAILURES,
    PERFORMANCE_REPORT_FRAMES,
    SCALE_CALIBRATED_BALL_DIAMETER_CM,
    SCALE_CALIBRATED_PX_PER_CM,
    SCALE_AVERAGE_GAP_RATIO,
    SCALE_DYNAMIC_ALPHA,
    SCALE_DYNAMIC_ONLY_GAP_RATIO,
    TARGET_CLASS_ID,
    TRACK_HOTSPOT_BOOST,
    TRACK_HOTSPOT_GROWTH_PX,
    TRACK_HOTSPOT_HOLD_FRAMES,
    TRACK_HOTSPOT_MIN_RADIUS_PX,
    TRACK_HOTSPOT_RADIUS_SCALE,
    WEB_STREAM_ENABLE,
    WEB_STREAM_SIGNALING_PORT,
    WEB_STREAM_STATE_INTERVAL_MS,
    WEB_STREAM_WEB_PORT,
    WEB_STREAM_WIFI_AUTO_CONNECT,
    WEB_STREAM_WIFI_NETWORKS,
    WEB_STREAM_WIFI_PASSWORD,
    WEB_STREAM_WIFI_SSID,
    WEB_STREAM_WIFI_TIMEOUT_S,
)


def _close_resource(resource, method_name, label):
    if resource is None:
        return
    method = getattr(resource, method_name, None)
    if method is None:
        return
    try:
        method()
    except Exception as exc:
        print("{} cleanup failed: {}".format(label, exc))


def _display_interval_ms(display_fps_limit):
    if display_fps_limit <= 0:
        return 0
    return max(1, int(round(1000.0 / float(display_fps_limit))))


def run_vision(model_path, device_class="maixcam2"):
    """初始化一次全部资源，然后运行低分配的正式视觉循环。"""
    detector = None
    cam = None
    disp = None
    wireless_stream = None
    try:
        if not hasattr(nn, "YOLO11"):
            raise RuntimeError("current MaixPy has no nn.YOLO11 API")

        print("loading YOLO11 model [{}]: {}".format(device_class, model_path))
        detector = nn.YOLO11(
            model=model_path,
            dual_buff=DUAL_BUFFER_ENABLE,
        )
        width = int(detector.input_width())
        height = int(detector.input_height())

        calibration = load_calibration()
        axis_start, axis_end = axis_for_frame(calibration, width, height)
        start_cm = calibration["axis_start_cm"]
        end_cm = calibration["axis_end_cm"]
        validate_calibration(
            axis_start,
            axis_end,
            start_cm,
            end_cm,
            width,
            height,
        )

        axis_transform = AxisTransform(
            axis_start,
            axis_end,
            start_cm,
            end_cm,
        )
        position_filter = AdaptiveAlphaBetaFilter()
        ball_selector = BallSelector(
            TARGET_CLASS_ID,
            hotspot_boost=TRACK_HOTSPOT_BOOST,
            hotspot_min_radius_px=TRACK_HOTSPOT_MIN_RADIUS_PX,
            hotspot_radius_scale=TRACK_HOTSPOT_RADIUS_SCALE,
            hotspot_growth_px=TRACK_HOTSPOT_GROWTH_PX,
            hotspot_hold_frames=TRACK_HOTSPOT_HOLD_FRAMES,
        )
        scale_tracker = AdaptiveBallScale(
            SCALE_CALIBRATED_PX_PER_CM,
            SCALE_CALIBRATED_BALL_DIAMETER_CM,
            alpha=SCALE_DYNAMIC_ALPHA,
            average_gap_ratio=SCALE_AVERAGE_GAP_RATIO,
            dynamic_only_gap_ratio=SCALE_DYNAMIC_ONLY_GAP_RATIO,
        )
        renderer = VisionRenderer(
            width,
            height,
            axis_transform,
            calibration,
            draw_full_ruler=DRAW_FULL_RULER,
            draw_axis_endpoints=DRAW_AXIS_ENDPOINTS,
            draw_projected_marker=DRAW_PROJECTED_MARKER,
            draw_diagnostics=DRAW_DIAGNOSTICS,
        )
        profiler = PerformanceStats(PERFORMANCE_REPORT_FRAMES)

        cam = camera.Camera(width, height, image.Format.FMT_RGB888)
        disp = display.Display()
        serial_comm = SerialComm()

        # 无线图传是可选旁路：失败时只打印原因，识别与50Hz串口继续运行。
        if WEB_STREAM_ENABLE:
            wireless_stream = WirelessWebStream(
                enabled=True,
                web_port=WEB_STREAM_WEB_PORT,
                signaling_port=WEB_STREAM_SIGNALING_PORT,
                state_interval_ms=WEB_STREAM_STATE_INTERVAL_MS,
                wifi_auto_connect=WEB_STREAM_WIFI_AUTO_CONNECT,
                wifi_ssid=WEB_STREAM_WIFI_SSID,
                wifi_password=WEB_STREAM_WIFI_PASSWORD,
                wifi_networks=WEB_STREAM_WIFI_NETWORKS,
                wifi_timeout_s=WEB_STREAM_WIFI_TIMEOUT_S,
            )
            try:
                wireless_stream.start(
                    cam,
                    width,
                    height,
                    axis_start,
                    axis_end,
                    start_cm,
                    end_cm,
                )
            except Exception as exc:
                print("wireless preview disabled; vision continues: {}".format(exc))
                wireless_stream.stop()
                wireless_stream = None

        # 缓存热路径方法和常量，避免逐帧重复属性解析。
        camera_read = cam.read
        detector_detect = detector.detect
        select_ball = ball_selector.select
        filter_update = position_filter.update
        filter_missing = position_filter.mark_missing
        transform_measure = axis_transform.measure_dynamic
        transform_velocity = axis_transform.velocity_cm_s
        render_frame = renderer.render
        display_show = disp.show
        serial_send_position = serial_comm.send_position
        wireless_update = (
            wireless_stream.update if wireless_stream is not None else None
        )
        confidence_floor = CONFIDENCE_FLOOR
        iou_threshold = IOU_THRESHOLD

        camera_failures = 0
        display_failures = 0
        display_enabled = True
        display_interval_ms = _display_interval_ms(DISPLAY_FPS_LIMIT)
        last_display_ms = None
        last_frame_ms = time.ticks_ms()
        smoothed_fps = 0.0

        print("YOLO11 fixed-axis vision start [{}]".format(device_class))
        print("model: {}".format(model_path))
        print(
            "input: {}x{} labels={} dual_buffer={} camera=RGB888".format(
                width,
                height,
                detector.labels,
                DUAL_BUFFER_ENABLE,
            )
        )
        print(
            "axis: {} -> {} maps {:.2f}cm -> {:.2f}cm".format(
                axis_start,
                axis_end,
                start_cm,
                end_cm,
            )
        )
        print(
            "YOLO diameter scale: {:.2f}px/cm, ball {:.2f}cm".format(
                SCALE_CALIBRATED_PX_PER_CM,
                SCALE_CALIBRATED_BALL_DIAMETER_CM,
            )
        )
        print(
            "display: {} fps; performance report: {} frames".format(
                DISPLAY_FPS_LIMIT if DISPLAY_FPS_LIMIT > 0 else "unlimited",
                PERFORMANCE_REPORT_FRAMES,
            )
        )

        while not app.need_exit():
            frame_start_ms = time.ticks_ms()
            try:
                img = camera_read()
            except Exception:
                camera_failures += 1
                if camera_failures >= MAX_CAMERA_FAILURES:
                    raise
                time.sleep_ms(10)
                continue

            capture_end_ms = time.ticks_ms()
            if img is None:
                camera_failures += 1
                if camera_failures >= MAX_CAMERA_FAILURES:
                    raise RuntimeError(
                        "camera returned empty frames repeatedly"
                    )
                time.sleep_ms(10)
                continue
            camera_failures = 0

            if LENS_CORR_ENABLE:
                img = img.lens_corr(strength=LENS_CORR_STRENGTH)

            inference_start_ms = time.ticks_ms()
            objects = detector_detect(
                img,
                conf_th=confidence_floor,
                iou_th=iou_threshold,
            ) or []
            inference_end_ms = time.ticks_ms()

            ball = select_ball(objects)
            measurement_ms = inference_end_ms
            ball_x = None
            ball_y = None
            projected_x = None
            projected_y = None
            position_cm = None
            velocity_cm_s = None
            axis_distance_px = None
            ball_radius_px = None
            pixels_per_cm = scale_tracker.current_px_per_cm
            score = None

            if ball is not None:
                geometry = ball_geometry(ball)
                if geometry is not None:
                    measured_x, measured_y, ball_radius_px, diameter_px = geometry
                    pixels_per_cm = scale_tracker.update(diameter_px)
                    ball_x, ball_y = filter_update(
                        measured_x,
                        measured_y,
                        measurement_ms,
                    )
                    (
                        position_cm,
                        _axis_ratio,
                        axis_distance_px,
                        projected_x,
                        projected_y,
                    ) = transform_measure(ball_x, ball_y, pixels_per_cm)
                    velocity_cm_s = transform_velocity(
                        position_filter.vx,
                        position_filter.vy,
                        pixels_per_cm,
                    )
                    score = float(ball.score)
                else:
                    filter_missing(measurement_ms)
            else:
                filter_missing(measurement_ms)

            # 每帧发送最终滤波后的物理量，显示帧率不会影响 MCU 控制输入。
            # 小球丢失时发送无效值，MCU 保持上一控制状态，不会停机。
            serial_send_position(position_cm, velocity_cm_s)

            process_end_ms = time.ticks_ms()
            frame_ms = process_end_ms - last_frame_ms
            last_frame_ms = process_end_ms
            if frame_ms > 0:
                instant_fps = 1000.0 / frame_ms
                if smoothed_fps == 0.0:
                    smoothed_fps = instant_fps
                else:
                    smoothed_fps = (
                        smoothed_fps * 0.90 + instant_fps * 0.10
                    )

            if wireless_update is not None:
                wireless_update(
                    position_cm,
                    velocity_cm_s,
                    ball_x,
                    ball_y,
                    ball_radius_px,
                    score,
                    smoothed_fps,
                    inference_end_ms - inference_start_ms,
                    pixels_per_cm,
                )

            should_display = display_enabled and (
                display_interval_ms == 0
                or last_display_ms is None
                or process_end_ms - last_display_ms
                >= display_interval_ms
            )
            draw_ms = 0
            show_ms = 0
            frame_end_ms = process_end_ms

            if should_display:
                draw_start_ms = process_end_ms
                render_frame(
                    img,
                    ball_x,
                    ball_y,
                    projected_x,
                    projected_y,
                    position_cm,
                    velocity_cm_s,
                    smoothed_fps,
                    inference_end_ms - inference_start_ms,
                    score,
                    axis_distance_px,
                    ball_radius_px,
                    pixels_per_cm,
                )
                draw_end_ms = time.ticks_ms()
                try:
                    display_show(img)
                    display_failures = 0
                except Exception as exc:
                    display_failures += 1
                    if display_failures == 1:
                        print("display frame failed: {}".format(exc))
                    if display_failures >= MAX_DISPLAY_FAILURES:
                        print(
                            "display disabled after {} failures; vision continues".format(
                                display_failures
                            )
                        )
                        _close_resource(disp, "close", "display")
                        disp = None
                        display_enabled = False
                frame_end_ms = time.ticks_ms()
                draw_ms = draw_end_ms - draw_start_ms
                show_ms = frame_end_ms - draw_end_ms
                last_display_ms = process_end_ms

            profiler.record(
                frame_end_ms,
                capture_end_ms - frame_start_ms,
                inference_end_ms - inference_start_ms,
                process_end_ms - inference_end_ms,
                draw_ms,
                show_ms,
                len(objects),
            )

            # 预留给后续控制器的稳定契约：
            # valid = position_cm is not None
            # position_cm, velocity_cm_s, measurement_ms
    finally:
        detector = None
        if wireless_stream is not None:
            wireless_stream.stop()
        _close_resource(cam, "close", "camera")
        _close_resource(disp, "close", "display")
