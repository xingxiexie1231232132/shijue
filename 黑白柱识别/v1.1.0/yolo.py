"""YOLO11 识别封装：模型未安装时安全空跑，装好后自动作为基本盘。

模型文件（.mud）放到 config.YOLO_MODEL 指定路径，labels 顺序需与训练时一致：
0=black, 1=white。模型缺失/加载失败只记录状态，不影响色块识别。
"""

import os

import config


COLOR_BY_LABEL = {"white": 1, "black": 2,
                  "白": 1, "黑": 2, "白柱": 1, "黑柱": 2}


class YoloDetector:
    def __init__(self, model_path=None, labels=None, enabled=None):
        self.model_path = model_path or config.YOLO_MODEL
        if model_path is None and not os.path.isfile(self.model_path):
            # 优先沿用已部署的新模型，板端未安装时使用项目携带的模型。
            self.model_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                           "models", os.path.basename(config.YOLO_MODEL))
        self.labels = list(labels or config.YOLO_LABELS)
        self.enabled = config.YOLO_ENABLED if enabled is None else bool(enabled)
        self.detector = None
        self.error = ""
        self.ready = False
        if not self.enabled:
            self.status = "off"
            return
        if not os.path.exists(self.model_path):
            self.status = "missing"
            return
        try:
            from maix import nn
            try:
                self.detector = nn.YOLO11(model=self.model_path, dual_buff=config.YOLO_DUAL_BUFF)
            except TypeError:
                self.detector = nn.YOLO11(model=self.model_path)
            model_labels = getattr(self.detector, "labels", None)
            if model_labels:
                self.labels = list(model_labels)
            self.ready = True
            self.status = "ready"
        except Exception as exc:  # 模型版本不匹配、算子不支持等
            self.error = str(exc)
            self.status = "error"

    def status_text(self):
        if self.status == "ready":
            return "YOLO 运行"
        if self.status == "missing":
            return "YOLO 待装"
        if self.status == "off":
            return "YOLO 关闭"
        return "YOLO 异常"

    def detect(self, frame):
        """返回统一格式的检测框；无模型时返回空列表，不抛异常。"""
        if not self.ready:
            return []
        try:
            objs = self.detector.detect(
                frame, conf_th=config.YOLO_CONF, iou_th=config.YOLO_IOU)
        except Exception as exc:
            self.error = str(exc)
            self.status = "error"
            return []
        self.status = "ready"
        self.error = ""
        out = []
        for obj in objs:
            try:
                class_id = int(obj.class_id)
                if not 0 <= class_id < len(self.labels):
                    continue
                label = self.labels[class_id]
                color = COLOR_BY_LABEL.get(str(label).lower())
                if color is None:
                    continue
                x, y = int(obj.x), int(obj.y)
                w, h = int(obj.w), int(obj.h)
                right = min(x + w, config.CAM_W)
                bottom = min(y + h, config.CAM_H)
                x, y = max(x, 0), max(y, 0)
                w, h = right - x, bottom - y
                if (w < 2 or h < config.FAR_MIN_H or w > config.CAM_W * config.MAX_WIDTH_RATIO
                        or h < w * config.MIN_ASPECT):
                    continue
                out.append({
                    "x": x, "y": y, "w": w, "h": h,
                    "cx": x + w / 2.0, "cy": y + h / 2.0,
                    "pixels": w * h,
                    "score": float(obj.score),
                    "color": color,
                    "source": "yolo",
                })
            except Exception:
                continue
        return out
