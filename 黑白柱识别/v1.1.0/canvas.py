"""绘图抽象层：同一套 UI 代码同时跑在 MaixCAM2 和电脑预览上。"""

import config


def text_width(text, size):
    width = 0.0
    for ch in text:
        width += size if ord(ch) >= 0x2E80 else size * 0.56
    return width


class Canvas:
    font_ok = False
    lang = "en"

    def label(self, zh, en):
        return zh if self.lang == "zh" else en

    def text_width(self, text, size=14):
        return text_width(text, size)

    def fill_rect(self, x, y, w, h, color):
        raise NotImplementedError

    def stroke_rect(self, x, y, w, h, color, thickness=1):
        raise NotImplementedError

    def line(self, x1, y1, x2, y2, color, thickness=1):
        raise NotImplementedError

    def circle(self, x, y, r, color, thickness=1):
        raise NotImplementedError

    def image(self, img, x, y, w, h):
        raise NotImplementedError

    def text(self, x, y, text, size=14, color=config.COLOR_TEXT,
             align="left", valign="top"):
        raise NotImplementedError

    def text_center(self, cx, cy, text, size=14, color=config.COLOR_TEXT):
        self.text(cx, cy, text, size, color, align="center", valign="middle")


class MaixCanvas(Canvas):
    def __init__(self, width=config.SCREEN_W, height=config.SCREEN_H):
        from maix import image as mimg
        self.mimg = mimg
        self.img = mimg.Image(width, height, mimg.Format.FMT_RGB888)
        self.img.clear()
        self.fonts = {}
        self._text_mode = None
        self.font_ok = False
        for size in (11, 12, 14, 16, 18, 22, 28):
            for path in config.FONT_CANDIDATES:
                name = "cjk%d" % size
                try:
                    try:
                        mimg.load_font(name, path, size)
                        base = size
                    except TypeError:
                        mimg.load_font(name, path)
                        base = 32
                except Exception:
                    continue
                self.fonts[size] = (name, base)
                self.font_ok = True
                break
        self.lang = "zh" if self.font_ok else "en"

    def _font_for(self, size):
        if not self.fonts:
            return None, size
        best = min(self.fonts.keys(), key=lambda s: abs(s - size))
        return self.fonts[best]

    def _c(self, color):
        if isinstance(color, (tuple, list)):
            try:
                return self.mimg.Color.from_rgb(int(color[0]), int(color[1]),
                                                int(color[2]))
            except Exception:
                return color
        return color

    def fill_rect(self, x, y, w, h, color):
        self.img.draw_rect(int(x), int(y), int(w), int(h), self._c(color), -1)

    def stroke_rect(self, x, y, w, h, color, thickness=1):
        self.img.draw_rect(int(x), int(y), int(w), int(h), self._c(color),
                           thickness)

    def line(self, x1, y1, x2, y2, color, thickness=1):
        self.img.draw_line(int(x1), int(y1), int(x2), int(y2), self._c(color),
                           thickness)

    def circle(self, x, y, r, color, thickness=1):
        self.img.draw_circle(int(x), int(y), int(r), self._c(color), thickness)

    def image(self, img, x, y, w, h):
        if img is None:
            return
        try:
            small = img.resize(int(w), int(h))
        except Exception:
            return
        try:
            self.img.draw_image(int(x), int(y), small)
        except Exception:
            try:
                self.img.draw_image(small, int(x), int(y))
            except Exception:
                pass

    def text(self, x, y, text, size=14, color=config.COLOR_TEXT,
             align="left", valign="top"):
        if not text:
            return
        w = text_width(text, size)
        if align == "center":
            x -= w / 2.0
        elif align == "right":
            x -= w
        if valign == "middle":
            y -= size / 2.0
        elif valign == "bottom":
            y -= size
        name, base_size = self._font_for(size)
        scale = max(0.5, size / float(base_size))
        color = self._c(color)
        if name is not None:
            self._draw_text(int(x), int(y), text, color, scale, name)
        else:
            try:
                self.img.draw_string(int(x), int(y), text, color)
            except TypeError:
                self.img.draw_string(int(x), int(y), text, color, 1)

    def _draw_text(self, x, y, text, color, scale, name):
        """兼容不同 MaixPy 版本的 draw_string 参数顺序。"""
        calls = (
            lambda: self.img.draw_string(x, y, text, color, scale=scale,
                                         font=name),
            lambda: self.img.draw_string(x, y, text, color, scale, 1, name),
            lambda: self.img.draw_string(x, y, text, color, scale, name),
            lambda: self.img.draw_string(x, y, text, color, scale),
            lambda: self.img.draw_string(x, y, text, color),
        )
        if self._text_mode is not None:
            try:
                calls[self._text_mode]()
                return
            except Exception:
                self._text_mode = None
        for i, call in enumerate(calls):
            try:
                call()
                self._text_mode = i
                return
            except Exception:
                continue


class PILCanvas(Canvas):
    def __init__(self, width=config.SCREEN_W, height=config.SCREEN_H):
        from PIL import Image, ImageDraw, ImageFont
        self._Image = Image
        self._ImageDraw = ImageDraw
        self._ImageFont = ImageFont
        self.img = Image.new("RGB", (width, height), config.COLOR_BG)
        self.draw = ImageDraw.Draw(self.img)
        self._fonts = {}
        self.font_ok = True
        self.lang = "zh"
        self.path_regular = "C:/Windows/Fonts/msyh.ttc"
        self.path_bold = "C:/Windows/Fonts/msyhbd.ttc"

    def _font(self, size, bold=False):
        key = (size, bold)
        if key not in self._fonts:
            path = self.path_bold if bold else self.path_regular
            try:
                self._fonts[key] = self._ImageFont.truetype(path, size)
            except Exception:
                self._fonts[key] = self._ImageFont.load_default()
        return self._fonts[key]

    def fill_rect(self, x, y, w, h, color):
        self.draw.rectangle([int(x), int(y), int(x + w - 1), int(y + h - 1)],
                            fill=color)

    def stroke_rect(self, x, y, w, h, color, thickness=1):
        self.draw.rectangle([int(x), int(y), int(x + w - 1), int(y + h - 1)],
                            outline=color, width=thickness)

    def line(self, x1, y1, x2, y2, color, thickness=1):
        self.draw.line([int(x1), int(y1), int(x2), int(y2)], fill=color,
                       width=thickness)

    def circle(self, x, y, r, color, thickness=1):
        x, y, r = int(x), int(y), int(r)
        box = [x - r, y - r, x + r, y + r]
        if thickness < 0:
            self.draw.ellipse(box, fill=color)
        else:
            self.draw.ellipse(box, outline=color, width=thickness)

    def image(self, img, x, y, w, h):
        if img is None:
            return
        if isinstance(img, str):
            img = self._Image.open(img)
        img = img.convert("RGB").resize((int(w), int(h)))
        self.img.paste(img, (int(x), int(y)))

    def text(self, x, y, text, size=14, color=config.COLOR_TEXT,
             align="left", valign="top"):
        if not text:
            return
        font = self._font(size)
        bbox = self.draw.textbbox((0, 0), text, font=font)
        w = bbox[2] - bbox[0]
        h = bbox[3] - bbox[1]
        if align == "center":
            x -= w / 2.0
        elif align == "right":
            x -= w
        if valign == "middle":
            y -= size / 2.0
        elif valign == "bottom":
            y -= size
        self.draw.text((int(x), int(y)), text, font=font, fill=color)


def create_canvas(prefer_maix=True):
    """设备上返回 MaixCanvas，电脑上自动退回 PILCanvas。"""
    if prefer_maix:
        try:
            return MaixCanvas()
        except Exception:
            pass
    return PILCanvas()
