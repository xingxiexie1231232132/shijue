"""Always-on PC receiver for the MaixCAM2 vision stream."""

import ipaddress
import json
import threading
import urllib.error
import urllib.request
import uuid
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse


HOST = "127.0.0.1"
PORT = 8000
DEVICE_HTTP_PORT = 8000
DEVICE_SIGNALING_PORT = 8001
REQUEST_TIMEOUT_S = 1.2
RECORDING_DIR = Path(r"C:\Users\your_user\Desktop")
MAX_RECORDING_CHUNK_BYTES = 8 * 1024 * 1024

_recording_lock = threading.Lock()
_recording_sessions = {}


PAGE = r"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>MaixCAM2 图传接收器</title>
<style>
:root{color-scheme:dark;font-family:system-ui,sans-serif}*{box-sizing:border-box}
body{margin:0;background:#101419;color:#fff}main{width:min(1000px,100%);margin:auto;padding:14px}
h1{font-size:21px;margin:0 0 12px}.card{background:#ffffff0b;border:1px solid #ffffff13;border-radius:12px;padding:12px;margin-bottom:10px}
.form{display:grid;grid-template-columns:1fr auto;gap:9px;align-items:end}label{font-size:12px;color:#aeb8c4}
input{width:100%;margin-top:5px;padding:10px;border:1px solid #ffffff24;border-radius:8px;background:#080b0e;color:#fff;font-size:14px}
button{min-height:40px;border:0;border-radius:9px;padding:0 14px;background:#1769aa;color:#fff;font-weight:700}button:disabled{opacity:.4}
.green{background:#16894c}.red{background:#b9363e}.actions{display:flex;gap:7px}
.states{display:grid;grid-template-columns:repeat(4,1fr);gap:7px}.state{padding:9px;border-radius:8px;text-align:center;font-size:12px;background:#343a42}
.online{background:#146c43}.waiting{background:#785b17}.offline{background:#6f2930}
.stage{position:relative;background:#000;border-radius:12px;overflow:hidden}video{position:absolute;width:1px;height:1px;opacity:0}canvas{display:block;width:100%;height:auto}
.bar{display:flex;justify-content:space-between;gap:10px;margin-top:9px;color:#c4cbd3;font-size:13px}.controls{display:grid;grid-template-columns:repeat(5,1fr);gap:8px;margin-top:10px}
.hint{font-size:12px;color:#9da8b4;line-height:1.5}#download{display:none;color:#7dc7ff;margin-top:8px}
@media(max-width:700px){.form{grid-template-columns:1fr 1fr}.states{grid-template-columns:1fr 1fr}.controls{grid-template-columns:1fr 1fr}.actions{grid-column:1/-1}}
</style></head><body><main>
<h1>MaixCAM2 钢球视觉图传</h1>
<section class="card form">
 <label>设备 IP<input id="ip" placeholder="例如 10.218.176.155" inputmode="decimal"></label>
 <div class="actions"><button id="connect" class="green">连接 / 重连</button></div>
</section>
<section class="states">
 <div class="state online">电脑网页：在线</div><div id="device" class="state offline">设备：未连接</div>
 <div id="signal" class="state offline">信令：未连接</div><div id="picture" class="state offline">视频：无画面</div>

</section>
<section class="card">
 <div class="stage"><video id="video" autoplay muted playsinline></video><canvas id="canvas" width="320" height="256"></canvas></div>
 <div class="bar"><span id="message">空转模式：填写设备 IP 后连接</span><span id="timer">00:00</span></div>
 <div class="bar"><span>录像保存位置</span><span id="savePath">C:\Users\your_user\Desktop</span></div>
 <div class="controls">
  <button id="start" class="green">开启图传</button><button id="stop" class="red">关闭图传</button>
  <button id="record" class="green" disabled>重新开始录屏</button><button id="recordStop" class="red" disabled>停止并保存</button>
 </div>

 <a id="download">下载录像</a>
</section>
<p class="hint">本页在电脑本机运行。MaixCAM2 继续使用独立 YVU420SP 子通道进行 WebRTC 图传，不转换或阻塞 YOLO 的 RGB 主画面；视频接通后自动分块录像到 Windows 桌面。</p>
<script>
const $=id=>document.getElementById(id),ip=$('ip'),device=$('device'),signal=$('signal'),picture=$('picture'),message=$('message'),video=$('video'),canvas=$('canvas'),ctx=canvas.getContext('2d');
let statusData=null,pc=null,ws=null,reachable=false,streamActive=false,polling=false,recorder=null,recordingSession=null,recordingSequence=0,uploadQueue=Promise.resolve(),timerHandle=null,startedAt=0,streamStartPending=false,lastAutoStreamAttempt=0,autoStreamEnabled=true,autoRecordEnabled=true;

ip.value=localStorage.getItem('maixcam2.ip')||'10.218.176.155';
function mark(el,text,mode){el.textContent=text;el.className=`state ${mode}`}
function host(){return ip.value.trim().replace(/^https?:\/\//,'').split('/')[0].split(':')[0]}
function proxy(path){return `${path}?ip=${encodeURIComponent(host())}`}
async function receiverApi(path,options={}){const response=await fetch(path,options);const data=await response.json();if(!response.ok||!data.ok)throw new Error(data.error||'request failed');return data}
function closePeer(){if(recorder&&recorder.state==='recording')recorder.stop();if(ws){try{ws.close()}catch(_){}}if(pc){try{pc.close()}catch(_){}}ws=null;pc=null;video.srcObject=null;mark(signal,'信令：未连接','offline');mark(picture,'视频：无画面','offline');$('record').disabled=true}
function waitIce(connection){if(connection.iceGatheringState==='complete')return Promise.resolve();return new Promise(resolve=>{const f=()=>{if(connection.iceGatheringState==='complete'){connection.removeEventListener('icegatheringstatechange',f);resolve()}};connection.addEventListener('icegatheringstatechange',f)})}
function connectSignal(){if(!reachable||!streamActive||ws)return;mark(signal,'信令：连接中','waiting');const id=crypto.randomUUID().replaceAll('-','').slice(0,14);ws=new WebSocket(`ws://${host()}:__SIGNALING_PORT__/${id}`);ws.onopen=()=>{mark(signal,'信令：已连接','online');message.textContent='设备在线，等待视频';ws.send(JSON.stringify({id:'server',type:'request'}))};ws.onerror=()=>mark(signal,'信令：失败','offline');ws.onclose=()=>{ws=null;mark(signal,'信令：未连接','offline')};ws.onmessage=async event=>{if(typeof event.data!=='string')return;const offer=JSON.parse(event.data);if(offer.type!=='offer')return;if(pc)pc.close();pc=new RTCPeerConnection({bundlePolicy:'max-bundle',iceServers:[{urls:['stun:stun.l.google.com:19302']}]});pc.ontrack=e=>{video.srcObject=e.streams[0];video.play().catch(()=>{});mark(picture,'视频：运行中','online');message.textContent='图传运行中，正在自动录制';$('record').disabled=false;if(autoRecordEnabled)startRecording().catch(error=>{message.textContent=`自动录制失败：${error.message}`})};pc.onconnectionstatechange=()=>{if(['failed','disconnected','closed'].includes(pc.connectionState)){mark(picture,`视频：${pc.connectionState}`,'offline');$('record').disabled=true}};await pc.setRemoteDescription(offer);await pc.setLocalDescription(await pc.createAnswer());await waitIce(pc);ws.send(JSON.stringify({id:'server',type:pc.localDescription.type,sdp:pc.localDescription.sdp}))}}
async function poll(){if(polling||!host())return;polling=true;try{const response=await fetch(proxy('/api/status'),{cache:'no-store'});const data=await response.json();if(!response.ok||!data.ok)throw new Error(data.error||'unreachable');statusData=data.status;reachable=true;mark(device,`设备：在线 ${host()}`,'online');streamActive=!!statusData.stream_active;if(streamActive&&autoStreamEnabled)connectSignal();else if(ws||pc)closePeer();if(statusData.stream_error)message.textContent=`图传错误：${statusData.stream_error}`;else if(streamActive&&autoStreamEnabled)message.textContent='设备在线，正在自动连接视频';else message.textContent='设备在线，图传接收已暂停'}catch(_){if(reachable)closePeer();reachable=false;statusData=null;streamActive=false;mark(device,`设备：离线 ${host()}`,'offline');message.textContent='空转模式：设备未运行或 IP 不可达'}finally{polling=false}}
$('connect').onclick=async()=>{if(!host()){message.textContent='请填写设备 IP';return}localStorage.setItem('maixcam2.ip',host());autoStreamEnabled=true;autoRecordEnabled=true;closePeer();mark(device,'设备：检测中','waiting');await poll()};


async function command(action){if(!host())throw new Error('请先填写设备 IP');const response=await fetch(proxy(`/api/stream/${action}`),{method:'POST'});const data=await response.json();if(!response.ok||!data.ok)throw new Error(data.error||'command failed');return data}
$('start').onclick=async()=>{autoStreamEnabled=true;autoRecordEnabled=true;try{await command('start');message.textContent='开启请求已发送';await poll()}catch(e){message.textContent=`开启失败：${e.message}`}};
$('stop').onclick=async()=>{autoStreamEnabled=false;autoRecordEnabled=false;if(recorder&&recorder.state==='recording')recorder.stop();closePeer();try{await command('stop');message.textContent='关闭请求已发送';await poll()}catch(e){message.textContent=`关闭失败：${e.message}`}};

function point(p,d){return[p[0]*canvas.width/d.frame_width,p[1]*canvas.height/d.frame_height]}
function overlay(d){
 if(!d||!d.frame_width)return;
 const a=point(d.axis_start,d),b=point(d.axis_end,d);
 const dx=b[0]-a[0],dy=b[1]-a[1];
 const axisLength=Math.max(.001,Math.hypot(dx,dy));
 const zero=-d.axis_start_cm/(d.axis_end_cm-d.axis_start_cm);
 const zeroX=a[0]+zero*dx;
 const panelHeight=Math.max(29,Math.round(canvas.height*.14));
 const panelTop=canvas.height-panelHeight;
 const baseline=canvas.height-6;
 ctx.fillStyle='rgba(0,0,0,.82)';
 ctx.fillRect(0,panelTop,canvas.width,panelHeight);
 const unitX=dx/axisLength;
 const scale=Math.max(.1,Number(d.scale_px_per_cm||1))*canvas.width/d.frame_width;
 const rulerX=cm=>zeroX+unitX*cm*scale;
 const minCm=Number(d.ruler_min_cm),maxCm=Number(d.ruler_max_cm);
 const ticks=[[minCm,minCm+'cm','#00dcff'],[0,'0cm','#ffdc00'],[maxCm,'+'+maxCm+'cm','#00dcff']];
 ctx.font='12px sans-serif';
 ctx.textAlign='center';
 ctx.textBaseline='top';
 for(const tick of ticks){
  const x=rulerX(tick[0]);
  ctx.strokeStyle=tick[2];
  ctx.lineWidth=tick[0]===0?2:1;
  ctx.beginPath();
  ctx.moveTo(x,baseline-(tick[0]===0?13:8));
  ctx.lineTo(x,baseline);
  ctx.stroke();
  ctx.fillStyle=tick[2];
  ctx.fillText(tick[1],x,panelTop+2);
 }
 ctx.strokeStyle='#00dcff';
 ctx.lineWidth=2;
 ctx.beginPath();
 ctx.moveTo(rulerX(minCm),baseline);
 ctx.lineTo(rulerX(maxCm),baseline);
 ctx.stroke();
 if(d.position_cm!==null){
  ctx.fillStyle='#00eb50';
  ctx.beginPath();
  ctx.arc(rulerX(Number(d.position_cm)),baseline,4,0,Math.PI*2);
  ctx.fill();
 }
 ctx.fillStyle='rgba(0,0,0,.82)';
 ctx.fillRect(0,0,canvas.width,20);
 ctx.fillStyle='#00eb50';
 ctx.font='12px sans-serif';
 ctx.textAlign='left';
 ctx.textBaseline='top';
 ctx.fillText('FPS '+Number(d.fps||0).toFixed(1),5,3);
}
function render(){if(video.readyState>=2)ctx.drawImage(video,0,0,canvas.width,canvas.height);else{ctx.fillStyle='#000';ctx.fillRect(0,0,canvas.width,canvas.height);ctx.fillStyle='#79838d';ctx.font='16px sans-serif';ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillText(reachable?'设备在线，等待视频流':'空转模式：等待设备连接',canvas.width/2,canvas.height/2)}overlay(statusData);requestAnimationFrame(render)}requestAnimationFrame(render);
function tick(){const s=Math.floor((Date.now()-startedAt)/1000);$('timer').textContent=`${String(Math.floor(s/60)).padStart(2,'0')}:${String(s%60).padStart(2,'0')}`}
function recordingType(){if(typeof MediaRecorder==='undefined')return'';return['video/webm;codecs=vp8','video/webm','video/mp4'].find(type=>MediaRecorder.isTypeSupported(type))||''}
async function uploadChunk(blob,sequence){let lastError=null;for(let attempt=0;attempt<3;attempt++){try{return await receiverApi(`/api/recording/chunk?session=${encodeURIComponent(recordingSession)}&sequence=${sequence}`,{method:'POST',headers:{'Content-Type':'application/octet-stream'},body:blob})}catch(error){lastError=error;await new Promise(resolve=>setTimeout(resolve,150*(attempt+1)))}}throw lastError}
async function startRecording(){if(recorder&&recorder.state==='recording')return;if(!canvas.captureStream||typeof MediaRecorder==='undefined')throw new Error('当前浏览器不支持录制');const type=recordingType(),info=await receiverApi('/api/recording/start',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({mime_type:type})});recordingSession=info.session_id;recordingSequence=0;uploadQueue=Promise.resolve();recorder=new MediaRecorder(canvas.captureStream(20),type?{mimeType:type}:undefined);recorder.ondataavailable=event=>{if(!event.data||!event.data.size||!recordingSession)return;const blob=event.data,sequence=recordingSequence++;uploadQueue=uploadQueue.then(()=>uploadChunk(blob,sequence)).catch(error=>{message.textContent=`录像写入失败：${error.message}`;autoRecordEnabled=false;if(recorder&&recorder.state==='recording')recorder.stop()})};recorder.onstop=async()=>{clearInterval(timerHandle);try{await uploadQueue;if(recordingSession){const result=await receiverApi('/api/recording/stop',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({session_id:recordingSession})});$('savePath').textContent=result.path;message.textContent=`录像已保存：${result.path}`}}catch(error){message.textContent=`录像结束失败：${error.message}`}finally{recordingSession=null;$('record').disabled=!streamActive;$('recordStop').disabled=true}};recorder.start(1000);startedAt=Date.now();tick();timerHandle=setInterval(tick,500);$('record').disabled=true;$('recordStop').disabled=false;$('savePath').textContent=info.path;message.textContent='正在自动录制，分块保存到桌面'}
$('record').onclick=()=>{autoRecordEnabled=true;startRecording().catch(error=>{message.textContent=`录制启动失败：${error.message}`})};$('recordStop').onclick=()=>{autoRecordEnabled=false;if(recorder&&recorder.state==='recording')recorder.stop()};
setInterval(poll,55);if(host())poll();
</script></main></body></html>""".replace("__SIGNALING_PORT__", str(DEVICE_SIGNALING_PORT))


def _valid_ip(value):
    try:
        ipaddress.ip_address(value)
        return value
    except ValueError:
        raise ValueError("设备 IP 格式无效")


def _device_request(ip, path, method="GET", data=None):
    ip = _valid_ip(ip)
    body = None if data is None else json.dumps(data).encode("utf-8")
    request = urllib.request.Request(
        "http://{}:{}{}".format(ip, DEVICE_HTTP_PORT, path),
        data=body,
        method=method,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_S) as response:
        raw = response.read()
        return json.loads(raw.decode("utf-8")) if raw else {}


def _recording_extension(mime_type):
    return ".mp4" if "mp4" in str(mime_type).lower() else ".webm"


def _start_recording(mime_type):
    RECORDING_DIR.mkdir(parents=True, exist_ok=True)
    session_id = uuid.uuid4().hex
    filename = "maixcam2-vision-{}-{}{}".format(
        datetime.now().strftime("%Y%m%d-%H%M%S-%f"),
        session_id[:6],
        _recording_extension(mime_type),
    )
    path = RECORDING_DIR / filename
    path.touch(exist_ok=False)
    with _recording_lock:
        _recording_sessions[session_id] = {"path": path, "next_sequence": 0}
    return {"session_id": session_id, "path": str(path)}


def _append_recording(session_id, sequence, payload):
    with _recording_lock:
        session = _recording_sessions.get(session_id)
        if session is None:
            raise ValueError("录像会话不存在或已经结束")
        if int(sequence) != session["next_sequence"]:
            raise ValueError("录像分块序号不连续")
        with session["path"].open("ab") as stream:
            stream.write(payload)
        session["next_sequence"] += 1
        return {
            "bytes": session["path"].stat().st_size,
            "next_sequence": session["next_sequence"],
        }


def _finish_recording(session_id):
    with _recording_lock:
        session = _recording_sessions.pop(session_id, None)
    if session is None:
        raise ValueError("录像会话不存在或已经结束")
    return {"path": str(session["path"]), "bytes": session["path"].stat().st_size}

class ReceiverHandler(BaseHTTPRequestHandler):

    def _json(self, status, value):
        body = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _ip(self):
        return parse_qs(urlparse(self.path).query).get("ip", [""])[0]

    def _body(self):
        length = int(self.headers.get("Content-Length", "0"))
        return json.loads(self.rfile.read(length).decode("utf-8")) if length else {}

    def _raw_body(self):
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > MAX_RECORDING_CHUNK_BYTES:
            raise ValueError("录像分块大小无效")
        data = self.rfile.read(length)
        if len(data) != length:
            raise ValueError("录像分块接收不完整")
        return data

    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            body = PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if path == "/api/status":
            try:
                self._json(200, {"ok": True, "status": _device_request(self._ip(), "/status.json")})
            except Exception as exc:
                self._json(503, {"ok": False, "error": str(exc)})
            return
        if path == "/healthz":
            self._json(
                200,
                {
                    "ok": True,
                    "computer_receiver": True,
                    "recording_directory": str(RECORDING_DIR),
                },
            )
            return
        self.send_error(404)

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            if path in ("/api/stream/start", "/api/stream/stop"):
                result = {"accepted": True}
            elif path == "/api/recording/start":
                result = _start_recording(self._body().get("mime_type", ""))
            elif path == "/api/recording/chunk":
                query = parse_qs(urlparse(self.path).query)
                session_id = query.get("session", [""])[0]
                sequence = int(query.get("sequence", ["-1"])[0])
                result = _append_recording(session_id, sequence, self._raw_body())
            elif path == "/api/recording/stop":
                result = _finish_recording(self._body().get("session_id", ""))

            else:
                self.send_error(404)
                return
            self._json(200, {"ok": True, "device": result})
        except Exception as exc:
            self._json(503, {"ok": False, "error": str(exc)})

    def log_message(self, _format, *_args):
        pass


def main():
    server = ThreadingHTTPServer((HOST, PORT), ReceiverHandler)
    print("MaixCAM2 wireless receiver: http://{}:{}".format(HOST, PORT))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
