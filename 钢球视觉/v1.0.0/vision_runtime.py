"""MaixCAM Pro YOLO11 钢球视觉主循环。

逐帧热路径固定为：
取帧 -> NPU 推理 -> 候选选择 -> 滤波 -> 一次轴向映射。
绘制与 disp.show 按独立频率执行，不阻塞每一个识别/控制周期。
"""

from maix import app, camera, display, image, nn, time

from ball_position import (
    AdaptiveAlphaBetaFilter,
    AdaptiveBallScale,
    AxisTransform,
    MotionKinematics,
    validate_calibration,
)
from ball_selector import BallSelector, ball_geometry
from performance_stats import PerformanceStats
from calibration_store import axis_for_frame, load_calibration
from renderer import VisionRenderer
from wireless_stream import WirelessVideo
from config import (
    CAMERA_FRAME_HEIGHT,
    CAMERA_FRAME_WIDTH,
    CENTER_ROI_INFERENCE,
    CENTER_ROI_SOURCE_HEIGHT,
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
    LOCAL_DISPLAY_ENABLE,
    MAX_CAMERA_FAILURES,
    MAX_DISPLAY_FAILURES,
    PERFORMANCE_REPORT_FRAMES,
    SCALE_AVERAGE_GAP_RATIO,
    SCALE_DYNAMIC_ALPHA,
    SCALE_DYNAMIC_ONLY_GAP_RATIO,
    TARGET_CLASS_ID,
    TRACK_HOTSPOT_BOOST,
    TRACK_HOTSPOT_GROWTH_PX,
    TRACK_HOTSPOT_HOLD_FRAMES,
    TRACK_HOTSPOT_MIN_RADIUS_PX,
    TRACK_HOTSPOT_RADIUS_SCALE,
    WIRELESS_START_AFTER_FIRST_FRAME,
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


def run_vision(model_path, device_class="maixcam-pro"):
    """初始化一次全部资源，然后运行低分配的正式视觉循环。"""
    detector = None
    cam = None
    disp = None
    streamer = None
    try:
        if not hasattr(nn, "YOLO11"):
            raise RuntimeError("current MaixPy has no nn.YOLO11 API")

        # Start the sensor before loading the network so ISP warm-up overlaps
        # model initialization and the first usable frame arrives sooner.
        cam = camera.Camera(
            CAMERA_FRAME_WIDTH,
            CAMERA_FRAME_HEIGHT,
            image.Format.FMT_RGB888,
        )
        # Reserve normal-mode VO/VB resources before loading YOLO11.
        # Device logs showed late Display creation failing with pool id -2.
        if LOCAL_DISPLAY_ENABLE:
            try:
                disp = display.Display()
                print("normal mode: local display reserved before model load")
            except Exception as exc:
                disp = None
                print(
                    "local display reservation failed; vision continues: {}".format(
                        exc
                    )
                )
        print("loading YOLO11 model [{}]: {}".format(device_class, model_path))
        detector = nn.YOLO11(
            model=model_path,
            dual_buff=DUAL_BUFFER_ENABLE,
        )
        model_width = int(detector.input_width())
        model_height = int(detector.input_height())
        width = int(CAMERA_FRAME_WIDTH)
        height = int(CAMERA_FRAME_HEIGHT)
        if model_width > width or model_height > height:
            raise RuntimeError(
                "model input {}x{} exceeds camera frame {}x{}".format(
                    model_width, model_height, width, height
                )
            )
        if CENTER_ROI_INFERENCE:
            roi_width = model_width
            roi_height = min(height, int(CENTER_ROI_SOURCE_HEIGHT))
            if roi_height <= 0:
                raise RuntimeError("central ROI height must be positive")
            roi_x = (width - roi_width) // 2
            roi_y = (height - roi_height) // 2
            roi_scale_x = model_width / float(roi_width)
            roi_scale_y = model_height / float(roi_height)
        else:
            roi_x = 0
            roi_y = 0
            roi_width = width
            roi_height = height
            roi_scale_x = 1.0
            roi_scale_y = 1.0
            if model_width != width or model_height != height:
                raise RuntimeError(
                    "full-frame inference requires matching camera/model sizes"
                )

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
        motion_kinematics = MotionKinematics()
        ball_selector = BallSelector(
            TARGET_CLASS_ID,
            hotspot_boost=TRACK_HOTSPOT_BOOST,
            hotspot_min_radius_px=TRACK_HOTSPOT_MIN_RADIUS_PX,
            hotspot_radius_scale=TRACK_HOTSPOT_RADIUS_SCALE,
            hotspot_growth_px=TRACK_HOTSPOT_GROWTH_PX,
            hotspot_hold_frames=TRACK_HOTSPOT_HOLD_FRAMES,
        )
        scale_tracker = AdaptiveBallScale(
            axis_transform.axis_length / abs(axis_transform.cm_span),
            calibration.get("ball_diameter_cm", 1.0),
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

        streamer = WirelessVideo(
            width,
            height,
            axis_start,
            axis_end,
            start_cm,
            end_cm,
            renderer.pipe_bounds,
            calibration.get("ruler_min_cm", -5.0),
            calibration.get("ruler_max_cm", 5.0),
            scale_tracker.current_px_per_cm,
        )
        wireless_started = False
        if not WIRELESS_START_AFTER_FIRST_FRAME:
            wireless_started = streamer.start(cam)
        if LENS_CORR_ENABLE and streamer.state["stream_active"]:
            print("warning: lens correction breaks raw WebRTC overlay mapping")
        # 缓存热路径方法和常量，避免逐帧重复属性解析。
        camera_read = cam.read
        detector_detect = detector.detect
        select_ball = ball_selector.select
        filter_update = position_filter.update
        filter_missing = position_filter.mark_missing
        kinematics_update = motion_kinematics.update
        kinematics_missing = motion_kinematics.mark_missing
        transform_measure = axis_transform.measure_dynamic
        transform_velocity = axis_transform.velocity_cm_s
        render_frame = renderer.render
        display_show = disp.show if disp is not None else None
        confidence_floor = CONFIDENCE_FLOOR
        iou_threshold = IOU_THRESHOLD

        camera_failures = 0
        display_failures = 0
        display_enabled = disp is not None
        display_faulted = LOCAL_DISPLAY_ENABLE and disp is None
        display_interval_ms = _display_interval_ms(DISPLAY_FPS_LIMIT)
        last_display_ms = None
        last_frame_ms = time.ticks_ms()
        smoothed_fps = 0.0
        first_frame_presented = False

        def start_wireless_after_first_frame():
            nonlocal wireless_started
            if wireless_started:
                return
            wireless_started = streamer.start(cam)

        def open_local_display():
            nonlocal disp, display_show, display_enabled
            nonlocal display_failures, display_faulted, last_display_ms
            if not LOCAL_DISPLAY_ENABLE or disp is not None or display_faulted:
                return
            try:
                disp = display.Display()
                display_show = disp.show
                display_enabled = True
                display_failures = 0
                last_display_ms = None
                print("normal mode: local display active")
            except Exception as exc:
                display_faulted = True
                print("local display start failed; vision continues: {}".format(exc))

        def close_local_display():
            nonlocal disp, display_show, display_enabled
            if disp is None:
                return
            _close_resource(disp, "close", "display")
            disp = None
            display_show = None
            display_enabled = False
            time.sleep_ms(60)
            print("stream mode: local display released")

        def resume_local_display():
            if LOCAL_DISPLAY_ENABLE and disp is None and not display_faulted:
                time.sleep_ms(60)
                open_local_display()


        print("YOLO11 fixed-axis vision start [{}]".format(device_class))
        print("model: {}".format(model_path))
        print(
            "camera: {}x{} center crop: ({},{}) {}x{} -> model {}x{} labels={} dual_buffer={} RGB888".format(
                width,
                height,
                roi_x,
                roi_y,
                roi_width,
                roi_height,
                model_width,
                model_height,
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
            "display: {} fps; performance report: {} frames".format(
                DISPLAY_FPS_LIMIT if DISPLAY_FPS_LIMIT > 0 else "unlimited",
                PERFORMANCE_REPORT_FRAMES,
            )
        )

        while not app.need_exit():
            # Apply webpage commands without letting stream failure stop YOLO.
            if streamer is not None:
                streamer.service(close_local_display, resume_local_display)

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

            if CENTER_ROI_INFERENCE:
                # MaixPy crop uses x, y, width, height. The full frame remains
                # available for local display and the WebRTC child channel.
                inference_img = img.crop(
                    roi_x,
                    roi_y,
                    roi_width,
                    roi_height,
                )
                if roi_width != model_width or roi_height != model_height:
                    inference_img = inference_img.resize(model_width, model_height)
            else:
                inference_img = img

            inference_start_ms = time.ticks_ms()
            objects = detector_detect(
                inference_img,
                conf_th=confidence_floor,
                iou_th=iou_threshold,
            ) or []
            inference_end_ms = time.ticks_ms()

            ball = select_ball(objects)
            measurement_ms = inference_end_ms
            ball_x = None
            ball_y = None
            draw_ball_x = None
            draw_ball_y = None
            projected_x = None
            projected_y = None
            position_cm = None
            velocity_cm_s = None
            acceleration_cm_s2 = None
            ball_radius_px = None
            pixels_per_cm = scale_tracker.current_px_per_cm
            score = None

            if ball is not None:
                geometry = ball_geometry(ball)
                if geometry is not None:
                    measured_x, measured_y, ball_radius_px, diameter_px = geometry
                    measured_x = measured_x / roi_scale_x + roi_x
                    measured_y = measured_y / roi_scale_y + roi_y
                    diameter_px /= roi_scale_x
                    ball_radius_px = 0.5 * diameter_px
                    # Raw observation is render-only; filtered coordinates remain control data.
                    draw_ball_x = measured_x
                    draw_ball_y = measured_y
                    pixels_per_cm = scale_tracker.update(diameter_px)
                    ball_x, ball_y = filter_update(
                        measured_x,
                        measured_y,
                        measurement_ms,
                    )
                    (
                        position_cm,
                        _axis_ratio,
                        _axis_distance_px,
                        projected_x,
                        projected_y,
                    ) = transform_measure(ball_x, ball_y, pixels_per_cm)
                    velocity_cm_s = transform_velocity(
                        position_filter.vx,
                        position_filter.vy,
                        pixels_per_cm,
                    )
                    velocity_cm_s, acceleration_cm_s2 = kinematics_update(
                        velocity_cm_s, measurement_ms
                    )
                    score = float(ball.score)
                else:
                    filter_missing(measurement_ms)
                    kinematics_missing(measurement_ms)
            else:
                filter_missing(measurement_ms)
                kinematics_missing(measurement_ms)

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

            streamer.publish(
                smoothed_fps,
                inference_end_ms - inference_start_ms,
                (draw_ball_x, draw_ball_y)
                if draw_ball_x is not None else None,
                ball_radius_px,
                position_cm,
                velocity_cm_s,
                acceleration_cm_s2,
                score,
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
                    draw_ball_x,
                    draw_ball_y,
                    projected_x,
                    projected_y,
                    position_cm,
                    velocity_cm_s,
                    acceleration_cm_s2,
                    smoothed_fps,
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
                        display_faulted = True
                        close_local_display()
                frame_end_ms = time.ticks_ms()
                draw_ms = draw_end_ms - draw_start_ms
                show_ms = frame_end_ms - draw_end_ms
                last_display_ms = process_end_ms
                if not first_frame_presented:
                    first_frame_presented = True
                    if WIRELESS_START_AFTER_FIRST_FRAME:
                        start_wireless_after_first_frame()

            # Headless fallback: never wait indefinitely for wireless control.
            if (
                WIRELESS_START_AFTER_FIRST_FRAME
                and not wireless_started
                and not display_enabled
            ):
                start_wireless_after_first_frame()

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
            # position_cm, velocity_cm_s, acceleration_cm_s2, measurement_ms
    finally:
        if streamer is not None:
            streamer.stop()
        detector = None
        _close_resource(cam, "close", "camera")
        _close_resource(disp, "close", "display")


