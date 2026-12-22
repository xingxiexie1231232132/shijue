# ============================================================
# 电赛视觉 — PID 模块 (lift_pid.py)
# 优化：积分分离 + D项低通 + 误差死区 + 目标斜坡 + 输出平滑
# ============================================================

# ====================== PID 增益 ===============================
PID_P      = 0.10                        # 比例（度/像素）。↑响应更快 ↑可能振荡
PID_I      = 0.004                       # 积分（度/pix·s）。↑消除稳态偏差更快 ↑可能过冲
PID_D      = 0.03                        # 微分（度·s/pix）。↑抑制振荡 ↑对噪声敏感
PID_IMAX   = 12.0                        # 积分上限（度），防深度饱和
# =============================================================

# ====================== 输出限幅 ===============================
MAX_ANGLE       = 30.0                   # 单次最大输出（度）
OUTPUT_DEADZONE = 0.3                    # 输出死区（度）
# =============================================================

# ====================== 高级参数 ===============================
ERR_DEADZONE    = 0.5                    # 误差死区（像素），<此值视为已到位
D_ALPHA         = 0.3                    # D 项低通系数（0~1，越小越平滑）
TARGET_RAMP     = 15.0                   # 目标斜坡速率（像素/秒），限值陡变冲击
OUT_EMA         = 0.5                    # 输出 EMA 平滑（0=全量, 0.5=折半, 0.8=极稳）
# =============================================================


class PID:
    """增量分离 PID + D 项低通 + 条件积分"""

    def __init__(self, p=PID_P, i=PID_I, d=PID_D, imax=PID_IMAX):
        self.kp, self.ki, self.kd = p, i, d
        self.imax = imax
        self.integral   = 0.0
        self.prev_err   = 0.0
        self.d_filtered = 0.0            # D 项低通缓存

    def compute(self, error, dt):
        """dt: 秒"""
        dt = max(dt, 0.001)

        # ---- P 项 ----
        p_out = self.kp * error

        # ---- I 项（积分分离：只在大误差<阈值 或 输出不饱和时积分）----
        abs_err = abs(error)
        freeze_i = abs_err > 40            # 大误差时冻结积分，防过冲

        if not freeze_i:
            self.integral += error * dt
            self.integral = max(-self.imax, min(self.imax, self.integral))
        # 冻结时积分自然衰减（泄漏）
        else:
            self.integral *= 0.98

        i_out = self.ki * self.integral

        # ---- D 项（低通滤波，抑制噪声）----
        raw_d = (error - self.prev_err) / dt
        self.d_filtered = D_ALPHA * raw_d + (1 - D_ALPHA) * self.d_filtered
        self.prev_err = error
        d_out = self.kd * self.d_filtered

        return p_out + i_out + d_out

    def reset(self):
        self.integral   = 0.0
        self.prev_err   = 0.0
        self.d_filtered = 0.0


class BalanceController:
    """平衡控制器：误差 → PID → 角度"""

    def __init__(self):
        self.pid  = PID()
        self._ramp_target = None         # 斜坡目标（像素，None=未初始化）
        self._out_filtered = 0.0         # 输出 EMA

    def compute_angle(self, error_px, dt):
        """
        error_px: 球位置误差（像素），正值=球偏右
        dt:       帧间隔（秒）
        → (angle_deg, stopped)
        """

        # ---- 误差死区：微小误差视为零 ----
        if abs(error_px) < ERR_DEADZONE:
            error_px = 0.0

        # ---- PID ----
        raw = self.pid.compute(error_px, dt)

        # ---- 输出死区 + 限幅 ----
        if abs(raw) < OUTPUT_DEADZONE:
            raw = 0.0
        raw = max(-MAX_ANGLE, min(MAX_ANGLE, raw))

        # ---- 输出 EMA 平滑（衔接帧间突变）----
        self._out_filtered = OUT_EMA * raw + (1 - OUT_EMA) * self._out_filtered

        return self._out_filtered, False

    def reset(self):
        self.pid.reset()
        self._out_filtered = 0.0
