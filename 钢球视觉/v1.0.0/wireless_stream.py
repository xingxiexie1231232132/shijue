"""MaixCAM Pro WebRTC service with browser-side full-frame overlays."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from config import (
    SIGNALING_PORT,
    WEB_PORT,
    WIFI_PASSWORD,
    WIFI_SSID,
    WIFI_TIMEOUT_S,
    WIRELESS_STREAM_ENABLE,
    WIRELESS_STREAM_AUTO_START,
)


WEB_PAGE = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>MaixCAM Pro 视觉图传</title>
<style>
:root { color-scheme:dark; font-family:system-ui,sans-serif; }
* { box-sizing:border-box; }
body { margin:0; min-height:100vh; background:#11151a; color:#fff; }
main { width:min(960px,100%); margin:auto; padding:12px; }
h1 { margin:2px 0 10px; font-size:20px; }
.stage { position:relative; width:100%; overflow:hidden; border-radius:12px; background:#000; }
#video { position:absolute; width:1px; height:1px; opacity:0; pointer-events:none; }
#canvas { display:block; width:100%; height:auto; background:#000; }
.status { display:flex; justify-content:space-between; gap:8px; margin-top:10px; padding:9px 11px; border-radius:9px; background:#ffffff0d; }
.controls { display:grid; grid-template-columns:repeat(3,1fr); gap:9px; margin-top:10px; }
button { min-height:42px; border:0; border-radius:10px; color:#fff; font-size:15px; font-weight:700; background:#1769aa; }
button:disabled { opacity:.4; }
#streamStart,#recordStart { background:#16894c; }
#streamStop,#recordStop { background:#c93636; }
#download { display:none; margin-top:10px; padding:10px; border-radius:9px; text-align:center; background:#1769aa; color:#fff; text-decoration:none; }
.hint { color:#aeb8c4; font-size:12px; line-height:1.45; }
@media (max-width:620px) { .controls { grid-template-columns:1fr 1fr; } }
</style>
</head>
<body><main>
<h1>MaixCAM Pro 钢球视觉图传</h1>
<div class="stage">
  <video id="video" autoplay playsinline muted></video>
  <canvas id="canvas" width="320" height="256"></canvas>
</div>
<div class="status"><span id="state">正在连接设备……</span><span id="timer">00:00</span></div>
<div class="status"><span>保存位置</span><span id="savePath">浏览器默认下载目录</span></div>
<div class="controls">
  <button id="streamStart">开启图传</button>
  <button id="streamStop">关闭图传</button>
  <button id="chooseDirectory">选择保存目录</button>
  <button id="recordStart" disabled>开始录屏</button>
  <button id="recordStop" disabled>停止并保存</button>
</div>
<a id="download">下载录像</a>
<p class="hint">主程序默认进入普通视觉模式并建立无线控制服务，视频图传需手动开启。Chrome/Edge支持时可直接选择电脑文件夹；若浏览器限制局域网HTTP页面访问文件系统，则自动使用浏览器默认下载目录。</p>
<script>
const video = document.getElementById('video');
const canvas = document.getElementById('canvas');
const context = canvas.getContext('2d');
const stateText = document.getElementById('state');
const timerText = document.getElementById('timer');
const savePathText = document.getElementById('savePath');
const streamStartButton = document.getElementById('streamStart');
const streamStopButton = document.getElementById('streamStop');
const chooseDirectoryButton = document.getElementById('chooseDirectory');
const recordStartButton = document.getElementById('recordStart');
const recordStopButton = document.getElementById('recordStop');
const downloadLink = document.getElementById('download');
let latest = null;
let websocket = null;
let peerConnection = null;
let mediaRecorder = null;
let chunks = [];
let timerHandle = null;
let recordStartedAt = 0;
let lastDownloadUrl = null;
let directoryHandle = null;
let streamActive = false;
let connecting = false;

const clientId = Array.from(crypto.getRandomValues(new Uint8Array(10)))
  .map(value => (value % 36).toString(36)).join('');

function closePeer() {
  if (websocket) { try { websocket.close(); } catch (_) {} websocket = null; }
  if (peerConnection) { try { peerConnection.close(); } catch (_) {} peerConnection = null; }
  video.srcObject = null;
  connecting = false;
  recordStartButton.disabled = true;
}

async function waitForIce(pc) {
  if (pc.iceGatheringState === 'complete') return;
  await new Promise(resolve => {
    const listener = () => {
      if (pc.iceGatheringState === 'complete') {
        pc.removeEventListener('icegatheringstatechange', listener);
        resolve();
      }
    };
    pc.addEventListener('icegatheringstatechange', listener);
  });
}

function connectSignaling() {
  if (!streamActive || connecting || (websocket && websocket.readyState <= 1)) return;
  connecting = true;
  websocket = new WebSocket(`ws://${location.hostname}:__SIGNALING_PORT__/${clientId}`);
  websocket.onopen = () => {
    connecting = false;
    stateText.textContent = '信令已连接，等待视频';
    websocket.send(JSON.stringify({id:'server', type:'request'}));
  };
  websocket.onerror = () => { connecting = false; stateText.textContent = '信令连接失败'; };
  websocket.onclose = () => { websocket = null; connecting = false; };
  websocket.onmessage = async event => {
    if (typeof event.data !== 'string') return;
    const message = JSON.parse(event.data);
    if (message.type !== 'offer') return;
    if (peerConnection) peerConnection.close();
    peerConnection = new RTCPeerConnection({
      bundlePolicy:'max-bundle',
      iceServers:[{urls:['stun:stun.l.google.com:19302']}]
    });
    peerConnection.ontrack = trackEvent => {
      video.srcObject = trackEvent.streams[0];
      video.play().catch(() => {});
      stateText.textContent = '图传运行中';
      recordStartButton.disabled = false;
    };
    peerConnection.onconnectionstatechange = () => {
      if (['failed','disconnected','closed'].includes(peerConnection.connectionState)) {
        stateText.textContent = `WebRTC ${peerConnection.connectionState}`;
        recordStartButton.disabled = true;
      }
    };
    await peerConnection.setRemoteDescription(message);
    await peerConnection.setLocalDescription(await peerConnection.createAnswer());
    await waitForIce(peerConnection);
    websocket.send(JSON.stringify({
      id:'server',
      type:peerConnection.localDescription.type,
      sdp:peerConnection.localDescription.sdp
    }));
  };
}

video.addEventListener('loadedmetadata', () => {
  canvas.width = video.videoWidth || 320;
  canvas.height = video.videoHeight || 256;
});

function mapPoint(point, data) {
  return [
    point[0] * canvas.width / data.frame_width,
    point[1] * canvas.height / data.frame_height
  ];
}
function drawOverlay(data) {
  if (!data || !data.frame_width || !data.frame_height) return;
  const scaleX = canvas.width / data.frame_width;
  const axisStart = mapPoint(data.axis_start, data);
  const axisEnd = mapPoint(data.axis_end, data);
  const dx = axisEnd[0] - axisStart[0];
  const dy = axisEnd[1] - axisStart[1];
  const axisLength = Math.max(.001, Math.hypot(dx,dy));
  const zeroRatio = -data.axis_start_cm / (data.axis_end_cm-data.axis_start_cm);
  const zeroX = axisStart[0] + zeroRatio*dx;

  const panelHeight = Math.max(29,Math.round(canvas.height*.14));
  const panelTop = canvas.height-panelHeight;
  const baseline = canvas.height-6;
  context.fillStyle='rgba(0,0,0,.82)';
  context.fillRect(0,panelTop,canvas.width,panelHeight);

  const unitX = dx/axisLength;
  const scale = Math.max(.1,Number(data.scale_px_per_cm||1))*scaleX;
  const rulerX = cm => zeroX+unitX*cm*scale;
  const minCm = Number(data.ruler_min_cm);
  const maxCm = Number(data.ruler_max_cm);
  const ticks = [
    [minCm,minCm+'cm','#00dcff'],
    [0,'0cm','#ffdc00'],
    [maxCm,'+'+maxCm+'cm','#00dcff']
  ];
  context.font='12px sans-serif';
  context.textAlign='center';
  context.textBaseline='top';
  for (const tick of ticks) {
    const x=rulerX(tick[0]);
    context.strokeStyle=tick[2];
    context.lineWidth=tick[0]===0?2:1;
    context.beginPath();
    context.moveTo(x,baseline-(tick[0]===0?13:8));
    context.lineTo(x,baseline);
    context.stroke();
    context.fillStyle=tick[2];
    context.fillText(tick[1],x,panelTop+2);
  }
  context.strokeStyle='#00dcff';
  context.lineWidth=2;
  context.beginPath();
  context.moveTo(rulerX(minCm),baseline);
  context.lineTo(rulerX(maxCm),baseline);
  context.stroke();
  if (data.position_cm !== null) {
    context.fillStyle='#00eb50';
    context.beginPath();
    context.arc(rulerX(Number(data.position_cm)),baseline,4,0,Math.PI*2);
    context.fill();
  }

  context.fillStyle='rgba(0,0,0,.82)';
  context.fillRect(0,0,canvas.width,20);
  context.fillStyle='#00eb50';
  context.font='12px sans-serif';
  context.textAlign='left';
  context.textBaseline='top';
  context.fillText('FPS '+Number(data.fps||0).toFixed(1),5,3);
}
function render() {
  if (video.readyState>=2) context.drawImage(video,0,0,canvas.width,canvas.height);
  else { context.fillStyle='#000'; context.fillRect(0,0,canvas.width,canvas.height); }
  drawOverlay(latest); requestAnimationFrame(render);
}
requestAnimationFrame(render);

async function postCommand(path) {
  const response = await fetch(path,{method:'POST',cache:'no-store'});
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}
async function pollState() {
  try {
    const response = await fetch(`/status.json?t=${Date.now()}`,{cache:'no-store'});
    if (!response.ok) return;
    latest = await response.json();
    const wasActive = streamActive;
    streamActive = !!latest.stream_active;
    streamStartButton.disabled = streamActive || !!latest.stream_requested;
    streamStopButton.disabled = !streamActive && !latest.stream_requested;
    if (streamActive) connectSignaling();
    else if (wasActive) closePeer();
    if (latest.stream_error) stateText.textContent = `图传错误：${latest.stream_error}`;
    else if (!streamActive && latest.stream_requested) stateText.textContent = '正在开启图传……';
    else if (!streamActive) stateText.textContent = '图传已关闭，视觉仍在运行';
  } catch (_) { stateText.textContent='设备网页连接异常'; }
}
setInterval(pollState,55); pollState();

streamStartButton.onclick = async () => {
  stateText.textContent='正在开启图传……';
  try { await postCommand('/stream/start'); } catch (error) { stateText.textContent=`开启失败：${error.message}`; }
};
streamStopButton.onclick = async () => {
  if (mediaRecorder && mediaRecorder.state==='recording') mediaRecorder.stop();
  closePeer();
  try { await postCommand('/stream/stop'); stateText.textContent='图传关闭请求已发送'; }
  catch (error) { stateText.textContent=`关闭失败：${error.message}`; }
};

chooseDirectoryButton.onclick = async () => {
  if (!window.showDirectoryPicker) {
    directoryHandle=null;
    savePathText.textContent='浏览器默认下载目录（当前页面不支持直接目录授权）';
    return;
  }
  try {
    directoryHandle=await window.showDirectoryPicker({mode:'readwrite'});
    savePathText.textContent=directoryHandle.name;
  } catch (error) {
    if (error.name!=='AbortError') savePathText.textContent=`目录选择失败：${error.message}`;
  }
};
function chooseMimeType() {
  return ['video/webm;codecs=vp8','video/webm','video/mp4'].find(type=>MediaRecorder.isTypeSupported(type))||'';
}
function updateTimer() {
  const seconds=Math.floor((Date.now()-recordStartedAt)/1000);
  timerText.textContent=`${String(Math.floor(seconds/60)).padStart(2,'0')}:${String(seconds%60).padStart(2,'0')}`;
}
async function saveRecording(blob,finalType) {
  const extension=finalType.includes('mp4')?'mp4':'webm';
  const filename=`maixcam-vision-${new Date().toISOString().replace(/[:.]/g,'-')}.${extension}`;
  if (directoryHandle) {
    try {
      const handle=await directoryHandle.getFileHandle(filename,{create:true});
      const writable=await handle.createWritable();
      await writable.write(blob); await writable.close();
      stateText.textContent=`录像已保存：${directoryHandle.name}/${filename}`;
      return;
    } catch (error) { stateText.textContent=`目录写入失败，改用下载：${error.message}`; }
  }
  if (lastDownloadUrl) URL.revokeObjectURL(lastDownloadUrl);
  lastDownloadUrl=URL.createObjectURL(blob);
  downloadLink.href=lastDownloadUrl; downloadLink.download=filename;
  downloadLink.textContent=`下载完整画面录像（${(blob.size/1048576).toFixed(1)} MB）`;
  downloadLink.style.display='block'; downloadLink.click();
}
recordStartButton.onclick = () => {
  if (!canvas.captureStream || typeof MediaRecorder==='undefined') return;
  chunks=[]; downloadLink.style.display='none';
  const mimeType=chooseMimeType();
  mediaRecorder=new MediaRecorder(canvas.captureStream(20),mimeType?{mimeType}:undefined);
  mediaRecorder.ondataavailable=event=>{ if(event.data&&event.data.size) chunks.push(event.data); };
  mediaRecorder.onstop=async()=>{
    clearInterval(timerHandle);
    const finalType=mediaRecorder.mimeType||mimeType||'video/webm';
    await saveRecording(new Blob(chunks,{type:finalType}),finalType);
    recordStartButton.disabled=!streamActive; recordStopButton.disabled=true;
  };
  mediaRecorder.start(1000); recordStartedAt=Date.now(); updateTimer();
  timerHandle=setInterval(updateTimer,500); recordStartButton.disabled=true; recordStopButton.disabled=false;
  stateText.textContent='正在录屏';
};
recordStopButton.onclick=()=>{ if(mediaRecorder&&mediaRecorder.state==='recording') mediaRecorder.stop(); };
</script></main></body></html>"""


class ReusableHTTPServer(HTTPServer):
    allow_reuse_address = True


class WirelessVideo:
    """Keep HTTP control alive while WebRTC can be started and stopped."""

    def __init__(
        self,
        width,
        height,
        axis_start,
        axis_end,
        axis_start_cm,
        axis_end_cm,
        pipe_bounds,
        ruler_min_cm,
        ruler_max_cm,
        initial_scale,
    ):
        self.width = int(width)
        self.height = int(height)
        self.lock = threading.Lock()
        self.control_lock = threading.Lock()
        self.state = {
            "frame_width": self.width,
            "frame_height": self.height,
            "axis_start": list(axis_start),
            "axis_end": list(axis_end),
            "axis_start_cm": float(axis_start_cm),
            "axis_end_cm": float(axis_end_cm),
            "pipe_bounds": list(pipe_bounds) if pipe_bounds else None,
            "ruler_min_cm": float(ruler_min_cm),
            "ruler_max_cm": float(ruler_max_cm),
            "scale_px_per_cm": float(initial_scale),
            "ball_center": None,
            "ball_radius_px": 0.0,
            "position_cm": None,
            "velocity_cm_s": None,
            "acceleration_cm_s2": None,
            "fps": 0.0,
            "inference_ms": 0,
            "score": 0.0,
            "valid": False,
            "stream_requested": bool(WIRELESS_STREAM_AUTO_START),
            "stream_active": False,
            "runtime_mode": "normal",
            "stream_error": "",
            "device_ip": "",
            "wifi_ssid": "",
            "wifi_configuring": False,
            "wifi_error": "",
        }
        self.wifi = None
        self.ip = None
        self.main_camera = None
        self.stream_camera = None
        self.stream_camera_owned = False
        self.rtc_server = None
        self.http_server = None
        self.http_thread = None
        self.active = False
        self.requested_streaming = bool(WIRELESS_STREAM_AUTO_START)
        self.command_generation = 0
        self.handled_generation = -1
        self.wifi_thread = None
        self.startup_thread = None
        self.stopping = False

    @staticmethod
    def _valid_ip(value):
        return bool(value and value != "0.0.0.0")

    def request_stream(self, enabled):
        with self.control_lock:
            self.requested_streaming = bool(enabled)
            self.command_generation += 1
        with self.lock:
            self.state["stream_requested"] = bool(enabled)
            self.state["stream_error"] = ""

    def request_wifi(self, ssid, password):
        ssid = str(ssid or "").strip()
        password = str(password or "")
        if not ssid:
            raise ValueError("WiFi SSID is empty")
        if len(ssid) > 64 or len(password) > 128:
            raise ValueError("WiFi credentials are too long")
        with self.control_lock:
            if self.wifi_thread is not None and self.wifi_thread.is_alive():
                raise RuntimeError("WiFi configuration is already running")
            with self.lock:
                self.state["wifi_ssid"] = ssid
                self.state["wifi_configuring"] = True
                self.state["wifi_error"] = ""
            self.wifi_thread = threading.Thread(
                target=self._apply_wifi,
                args=(ssid, password),
                daemon=True,
            )
            self.wifi_thread.start()

    def _apply_wifi(self, ssid, password):
        try:
            from maix import err, network
            if self.wifi is None:
                self.wifi = network.wifi.Wifi()
            result = self.wifi.connect(
                ssid, password, wait=True, timeout=WIFI_TIMEOUT_S
            )
            err.check_raise(result, "WiFi connection failed")
            new_ip = self.wifi.get_ip()
            if not self._valid_ip(new_ip):
                raise RuntimeError("WiFi connected without a valid IP")
            self.ip = new_ip
            with self.lock:
                self.state["device_ip"] = new_ip
        except Exception as exc:
            with self.lock:
                self.state["wifi_error"] = str(exc)
        finally:
            with self.lock:
                self.state["wifi_configuring"] = False

    def _handler_type(self):
        owner = self
        page = WEB_PAGE.replace("__SIGNALING_PORT__", str(SIGNALING_PORT))

        class Handler(BaseHTTPRequestHandler):
            def _send(self, status, body, content_type):
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                path = self.path.split("?", 1)[0]
                if path in ("/", "/index.html"):
                    self._send(200, page.encode("utf-8"), "text/html; charset=utf-8")
                    return
                if path in ("/status.json", "/detections.json"):
                    with owner.lock:
                        snapshot = dict(owner.state)
                    body = json.dumps(snapshot, separators=(",", ":")).encode("utf-8")
                    self._send(200, body, "application/json; charset=utf-8")
                    return
                self.send_error(404)

            def do_POST(self):
                path = self.path.split("?", 1)[0]
                if path == "/stream/start":
                    owner.request_stream(True)
                    body = b'{"accepted":true}'
                elif path == "/stream/stop":
                    owner.request_stream(False)
                    body = b'{"accepted":true}'
                elif path == "/wifi/configure":
                    try:
                        length = int(self.headers.get("Content-Length", "0"))
                        if length <= 0 or length > 2048:
                            raise ValueError("invalid request body size")
                        payload = json.loads(
                            self.rfile.read(length).decode("utf-8")
                        )
                        owner.request_wifi(
                            payload.get("ssid", ""),
                            payload.get("password", ""),
                        )
                        body = b'{"accepted":true,"wifi_configuring":true}'
                    except Exception as exc:
                        error = json.dumps({"accepted": False, "error": str(exc)}).encode("utf-8")
                        self._send(400, error, "application/json; charset=utf-8")
                        return
                else:
                    self.send_error(404)
                    return
                self._send(202, body, "application/json; charset=utf-8")

            def log_message(self, _format, *_args):
                pass

        return Handler

    def _connect_wifi(self):
        from maix import err, network

        self.wifi = network.wifi.Wifi()
        if WIFI_SSID.strip():
            print("Connecting to WiFi: {}".format(WIFI_SSID))
            result = self.wifi.connect(
                WIFI_SSID,
                WIFI_PASSWORD,
                wait=True,
                timeout=WIFI_TIMEOUT_S,
            )
            err.check_raise(result, "WiFi connection failed")
        self.ip = self.wifi.get_ip()
        if not self._valid_ip(self.ip):
            raise RuntimeError("WiFi connected without a valid IP address")
        with self.lock:
            self.state["device_ip"] = self.ip
            self.state["wifi_ssid"] = WIFI_SSID
            self.state["wifi_error"] = ""
        print("WiFi connected: {}".format(self.ip))

    def _start_stream(self):
        if self.rtc_server is not None:
            return True
        try:
            from maix import err, image, webrtc

            # Keep the YOLO camera RGB888. WebRTC may only use a hardware child
            # channel; opening a second sensor can starve or stall inference.
            add_channel = getattr(self.main_camera, "add_channel", None)
            if add_channel is None:
                raise RuntimeError("camera has no hardware add_channel support")
            self.stream_camera = add_channel(
                self.width,
                self.height,
                image.Format.FMT_YVU420SP,
            )
            self.stream_camera_owned = True
            print("WebRTC uses YVU420SP child channel")
            self.rtc_server = webrtc.WebRTC(
                signaling_port=SIGNALING_PORT,
                http_server=False,
            )
            err.check_raise(
                self.rtc_server.bind_camera(self.stream_camera),
                "WebRTC camera binding failed",
            )
            err.check_raise(self.rtc_server.start(), "WebRTC start failed")
            with self.lock:
                self.state["stream_active"] = True
                self.state["runtime_mode"] = "streaming"
                self.state["stream_error"] = ""
            print("WebRTC stream started")
            return True
        except Exception as exc:
            self._stop_stream()
            with self.lock:
                self.state["stream_error"] = str(exc)
            print("WebRTC start failed; vision continues: {}".format(exc))
            return False

    def _stop_stream(self):
        if self.rtc_server is not None:
            try:
                self.rtc_server.stop()
            except Exception as exc:
                print("WebRTC cleanup failed: {}".format(exc))
            self.rtc_server = None
        # Only close the dedicated YUV channel. The RGB888 YOLO camera is owned
        # by vision_runtime and is never touched here.
        if self.stream_camera is not None and self.stream_camera_owned:
            try:
                self.stream_camera.close()
            except Exception as exc:
                print("stream camera cleanup failed: {}".format(exc))
        self.stream_camera = None
        self.stream_camera_owned = False
        with self.lock:
            self.state["stream_active"] = False
            self.state["runtime_mode"] = "normal"
        print("normal vision mode active")

    def _startup_wireless(self):
        try:
            self._connect_wifi()
            if self.stopping:
                return
            self.http_server = ReusableHTTPServer(
                ("0.0.0.0", WEB_PORT),
                self._handler_type(),
            )
            self.http_thread = threading.Thread(
                target=self.http_server.serve_forever,
                daemon=True,
            )
            self.http_thread.start()
            if self.stopping:
                self.http_server.shutdown()
                self.http_server.server_close()
                self.http_server = None
                return
            self.active = True
            print("wireless control page: http://{}:{}".format(self.ip, WEB_PORT))
            print("mapping: stream={}x{} detection={}x{} exact=1:1".format(
                self.width, self.height, self.width, self.height
            ))
            # The vision loop calls service(), so camera/WebRTC operations remain
            # on the owner thread even though WiFi connection is asynchronous.
            self.request_stream(WIRELESS_STREAM_AUTO_START)
            if WIRELESS_STREAM_AUTO_START:
                print("stream auto-start requested")
            else:
                print("normal vision mode; waiting for manual stream start")
        except Exception as exc:
            with self.lock:
                self.state["stream_error"] = str(exc)
                self.state["wifi_error"] = str(exc)
            print("wireless startup failed; vision continues: {}".format(exc))

    def start(self, main_camera):
        """Start WiFi and HTTP asynchronously; never block visual inference."""
        if not WIRELESS_STREAM_ENABLE:
            print("wireless stream disabled by config")
            return False
        self.main_camera = main_camera
        self.stopping = False
        try:
            self.startup_thread = threading.Thread(
                target=self._startup_wireless,
                daemon=True,
            )
            self.startup_thread.start()
            print("wireless startup scheduled; vision starts immediately")
            return True
        except Exception as exc:
            with self.lock:
                self.state["stream_error"] = str(exc)
            print("wireless scheduling failed; vision continues: {}".format(exc))
            return False

    def service(self, before_stream_start=None, after_stream_stop=None):
        """Apply commands while keeping display and WebRTC mutually exclusive."""
        if not self.active:
            return
        with self.control_lock:
            generation = self.command_generation
            requested = self.requested_streaming
            if generation == self.handled_generation:
                return
            self.handled_generation = generation
        if requested:
            if before_stream_start is not None:
                before_stream_start()
            if not self._start_stream():
                # Failed streaming must fall back to normal display mode.
                with self.control_lock:
                    if self.command_generation == generation:
                        self.requested_streaming = False
                with self.lock:
                    if self.command_generation == generation:
                        self.state["stream_requested"] = False
                if after_stream_stop is not None:
                    after_stream_stop()
        else:
            self._stop_stream()
            if after_stream_stop is not None:
                after_stream_stop()

    def publish(
        self,
        fps,
        inference_ms,
        ball_center,
        ball_radius_px,
        position_cm,
        velocity_cm_s,
        acceleration_cm_s2,
        score,
        scale_px_per_cm,
    ):
        if not self.active:
            return
        with self.lock:
            self.state["fps"] = float(fps)
            self.state["inference_ms"] = int(inference_ms)
            self.state["ball_center"] = (
                [float(ball_center[0]), float(ball_center[1])]
                if ball_center is not None else None
            )
            self.state["ball_radius_px"] = float(ball_radius_px or 0.0)
            self.state["position_cm"] = (
                float(position_cm) if position_cm is not None else None
            )
            self.state["velocity_cm_s"] = (
                float(velocity_cm_s) if velocity_cm_s is not None else None
            )
            self.state["acceleration_cm_s2"] = (
                float(acceleration_cm_s2)
                if acceleration_cm_s2 is not None else None
            )
            self.state["score"] = float(score or 0.0)
            self.state["scale_px_per_cm"] = float(scale_px_per_cm)
            self.state["valid"] = (
                ball_center is not None and position_cm is not None
            )

    def stop(self):
        self.stopping = True
        self.active = False
        self._stop_stream()
        if self.http_server is not None:
            try:
                self.http_server.shutdown()
                self.http_server.server_close()
            except Exception as exc:
                print("HTTP cleanup failed: {}".format(exc))
            self.http_server = None
        if self.http_thread is not None:
            try:
                self.http_thread.join(timeout=1.0)
            except Exception:
                pass
            self.http_thread = None
