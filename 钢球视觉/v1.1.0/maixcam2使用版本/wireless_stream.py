"""Optional WebRTC browser preview for the steel-ball vision runtime.

The control loop owns detection and UART output.  This module only publishes a
small state snapshot to an HTTP thread and binds a separate camera channel to
MaixPy WebRTC.  Any network failure is handled by the caller as an optional
feature failure; it must never stop visual feedback to the MCU.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer


WEB_PAGE = r"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
  <title>MaixCAM2 钢球无线图传</title>
  <style>
    :root { color-scheme: dark; font-family: system-ui, sans-serif; }
    * { box-sizing: border-box; }
    body { margin: 0; min-height: 100vh; background: #15171a; color: #fff; }
    main { width: min(1050px, 100%); margin: auto; padding: 14px; }
    h1 { margin: 4px 0 12px; font-size: 21px; }
    .video-wrap { position: relative; overflow: hidden; border-radius: 12px; background: #000; }
    video { display: block; width: 100%; height: auto; background: #000; }
    canvas { position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; }
    .badge { position: absolute; left: 8px; bottom: 8px; padding: 5px 8px;
             border-radius: 7px; background: #000b; font-size: 12px; }
    .metrics { display: grid; grid-template-columns: repeat(5, 1fr); gap: 8px; margin-top: 10px; }
    .metric { padding: 9px; border-radius: 9px; background: #ffffff0d; text-align: center; }
    .metric b { display: block; color: #4fe38b; font-size: 18px; }
    .controls { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin-top: 12px; }
    button { min-height: 46px; border: 0; border-radius: 10px; font-size: 16px;
             font-weight: 700; color: white; }
    button:disabled { opacity: .42; }
    #start { background: #16894c; }
    #stop { background: #c93636; }
    .status { display: flex; justify-content: space-between; gap: 10px; margin-top: 10px;
              padding: 9px 11px; border-radius: 9px; background: #ffffff0d; }
    #download { display: none; margin-top: 10px; padding: 11px; border-radius: 9px;
                text-align: center; background: #1769aa; color: #fff; text-decoration: none; }
    .hint { color: #b9bec7; font-size: 13px; line-height: 1.5; }
    @media (max-width: 600px) { .metrics { grid-template-columns: 1fr 1fr; } }
  </style>
</head>
<body>
<main>
  <h1>MaixCAM2 钢球识别与无线图传</h1>
  <div class="video-wrap">
    <video id="video" autoplay playsinline muted></video>
    <canvas id="overlay"></canvas>
    <div class="badge" id="resolution">等待视频</div>
  </div>
  <div class="metrics">
    <div class="metric">位置<b id="position">-- cm</b></div>
    <div class="metric">速度<b id="velocity">-- cm/s</b></div>
    <div class="metric">FPS<b id="fps">0.0</b></div>
    <div class="metric">置信度<b id="score">--</b></div>
    <div class="metric">状态<b id="valid">LOST</b></div>
  </div>
  <div class="controls">
    <button id="start" disabled>开始录制</button>
    <button id="stop" disabled>停止录制</button>
  </div>
  <div class="status"><span id="state">正在连接……</span><span id="timer">00:00</span></div>
  <a id="download">下载录制视频</a>
  <p class="hint">录像保存在当前浏览器，不写入MaixCAM2；录像是原始视频，检测标记仅用于网页监看。</p>
</main>
<script>
  const video = document.getElementById('video');
  const overlay = document.getElementById('overlay');
  const context = overlay.getContext('2d');
  const startButton = document.getElementById('start');
  const stopButton = document.getElementById('stop');
  const stateText = document.getElementById('state');
  const timerText = document.getElementById('timer');
  const downloadLink = document.getElementById('download');
  let peerConnection = null;
  let mediaRecorder = null;
  let chunks = [];
  let timerHandle = null;
  let recordStartedAt = 0;
  let lastDownloadUrl = null;

  const clientId = Array.from(crypto.getRandomValues(new Uint8Array(10)))
    .map(value => (value % 36).toString(36)).join('');
  const websocket = new WebSocket(`ws://${location.hostname}:__SIGNALING_PORT__/${clientId}`);

  websocket.onopen = () => {
    stateText.textContent = '信令已连接，等待视频';
    websocket.send(JSON.stringify({id: 'server', type: 'request'}));
  };
  websocket.onmessage = async event => {
    if (typeof event.data !== 'string') return;
    const message = JSON.parse(event.data);
    if (message.type === 'offer') await handleOffer(message);
  };
  websocket.onerror = () => { stateText.textContent = '连接失败，请刷新页面'; };
  websocket.onclose = () => {
    stateText.textContent = '连接已断开';
    startButton.disabled = true;
    if (mediaRecorder && mediaRecorder.state === 'recording') mediaRecorder.stop();
  };

  function createPeerConnection() {
    const pc = new RTCPeerConnection({bundlePolicy: 'max-bundle', iceServers: []});
    pc.ontrack = event => {
      video.srcObject = event.streams[0];
      video.play().catch(() => {});
      startButton.disabled = false;
      stateText.textContent = '视频已连接';
    };
    pc.onconnectionstatechange = () => {
      if (['failed', 'disconnected', 'closed'].includes(pc.connectionState)) {
        stateText.textContent = `WebRTC ${pc.connectionState}`;
        startButton.disabled = true;
      }
    };
    return pc;
  }

  async function waitForIce() {
    if (peerConnection.iceGatheringState === 'complete') return;
    await new Promise(resolve => {
      const listener = () => {
        if (peerConnection.iceGatheringState === 'complete') {
          peerConnection.removeEventListener('icegatheringstatechange', listener);
          resolve();
        }
      };
      peerConnection.addEventListener('icegatheringstatechange', listener);
    });
  }

  async function handleOffer(offer) {
    if (peerConnection) peerConnection.close();
    peerConnection = createPeerConnection();
    await peerConnection.setRemoteDescription(offer);
    await peerConnection.setLocalDescription(await peerConnection.createAnswer());
    await waitForIce();
    websocket.send(JSON.stringify({
      id: 'server',
      type: peerConnection.localDescription.type,
      sdp: peerConnection.localDescription.sdp
    }));
  }

  video.addEventListener('loadedmetadata', () => {
    document.getElementById('resolution').textContent = `${video.videoWidth} × ${video.videoHeight}`;
  });

  function rulerX(cm, data, scaleX) {
    const ratio = (cm - data.axis_start_cm) / (data.axis_end_cm - data.axis_start_cm);
    return (data.axis_start[0] + ratio * (data.axis_end[0] - data.axis_start[0])) * scaleX;
  }

  function drawState(data) {
    const canvasWidth = video.videoWidth || data.frame_width;
    const canvasHeight = video.videoHeight || data.frame_height;
    if (!canvasWidth || !canvasHeight) return;
    if (overlay.width !== canvasWidth || overlay.height !== canvasHeight) {
      overlay.width = canvasWidth;
      overlay.height = canvasHeight;
    }
    context.clearRect(0, 0, canvasWidth, canvasHeight);
    const scaleX = canvasWidth / data.frame_width;
    const scaleY = canvasHeight / data.frame_height;

    context.strokeStyle = '#00dcff';
    context.lineWidth = 2;
    context.beginPath();
    context.moveTo(data.axis_start[0] * scaleX, data.axis_start[1] * scaleY);
    context.lineTo(data.axis_end[0] * scaleX, data.axis_end[1] * scaleY);
    context.stroke();

    const panelTop = canvasHeight - 30;
    const baseline = canvasHeight - 7;
    context.fillStyle = 'rgba(0,0,0,.76)';
    context.fillRect(0, panelTop, canvasWidth, 30);
    context.strokeStyle = '#00dcff';
    context.beginPath();
    context.moveTo(rulerX(-5, data, scaleX), baseline);
    context.lineTo(rulerX(5, data, scaleX), baseline);
    context.stroke();
    for (let cm = -5; cm <= 5; cm += 1) {
      context.strokeStyle = cm === 0 ? '#ffdc00' : '#ffffff';
      context.beginPath();
      context.moveTo(rulerX(cm, data, scaleX), baseline - (cm === 0 ? 12 : 7));
      context.lineTo(rulerX(cm, data, scaleX), baseline);
      context.stroke();
    }

    if (data.valid) {
      const x = data.ball_x * scaleX;
      const y = data.ball_y * scaleY;
      const radius = Math.max(4, data.ball_radius_px * (scaleX + scaleY) * 0.5);
      context.strokeStyle = '#30f078';
      context.lineWidth = 2;
      context.beginPath();
      context.arc(x, y, radius, 0, Math.PI * 2);
      context.stroke();
      context.beginPath();
      context.moveTo(x - 9, y); context.lineTo(x + 9, y);
      context.moveTo(x, y - 9); context.lineTo(x, y + 9);
      context.stroke();
      context.fillStyle = '#30f078';
      context.beginPath();
      context.arc(rulerX(data.position_cm, data, scaleX), baseline, 4, 0, Math.PI * 2);
      context.fill();
    }

    document.getElementById('position').textContent = data.valid ? `${data.position_cm.toFixed(2)} cm` : '-- cm';
    document.getElementById('velocity').textContent = data.valid ? `${data.velocity_cm_s.toFixed(2)} cm/s` : '-- cm/s';
    document.getElementById('fps').textContent = data.fps.toFixed(1);
    document.getElementById('score').textContent = data.valid ? data.score.toFixed(2) : '--';
    const validText = document.getElementById('valid');
    validText.textContent = data.valid ? 'TRACKING' : 'LOST';
    validText.style.color = data.valid ? '#4fe38b' : '#ff5b5b';
  }

  async function pollState() {
    try {
      const response = await fetch(`/detections.json?t=${Date.now()}`, {cache: 'no-store'});
      if (response.ok) drawState(await response.json());
    } catch (_) {}
  }
  setInterval(pollState, __STATE_INTERVAL_MS__);

  function chooseMimeType() {
    const types = ['video/webm;codecs=vp8', 'video/webm', 'video/mp4'];
    return types.find(type => MediaRecorder.isTypeSupported(type)) || '';
  }
  function updateTimer() {
    const seconds = Math.floor((Date.now() - recordStartedAt) / 1000);
    timerText.textContent = `${String(Math.floor(seconds / 60)).padStart(2, '0')}:${String(seconds % 60).padStart(2, '0')}`;
  }
  startButton.onclick = () => {
    if (!video.srcObject || typeof MediaRecorder === 'undefined') return;
    chunks = [];
    downloadLink.style.display = 'none';
    if (lastDownloadUrl) URL.revokeObjectURL(lastDownloadUrl);
    const mimeType = chooseMimeType();
    mediaRecorder = new MediaRecorder(video.srcObject, mimeType ? {mimeType} : undefined);
    mediaRecorder.ondataavailable = event => {
      if (event.data && event.data.size) chunks.push(event.data);
    };
    mediaRecorder.onstop = () => {
      clearInterval(timerHandle);
      const finalType = mediaRecorder.mimeType || mimeType || 'video/webm';
      const blob = new Blob(chunks, {type: finalType});
      lastDownloadUrl = URL.createObjectURL(blob);
      const extension = finalType.includes('mp4') ? 'mp4' : 'webm';
      downloadLink.href = lastDownloadUrl;
      downloadLink.download = `maixcam2-ball-${new Date().toISOString().replace(/[:.]/g, '-')}.${extension}`;
      downloadLink.textContent = `下载录制视频（${(blob.size / 1048576).toFixed(1)} MB）`;
      downloadLink.style.display = 'block';
      stateText.textContent = '录制完成，请点击下载';
      startButton.disabled = false;
      stopButton.disabled = true;
    };
    mediaRecorder.start(1000);
    recordStartedAt = Date.now();
    updateTimer();
    timerHandle = setInterval(updateTimer, 500);
    stateText.textContent = '正在录制';
    startButton.disabled = true;
    stopButton.disabled = false;
  };
  stopButton.onclick = () => {
    if (mediaRecorder && mediaRecorder.state === 'recording') mediaRecorder.stop();
  };
</script>
</body>
</html>
"""


class ReusableHTTPServer(HTTPServer):
    allow_reuse_address = True


def _usable_ip(value):
    return bool(value and value != "0.0.0.0")


class WirelessWebStream:
    """Own the optional Wi-Fi, HTTP, WebRTC and browser state resources."""

    def __init__(
        self,
        enabled,
        web_port,
        signaling_port,
        state_interval_ms,
        wifi_auto_connect=False,
        wifi_ssid="",
        wifi_password="",
        wifi_networks=None,
        wifi_timeout_s=8,
    ):
        self.requested = bool(enabled)
        self.web_port = int(web_port)
        self.signaling_port = int(signaling_port)
        self.state_interval_ms = max(50, int(state_interval_ms))
        self.wifi_auto_connect = bool(wifi_auto_connect)
        self.wifi_ssid = wifi_ssid
        self.wifi_password = wifi_password
        self.wifi_networks = []
        for item in wifi_networks or ():
            if isinstance(item, (list, tuple)) and len(item) >= 2 and item[0]:
                self.wifi_networks.append((str(item[0]), str(item[1])))
        if wifi_ssid and not any(item[0] == wifi_ssid for item in self.wifi_networks):
            self.wifi_networks.append((str(wifi_ssid), str(wifi_password)))
        self.wifi_timeout_s = int(wifi_timeout_s)
        self.active = False
        self.url = None
        self._lock = threading.Lock()
        self._state = {}
        self._wifi = None
        self._stream_camera = None
        self._http_server = None
        self._http_thread = None
        self._rtc_server = None

    def _handler_class(self):
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def _send(self, body, content_type):
                try:
                    self.send_response(200)
                    self.send_header("Content-Type", content_type)
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(body)
                except Exception:
                    pass

            def do_GET(self):
                path = self.path.split("?", 1)[0]
                if path in ("/", "/index.html"):
                    page = WEB_PAGE.replace(
                        "__SIGNALING_PORT__", str(owner.signaling_port)
                    ).replace(
                        "__STATE_INTERVAL_MS__", str(owner.state_interval_ms)
                    )
                    self._send(page.encode("utf-8"), "text/html; charset=utf-8")
                    return
                if path in ("/status.json", "/detections.json"):
                    with owner._lock:
                        snapshot = dict(owner._state)
                    self._send(
                        json.dumps(snapshot, separators=(",", ":")).encode("utf-8"),
                        "application/json; charset=utf-8",
                    )
                    return
                self.send_error(404)

            def log_message(self, _format, *_args):
                pass

        return Handler

    def _resolve_network(self):
        from maix import err, network

        self._wifi = network.wifi.Wifi()
        ip = self._wifi.get_ip()
        if _usable_ip(ip):
            return ip
        if not self.wifi_auto_connect:
            raise RuntimeError(
                "device has no Wi-Fi IP; connect Wi-Fi in Settings or enable auto-connect"
            )
        if not self.wifi_networks:
            raise RuntimeError("Wi-Fi auto-connect enabled but no networks are configured")
        errors = []
        for ssid, password in self.wifi_networks:
            print("Connecting to Wi-Fi: {}".format(ssid))
            try:
                result = self._wifi.connect(
                    ssid,
                    password,
                    wait=True,
                    timeout=self.wifi_timeout_s,
                )
                err.check_raise(result, "Wi-Fi connect failed")
                ip = self._wifi.get_ip()
                if _usable_ip(ip):
                    print("Wi-Fi connected: {} ({})".format(ssid, ip))
                    return ip
                errors.append("{}: no IPv4 address".format(ssid))
            except Exception as exc:
                errors.append("{}: {}".format(ssid, exc))
        raise RuntimeError(
            "all configured Wi-Fi networks failed: {}".format("; ".join(errors))
        )
    def start(
        self,
        camera_object,
        width,
        height,
        axis_start,
        axis_end,
        axis_start_cm,
        axis_end_cm,
    ):
        """Start browser streaming; raise so the caller can fail open."""
        if not self.requested:
            return False

        from maix import err, image, webrtc

        ip = self._resolve_network()
        self._state = {
            "frame_width": int(width),
            "frame_height": int(height),
            "axis_start": [float(axis_start[0]), float(axis_start[1])],
            "axis_end": [float(axis_end[0]), float(axis_end[1])],
            "axis_start_cm": float(axis_start_cm),
            "axis_end_cm": float(axis_end_cm),
            "valid": False,
            "position_cm": 0.0,
            "velocity_cm_s": 0.0,
            "ball_x": 0.0,
            "ball_y": 0.0,
            "ball_radius_px": 0.0,
            "score": 0.0,
            "fps": 0.0,
            "inference_ms": 0,
            "pixels_per_cm": 0.0,
            "scale_px_per_cm": 0.0,
            "ruler_min_cm": -5.0,
            "ruler_max_cm": 5.0,
            "stream_active": True,
            "stream_requested": True,
            "stream_error": "",
        }
        self._stream_camera = camera_object.add_channel(
            int(width), int(height), image.Format.FMT_YVU420SP
        )
        self._http_server = ReusableHTTPServer(
            ("0.0.0.0", self.web_port), self._handler_class()
        )
        self._http_thread = threading.Thread(
            target=self._http_server.serve_forever, daemon=True
        )
        self._http_thread.start()

        self._rtc_server = webrtc.WebRTC(
            signaling_port=self.signaling_port,
            http_server=False,
        )
        err.check_raise(
            self._rtc_server.bind_camera(self._stream_camera),
            "WebRTC camera bind failed",
        )
        err.check_raise(self._rtc_server.start(), "WebRTC start failed")
        self.url = "http://{}:{}".format(ip, self.web_port)
        self.active = True
        print("wireless preview: {}".format(self.url))
        return True

    def update(
        self,
        position_cm,
        velocity_cm_s,
        ball_x,
        ball_y,
        ball_radius_px,
        score,
        fps,
        inference_ms,
        pixels_per_cm,
    ):
        if not self.active:
            return
        valid = position_cm is not None and velocity_cm_s is not None
        with self._lock:
            self._state["valid"] = bool(valid)
            self._state["fps"] = float(fps)
            self._state["inference_ms"] = int(inference_ms)
            self._state["pixels_per_cm"] = float(pixels_per_cm)
            self._state["scale_px_per_cm"] = float(pixels_per_cm)
            if valid:
                self._state["position_cm"] = float(position_cm)
                self._state["velocity_cm_s"] = float(velocity_cm_s)
                self._state["ball_x"] = float(ball_x)
                self._state["ball_y"] = float(ball_y)
                self._state["ball_radius_px"] = float(ball_radius_px or 0.0)
                self._state["score"] = float(score or 0.0)

    @staticmethod
    def _close(resource, method_name, label):
        if resource is None:
            return
        method = getattr(resource, method_name, None)
        if method is None:
            return
        try:
            method()
        except Exception as exc:
            print("{} cleanup failed: {}".format(label, exc))

    def stop(self):
        """Release network resources before the main camera is closed."""
        self.active = False
        self._close(self._rtc_server, "stop", "WebRTC")
        self._close(self._http_server, "shutdown", "HTTP server")
        self._close(self._http_server, "server_close", "HTTP port")
        if self._http_thread is not None:
            try:
                self._http_thread.join(timeout=2.0)
            except Exception as exc:
                print("HTTP thread cleanup failed: {}".format(exc))
        self._close(self._stream_camera, "close", "WebRTC camera channel")
        self._rtc_server = None
        self._http_server = None
        self._http_thread = None
        self._stream_camera = None

