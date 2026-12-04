#!/usr/bin/env python3
"""Philips LAN Mirror — local screen sharing. Stop with Ctrl+C."""
import argparse, ipaddress, json, socket, struct, subprocess, sys, threading, webbrowser, zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MAC_IP = None
TV_IP = None
HTTP_PORT = 8765
STUN_PORT = 3478
VERBOSE = False
VERSION = '0.1.0-beta'
MAGIC = 0x2112A442
state = {'epoch': 0, 'offer': None, 'answer': None}
reference_png = None
lock = threading.Lock()
stun = None

def stun_server():
    while True:
        try:
            data, addr = stun.recvfrom(2048)
        except OSError:
            return
        if addr[0] not in (MAC_IP, TV_IP) or len(data) < 20:
            continue
        kind, length, cookie = struct.unpack('!HHI', data[:8])
        if kind != 1 or cookie != MAGIC or length != len(data)-20:
            continue
        txid = data[8:20]
        ip = struct.unpack('!I', socket.inet_aton(addr[0]))[0]
        value = struct.pack('!BBHI', 0, 1, addr[1] ^ (MAGIC >> 16), ip ^ MAGIC)
        attr = struct.pack('!HH', 0x0020, len(value)) + value
        packet = struct.pack('!HHI', 0x0101, len(attr)+8, MAGIC) + txid + attr
        packet += struct.pack('!HHI', 0x8028, 4, zlib.crc32(packet) ^ 0x5354554e)
        try:
            stun.sendto(packet, addr)
        except OSError:
            return

HTML = r'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Philips LAN Mirror</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#090b10;color:#eee;font:22px Arial,sans-serif}#panel{padding:24px}button{padding:12px 22px;font-size:20px;margin:6px;cursor:pointer}#video{position:fixed;inset:0;width:100%;height:100%;object-fit:contain;background:#000;display:none}#controls{position:fixed;top:8px;right:8px;z-index:2}#note,.note{font-size:16px;color:#b4b4b4}#status{white-space:pre-wrap;overflow-wrap:anywhere}button:focus{outline:3px solid #5ef}button{background:#202b38;color:#f4f7fb;border:1px solid #435368;border-radius:8px}button:disabled{opacity:.45}#panel{max-width:900px;margin:0 auto;padding:40px 24px}#panel h2{font-size:36px;margin:12px 0}#start{background:#176bdb;border-color:#5394ee}#controls{max-width:95%;background:rgba(9,11,16,.9);border-radius:10px;padding:5px;text-align:right}#diagnosticPanel,#sourceDiagnostics{padding:6px}#note,.note{line-height:1.5}a{color:#92c5ff}
</style>
<div id="panel"><h2>Philips LAN Mirror</h2><p id="note">Local screen sharing · v0.1.0-beta</p><p id="status">Starting...</p><div id="senderControls" hidden><button id="start">Start sharing</button><button id="stop" disabled>Stop sharing</button><button id="sourceDiagToggle">Diagnostics</button><div id="sourceDiagnostics" hidden><button id="sourceMeasure">Measure source RGB</button><button id="savePNG">Capture reference PNG</button> <a href="/test" target="_blank" rel="noopener">RGB test pattern</a></div><p class="help">TV receiver: <strong>__RECEIVER_URL__</strong></p><p class="note">For sound, choose a Chrome tab and enable Share tab audio. You can also share a window or entire screen.</p></div></div>
<video id="video" autoplay playsinline muted></video><audio id="audio" autoplay muted style="display:none"></audio><div id="controls" hidden><button id="sound">Enable sound</button><button id="full">Full screen</button><button id="calToggle">Color calibration</button><button id="glMode">WebGL: Off</button><button id="diagToggle">Diagnostics</button><button id="hide">Hide controls</button><div id="diagnosticPanel" hidden><button id="colorMode">CSS color: Off</button><button id="measure">Measure RGB</button><button id="comparePNG">Show PNG</button><button id="refToggle">Reference</button></div><div id="calPanel" hidden style="background:#171717;padding:8px;text-align:right"><button id="calGamma">Shadow gamma: 1.30</button><button id="calSat">Saturation: 0.95</button><button id="calBlack">Black threshold: 11</button><button id="calReset">Reset neutral</button><button id="calPreset">Philips 9308 preset</button><p style="font-size:16px;margin:4px;color:#ddd">Applies only in WebGL 16–235 mode.</p></div></div>
<div id="colorReference" style="display:none;position:fixed;bottom:0;left:0;width:100%;height:24%;z-index:3;pointer-events:none;flex-direction:column;background:#000"><div style="background:#444;color:white;text-align:center;font: bold 18px Arial;padding:5px">TV NATIVE REFERENCE — RGB</div><div style="display:flex;flex:1"><div style="flex:1;min-width:0;background:rgb(0,0,0);color:#fff;padding:12px 0;text-align:center;font: bold 16px Arial">0</div><div style="flex:1;min-width:0;background:rgb(8,8,8);color:#fff;padding:12px 0;text-align:center;font: bold 16px Arial">8</div><div style="flex:1;min-width:0;background:rgb(16,16,16);color:#fff;padding:12px 0;text-align:center;font: bold 16px Arial">16</div><div style="flex:1;min-width:0;background:rgb(24,24,24);color:#fff;padding:12px 0;text-align:center;font: bold 16px Arial">24</div><div style="flex:1;min-width:0;background:rgb(32,32,32);color:#fff;padding:12px 0;text-align:center;font: bold 16px Arial">32</div><div style="flex:1;min-width:0;background:rgb(64,64,64);color:#fff;padding:12px 0;text-align:center;font: bold 16px Arial">64</div><div style="flex:1;min-width:0;background:rgb(235,235,235);color:#000;padding:12px 0;text-align:center;font: bold 16px Arial">235</div><div style="flex:1;min-width:0;background:rgb(255,255,255);color:#000;padding:12px 0;text-align:center;font: bold 16px Arial">255</div></div></div>
<canvas id="glVideo" style="display:none;position:fixed;inset:0;width:100%;height:100%;object-fit:contain;background:#000;z-index:1"></canvas>
<canvas id="snapshot" style="display:none;position:fixed;inset:0;width:100%;height:100%;object-fit:contain;background:#000;z-index:1"></canvas>
<img id="nativePNG" alt="Source PNG reference" style="display:none;position:fixed;inset:0;width:100%;height:100%;object-fit:contain;background:#000;z-index:1">
<script>
var sender = location.pathname === '/send';
var statusBox = document.getElementById('status'), panel = document.getElementById('panel');
var video = document.getElementById('video'), controls = document.getElementById('controls');
var audio = document.getElementById('audio');
var start = document.getElementById('start'), stop = document.getElementById('stop');
var pc = null, stream = null, run = 0, activeId = null, soundOn = false;
function status(s){statusBox.textContent=s;}
function toggle(id){var el=document.getElementById(id);el.hidden=!el.hidden;}
document.getElementById('sourceDiagToggle').onclick=function(){toggle('sourceDiagnostics');};
document.getElementById('diagToggle').onclick=function(){toggle('diagnosticPanel');};
function sleep(ms){return new Promise(function(r){setTimeout(r,ms);});}
async function request(path, data){
    var opts={cache:'no-store'};
    if(data !== undefined){opts.method='POST';opts.headers={'Content-Type':'application/json'};opts.body=JSON.stringify(data);}
    var r=await fetch(path,opts);if(!r.ok)throw Error('HTTP '+r.status);return r.json();
}
function closePC(){if(pc){pc.oniceconnectionstatechange=null;pc.ontrack=null;pc.close();pc=null;}}
function makePC(){return new RTCPeerConnection({iceServers:[{urls:'stun:__STUN_ADDRESS__'}]});}
async function gather(p){
    for(var i=0;i<150;i++){
        if(p.iceGatheringState==='complete')break;
        if(p.signalingState==='closed')throw Error('Session closed');
        await sleep(100);
    }
    var d=p.localDescription;
    if(!d || !/^a=candidate:/m.test(d.sdp))throw Error('No ICE candidate found');
    return {type:d.type,sdp:d.sdp};
}
function preferH264(tr){
    if(!tr.setCodecPreferences)return;
    var codecs=RTCRtpReceiver.getCapabilities('video').codecs.slice();
    function priority(c){
        var f=c.sdpFmtpLine||'';
        if(c.mimeType.toLowerCase()!=='video/h264'||f.indexOf('packetization-mode=1')<0)return 3;
        if(/profile-level-id=6400/i.test(f))return 0;
        if(/profile-level-id=4d00/i.test(f))return 1;
        if(/profile-level-id=42e0/i.test(f))return 2;
        return 3;
    }
    codecs.sort(function(a,b){return priority(a)-priority(b);});
    try{tr.setCodecPreferences(codecs);}catch(e){console.warn(e);}
}
async function tune(p){
    var s=p.getSenders().find(function(x){return x.track && x.track.kind==='video';});
    if(!s)return;
    var q=s.getParameters();if(!q.encodings||!q.encodings.length)return;
    q.encodings[0].maxBitrate=6000000;q.encodings[0].maxFramerate=30;q.encodings[0].scaleResolutionDownBy=1;q.degradationPreference='maintain-resolution';
    try{await s.setParameters(q);}catch(e){console.warn('Quality settings:',e);}
}
async function stopSharing(){
    ++run;var id=activeId;activeId=null;closePC();
    if(stream){stream.getTracks().forEach(function(t){t.onended=null;t.stop();});stream=null;}
    start.disabled=false;stop.disabled=true;status('Sharing stopped. Choose a new source.');
    if(id)try{await request('/stop',{id:id});}catch(e){console.warn(e);}
}
async function startSharing(){
    start.disabled=true;stop.disabled=true;var my=++run;
    try{
        var captured=await navigator.mediaDevices.getDisplayMedia({video:{width:{ideal:1920},height:{ideal:1080},frameRate:{ideal:30,max:30}},audio:true});
        if(my!==run){captured.getTracks().forEach(function(t){t.stop();});return;}
        stream=captured;stop.disabled=false;
        var vt=stream.getVideoTracks()[0];vt.contentHint='motion';vt.onended=stopSharing;
        var epoch=-1, p=null, answered=false, deadline=0;
        while(my===run){
            var st=await request('/state');if(my!==run)return;
            if(st.epoch!==epoch || !p || (p.iceConnectionState==='failed')){
                closePC();p=pc=makePC();epoch=st.epoch;answered=false;
                activeId=Date.now().toString(36)+'-'+Math.random().toString(36).slice(2);
                var id=activeId;
                var videoStream=new MediaStream([vt]);
                var tr=p.addTransceiver(vt,{direction:'sendonly',streams:[videoStream]});preferH264(tr);
                stream.getAudioTracks().forEach(function(t){var audioStream=new MediaStream([t]);p.addTransceiver(t,{direction:'sendonly',streams:[audioStream]});});
                status('Connecting. Audio track: '+(stream.getAudioTracks().length?'yes':'no'));
                await p.setLocalDescription(await p.createOffer());var offer=await gather(p);if(my!==run)return;
                var ack=await request('/offer',{id:id,epoch:epoch,sdp:offer});
                if(my!==run){await request('/stop',{id:id});return;}
                if(!ack.ok){epoch=-1;continue;}
                deadline=Date.now()+45000;
            }else if(!answered && st.answer && st.answer.id===activeId){
                await p.setRemoteDescription(st.answer.sdp);if(my!==run)return;answered=true;await tune(p);
            }else if(!answered && Date.now()>deadline){status('Waiting for TV. Check the receiver URL.');}
            if(answered)status('WebRTC: '+p.iceConnectionState+' | Audio track: '+(stream.getAudioTracks().length?'yes':'no'));
            await sleep(500);
        }
    }catch(e){if(my===run){await stopSharing();status('Error: '+e.message);}}
}
var colorModes=[{label:'Off',filter:'none'},{label:'16–235',filter:'contrast(1.143498) brightness(1.018265)'},{label:'24–235',filter:'contrast(1.231884) brightness(0.981043)'}];
var colorIndex=0, referenceOn=false;
var colorButton=document.getElementById('colorMode');
colorButton.onclick=function(){
    hideSnapshot();
    setGLMode(0);
    colorIndex=(colorIndex+1)%colorModes.length;
    var m=colorModes[colorIndex];
    video.style.webkitFilter=m.filter;video.style.filter=m.filter;
    colorButton.textContent='CSS color: '+m.label;
    request('/metrics',{event:'color-mode',mode:m.label,filter:m.filter,computed:getComputedStyle(video).filter||getComputedStyle(video).webkitFilter||null}).catch(function(){});
};
document.getElementById('refToggle').onclick=function(){referenceOn=!referenceOn;document.getElementById('colorReference').style.display=referenceOn?'flex':'none';};

var expected=[[0, 0, 0], [8, 8, 8], [16, 16, 16], [24, 24, 24], [32, 32, 32], [64, 64, 64], [235, 235, 235], [255, 255, 255], [10, 10, 10], [16, 16, 16], [16, 24, 32], [128, 128, 128], [192, 32, 32], [32, 192, 32], [32, 32, 192], [192, 160, 128]];
var snapshot=document.getElementById('snapshot');
var measure=document.getElementById('measure');
function sampleRGB(v,c){
    if(v.readyState<2 || !v.videoWidth)throw Error('No video frame yet');
    c.width=v.videoWidth;c.height=v.videoHeight;
    var ctx=c.getContext('2d');ctx.drawImage(v,0,0,c.width,c.height);
    var rows=expected.map(function(rgb,i){
        var x=Math.floor((i%8+0.5)*c.width/8),y=Math.floor((Math.floor(i/8)+0.5)*c.height/2);
        var d=ctx.getImageData(x-2,y-2,5,5).data, sum=[0,0,0];
        for(var j=0;j<d.length;j+=4){for(var k=0;k<3;k++)sum[k]+=d[j+k];}
        return {patch:i+1,expected:rgb,measured:sum.map(function(n){return Math.round(n/25);})};
    });
    return {width:c.width,height:c.height,patches:rows};
}
function hideSnapshot(){snapshot.style.display='none';measure.textContent='Measure RGB';}
measure.onclick=async function(){
    if(snapshot.style.display==='block'){hideSnapshot();return;}
    setGLMode(0);
    try{
        var result=sampleRGB(video,snapshot);
        result.event='rgb-tv';result.cssMode=colorModes[colorIndex].label;
        snapshot.style.display='block';measure.textContent='Return to live';
        await request('/metrics',result);
    }catch(e){measure.textContent='Measurement error';request('/metrics',{event:'rgb-error',error:e.message}).catch(function(){});}
};
snapshot.onclick=function(){controls.hidden=false;};
document.getElementById('sourceMeasure').onclick=async function(){
    var v=document.createElement('video');
    try{
        if(!stream || !stream.getVideoTracks().length)throw Error('Share a source first');
        v.muted=true;v.playsInline=true;v.style.cssText='position:fixed;width:2px;height:2px;bottom:0;left:0;opacity:0.01;pointer-events:none';
        document.body.appendChild(v);v.srcObject=new MediaStream([stream.getVideoTracks()[0]]);
        await v.play();
        for(var i=0;i<30 && v.readyState<2;i++)await sleep(100);
        var result=sampleRGB(v,document.createElement('canvas'));
        console.log('RGB MAC',JSON.stringify(result));console.table(result.patches);
    }catch(e){console.error('RGB MAC:',e);}
    finally{v.pause();v.srcObject=null;v.remove();}
};


// Lossless reference from the sender's captured RGB frame, not a second encoding.
var nativePNG=document.getElementById('nativePNG'),comparePNG=document.getElementById('comparePNG');
var pngRequest=0;
function hidePNG(){++pngRequest;nativePNG.style.display='none';nativePNG.removeAttribute('src');comparePNG.textContent='Show PNG';}
nativePNG.onclick=function(){controls.hidden=false;};
document.getElementById('savePNG').onclick=async function(){
    var b=this,v=document.createElement('video'),id=activeId;
    b.disabled=true;
    try{
        if(!stream || !id)throw Error('Start sharing first');
        v.muted=true;v.playsInline=true;v.style.cssText='position:fixed;width:2px;height:2px;bottom:0;left:0;opacity:0.01;pointer-events:none';
        document.body.appendChild(v);v.srcObject=new MediaStream([stream.getVideoTracks()[0]]);
        await v.play();
        for(var i=0;i<30 && v.readyState<2;i++)await sleep(100);
        if(v.readyState<2 || !v.videoWidth)throw Error('No video frame');
        var c=document.createElement('canvas');c.width=v.videoWidth;c.height=v.videoHeight;c.getContext('2d').drawImage(v,0,0);
        var blob=await new Promise(function(resolve){c.toBlob(resolve,'image/png');});
        if(!blob || activeId!==id)throw Error('Reference capture failed');
        var r=await fetch('/reference.png',{method:'POST',headers:{'Content-Type':'image/png','X-Stream-Id':id},body:blob,cache:'no-store'});
        if(!r.ok)throw Error('HTTP '+r.status);
        b.textContent='PNG ready';
    }catch(e){b.textContent='PNG error: '+e.message;}
    finally{v.pause();v.srcObject=null;v.remove();b.disabled=false;}
};
comparePNG.onclick=function(){
    if(nativePNG.style.display==='block'){hidePNG();return;}
    setGLMode(2);var token=++pngRequest;
    comparePNG.textContent='Loading PNG';
    nativePNG.onload=function(){if(token!==pngRequest)return;nativePNG.style.display='block';comparePNG.textContent='Show WebGL';};
    nativePNG.onerror=function(){if(token!==pngRequest)return;hidePNG();comparePNG.textContent='No PNG — capture on sender';};
    nativePNG.src='/reference.png?t='+Date.now();
};

// Alternative display path. No changes to capture, encoding or audio.
var glCanvas=document.getElementById('glVideo'),glButton=document.getElementById('glMode');
var glMode=0,gl=null,glProgram=null,glTexture=null,glUniform=null,glLoop=0,glLast=-1,glReport=false;
var gammaSteps=[1,1.08,1.15,1.22,1.30,0.92],satSteps=[1,1.05,1.10,1.15,1.20,0.95],blackSteps=[0,4,8,9,10,11,12,13,14,16];
var gammaIndex=4,satIndex=5,blackIndex=5,calGammaUniform=null,calSatUniform=null,calBlackUniform=null;
var calPanel=document.getElementById('calPanel');
function updateCalibration(){
    document.getElementById('calGamma').textContent='Shadow gamma: '+gammaSteps[gammaIndex].toFixed(2);
    document.getElementById('calSat').textContent='Saturation: '+satSteps[satIndex].toFixed(2);
    document.getElementById('calBlack').textContent='Black threshold: '+blackSteps[blackIndex];
    if(glMode!==2 || nativePNG.style.display==='block')setGLMode(2);else glLast=-1;
    request('/metrics',{event:'calibration',gammaExponent:gammaSteps[gammaIndex],saturation:satSteps[satIndex],blackLevel:blackSteps[blackIndex]}).catch(function(){});
}
document.getElementById('calToggle').onclick=function(){calPanel.hidden=!calPanel.hidden;if(!calPanel.hidden&&glMode!==2)setGLMode(2);};
document.getElementById('calGamma').onclick=function(){gammaIndex=(gammaIndex+1)%gammaSteps.length;updateCalibration();};
document.getElementById('calSat').onclick=function(){satIndex=(satIndex+1)%satSteps.length;updateCalibration();};
document.getElementById('calBlack').onclick=function(){blackIndex=(blackIndex+1)%blackSteps.length;updateCalibration();};
document.getElementById('calReset').onclick=function(){gammaIndex=satIndex=blackIndex=0;updateCalibration();};
document.getElementById('calPreset').onclick=function(){gammaIndex=4;satIndex=5;blackIndex=5;updateCalibration();};
function initGL(){
    gl=glCanvas.getContext('webgl',{alpha:false,antialias:false,preserveDrawingBuffer:false}) || glCanvas.getContext('experimental-webgl',{alpha:false,antialias:false});
    if(!gl)throw Error('WebGL unavailable');
    function compile(type,src){var sh=gl.createShader(type);gl.shaderSource(sh,src);gl.compileShader(sh);if(!gl.getShaderParameter(sh,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(sh));return sh;}
    var vs=compile(gl.VERTEX_SHADER,'attribute vec2 p; varying vec2 uv; void main(){gl_Position=vec4(p,0.0,1.0);uv=vec2((p.x+1.0)*0.5,(1.0-p.y)*0.5);}');
    var fs=compile(gl.FRAGMENT_SHADER,'precision mediump float; varying vec2 uv; uniform sampler2D tex; uniform float expandRange; uniform float calGamma; uniform float calSat; uniform float calBlack; void main(){vec3 c=texture2D(tex,uv).rgb; if(expandRange>0.5){c=clamp((c*255.0-16.0)/219.0,0.0,1.0); if(calBlack>0.0)c=clamp((c-vec3(calBlack))/(1.0-calBlack),0.0,1.0); if(abs(calGamma-1.0)>0.001)c=pow(c,vec3(calGamma)); if(abs(calSat-1.0)>0.001){float y=dot(c,vec3(0.2126,0.7152,0.0722));c=clamp(vec3(y)+(c-vec3(y))*calSat,0.0,1.0);}}gl_FragColor=vec4(c,1.0);}');
    glProgram=gl.createProgram();gl.attachShader(glProgram,vs);gl.attachShader(glProgram,fs);gl.linkProgram(glProgram);if(!gl.getProgramParameter(glProgram,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(glProgram));gl.useProgram(glProgram);
    var b=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,b);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,1,-1,-1,1,1,1]),gl.STATIC_DRAW);var loc=gl.getAttribLocation(glProgram,'p');gl.enableVertexAttribArray(loc);gl.vertexAttribPointer(loc,2,gl.FLOAT,false,0,0);
    glTexture=gl.createTexture();gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,glTexture);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.LINEAR);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE);gl.uniform1i(gl.getUniformLocation(glProgram,'tex'),0);glUniform=gl.getUniformLocation(glProgram,'expandRange');calGammaUniform=gl.getUniformLocation(glProgram,'calGamma');calSatUniform=gl.getUniformLocation(glProgram,'calSat');calBlackUniform=gl.getUniformLocation(glProgram,'calBlack');
}
function setGLMode(mode){
    hidePNG();
    if(glLoop){cancelAnimationFrame(glLoop);glLoop=0;}
    glMode=mode;glLast=-1;glReport=true;
    glButton.textContent=['WebGL: Off','WebGL: Raw','WebGL: 16–235'][mode];
    glCanvas.style.display=mode?'block':'none';if(mode!==2)calPanel.hidden=true;
    if(!mode)return;
    hideSnapshot();colorIndex=0;colorButton.textContent='CSS color: Off';video.style.filter='none';video.style.webkitFilter='none';
    try{if(!glProgram)initGL();glLoop=requestAnimationFrame(drawGL);}catch(e){setGLMode(0);glButton.textContent='WebGL error';request('/metrics',{event:'webgl-error',error:String(e)}).catch(function(){});}
}
function drawGL(){
    glLoop=0;if(!glMode)return;
    try{
        if(video.readyState>=2 && video.videoWidth && (video.currentTime!==glLast || glReport)){
            glLast=video.currentTime;
            if(glCanvas.width!==video.videoWidth || glCanvas.height!==video.videoHeight){glCanvas.width=video.videoWidth;glCanvas.height=video.videoHeight;}
            gl.viewport(0,0,glCanvas.width,glCanvas.height);gl.useProgram(glProgram);gl.bindTexture(gl.TEXTURE_2D,glTexture);gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,video);gl.uniform1f(glUniform,glMode===2?1:0);gl.uniform1f(calGammaUniform,gammaSteps[gammaIndex]);gl.uniform1f(calSatUniform,satSteps[satIndex]);gl.uniform1f(calBlackUniform,blackSteps[blackIndex]/255);gl.drawArrays(gl.TRIANGLE_STRIP,0,4);
            if(glReport){
                var err=gl.getError();if(err!==gl.NO_ERROR)throw Error('WebGL error code '+err);
                var pixels=expected.map(function(rgb,i){var d=new Uint8Array(4);gl.readPixels(Math.floor((i%8+0.5)*glCanvas.width/8),Math.floor((1-(Math.floor(i/8)+0.5)/2)*glCanvas.height),1,1,gl.RGBA,gl.UNSIGNED_BYTE,d);return {patch:i+1,expected:rgb,measured:[d[0],d[1],d[2]]};});
                glReport=false;request('/metrics',{event:'rgb-webgl',mode:glMode===2?'16–235':'Raw',width:glCanvas.width,height:glCanvas.height,patches:pixels}).catch(function(){});
            }
        }
        glLoop=requestAnimationFrame(drawGL);
    }catch(e){setGLMode(0);glButton.textContent='WebGL error';request('/metrics',{event:'webgl-error',error:String(e)}).catch(function(){});}
}
glButton.onclick=function(){setGLMode((glMode+1)%3);};
glCanvas.onclick=function(){controls.hidden=false;};
glCanvas.addEventListener('webglcontextlost',function(e){e.preventDefault();setGLMode(0);glProgram=null;gl=null;glButton.textContent='WebGL context lost';});

function showVideo(){panel.style.display='none';video.style.display='block';controls.hidden=false;document.getElementById('colorReference').style.display=referenceOn?'flex':'none';}
function resetVideo(){setGLMode(0);hideSnapshot();document.getElementById('colorReference').style.display='none';video.pause();audio.pause();video.srcObject=null;audio.srcObject=null;video.style.display='none';controls.hidden=true;panel.style.display='block';}
async function receive(){
    var ready=await request('/ready',{}), epoch=ready.epoch, current=null;
    status('Waiting for screen sharing...');
    while(true){
        try{
            var st=await request('/state');if(st.epoch!==epoch){status('Receiver session replaced. Reload this page.');return;}
            var o=st.offer;
            if(!o){if(current){closePC();resetVideo();current=null;}status('Waiting for screen sharing...');}
            else if(o.id!==current){
                closePC();resetVideo();current=o.id;
                var p=pc=makePC();
                p.ontrack=function(e){
                    if(pc!==p)return;
                    var el=e.track.kind==='audio'?audio:video;
                    el.srcObject=new MediaStream([e.track]);
                    el.muted=el===video||!soundOn;
                    var play=el.play();
                    if(play)play.catch(function(err){console.warn('Playback:',err);el.muted=true;var retry=el.play();if(retry)retry.catch(function(){});});
                };
                p.oniceconnectionstatechange=function(){if(pc===p)status('WebRTC: '+p.iceConnectionState);};
                video.onplaying=function(){if(pc===p)showVideo();};
                await p.setRemoteDescription(o.sdp);tuneReceivers(p);await p.setLocalDescription(await p.createAnswer());
                var answer=await gather(p);await request('/answer',{id:o.id,epoch:epoch,sdp:answer});
            }
        }catch(e){resetVideo();closePC();status('Error: '+e.message+' — waiting for a new stream.');}
        await sleep(500);
    }
}
document.getElementById('sound').onclick=function(){var b=this;soundOn=!soundOn;video.muted=true;audio.muted=!soundOn;b.textContent=soundOn?'Mute sound':'Enable sound';if(audio.srcObject){var p=audio.play();if(p)p.catch(function(e){console.warn(e);soundOn=false;audio.muted=true;b.textContent='Enable sound';});}};
document.getElementById('full').onclick=function(){var el=nativePNG.style.display==='block'?nativePNG:(glMode?glCanvas:video);var f=el.requestFullscreen||el.webkitRequestFullscreen;if(f){var result=f.call(el);if(result&&result.catch)result.catch(function(e){console.warn(e);});}};
document.getElementById('hide').onclick=function(){controls.hidden=true;};
video.onclick=function(){controls.hidden=false;};

// Receiver statistics, collected locally and printed on the host.
var lastSample=null, busyStats=false;
var receiverSettings={};
function tuneReceivers(p){
    receiverSettings={};
    p.getReceivers().forEach(function(r){
        if(!r.track)return;
        var info={api:'unsupported', requestedMs:100};
        try{
            if('jitterBufferTarget' in r){r.jitterBufferTarget=100;info.api='jitterBufferTarget';info.readbackMs=r.jitterBufferTarget;}
            else if('playoutDelayHint' in r){r.playoutDelayHint=0.1;info.api='playoutDelayHint';info.readbackMs=r.playoutDelayHint*1000;}
        }catch(e){info.error=e.message;}
        receiverSettings[r.track.kind]=info;
    });
    request('/metrics',{event:'receiver-buffer-config',tracks:receiverSettings}).catch(function(e){console.warn(e);});
}
function delta(a,b,key){return a&&b&&typeof a[key]==='number'&&typeof b[key]==='number'?a[key]-b[key]:null;}
function ratio(n,d,k){return n!==null&&d!==null&&d>0?Math.round(n/d*k*100)/100:null;}
async function collectReceiverStats(){
    if(busyStats)return;
    var p=pc;
    if(!p||p.iceConnectionState==='closed'||!video.srcObject){lastSample=null;return;}
    busyStats=true;
    try{
        var report=await p.getStats(), v=null, a=null;
        report.forEach(function(s){if(s.type==='inbound-rtp'&&!s.isRemote){var kind=s.kind||s.mediaType;if(kind==='video')v=s;else if(kind==='audio')a=s;}});
        if(pc!==p||!v)return;
        var q=video.getVideoPlaybackQuality?video.getVideoPlaybackQuality():null;
        var old=lastSample&&lastSample.p===p&&lastSample.v.id===v.id?lastSample:null;
        lastSample={p:p,v:v,q:q,a:a};
        if(!old)return;
        var seconds=(v.timestamp-old.v.timestamp)/1000;
        var codec=report.get(v.codecId);
        var row={resolution:v.frameWidth&&v.frameHeight?v.frameWidth+'x'+v.frameHeight:video.videoWidth+'x'+video.videoHeight,
          codec:codec?codec.mimeType:null, decoder:v.decoderImplementation||null,
          hardware:typeof v.powerEfficientDecoder==='boolean'?v.powerEfficientDecoder:null,
          receivedFPS:ratio(delta(v,old.v,'framesReceived'),seconds,1),
          decodedFPS:ratio(delta(v,old.v,'framesDecoded'),seconds,1),
          dropped:delta(v,old.v,'framesDropped'),
          renderDropped:delta(q,old.q,'droppedVideoFrames'),
          freezes:delta(v,old.v,'freezeCount'),
          freezeMs:ratio(delta(v,old.v,'totalFreezesDuration'),1,1000),
          decodeMs:ratio(delta(v,old.v,'totalDecodeTime'),delta(v,old.v,'framesDecoded'),1000),
          bufferMs:ratio(delta(v,old.v,'jitterBufferDelay'),delta(v,old.v,'jitterBufferEmittedCount'),1000),
          jitterMs:typeof v.jitter==='number'?Math.round(v.jitter*1000*100)/100:null,
          packetsLost:delta(v,old.v,'packetsLost'),
          videoTargetMs:ratio(delta(v,old.v,'jitterBufferTargetDelay'),delta(v,old.v,'jitterBufferEmittedCount'),1000),
          videoMinBufferMs:ratio(delta(v,old.v,'jitterBufferMinimumDelay'),delta(v,old.v,'jitterBufferEmittedCount'),1000),
          audioMinBufferMs:ratio(delta(a,old.a,'jitterBufferMinimumDelay'),delta(a,old.a,'jitterBufferEmittedCount'),1000),
          audioPlaying:!!audio.srcObject&&!audio.muted&&!audio.paused,
          audioBufferMs:ratio(delta(a,old.a,'jitterBufferDelay'),delta(a,old.a,'jitterBufferEmittedCount'),1000),
          audioTargetMs:ratio(delta(a,old.a,'jitterBufferTargetDelay'),delta(a,old.a,'jitterBufferEmittedCount'),1000),
          audioJitterMs:a&&typeof a.jitter==='number'?Math.round(a.jitter*1000*100)/100:null,
          audioPacketsLost:delta(a,old.a,'packetsLost'),
          audioConcealedSamples:delta(a,old.a,'concealedSamples'),
          avPlayoutDiffMs:a&&typeof a.estimatedPlayoutTimestamp==='number'&&typeof v.estimatedPlayoutTimestamp==='number'?Math.round((a.estimatedPlayoutTimestamp-v.estimatedPlayoutTimestamp)*100)/100:null};
        await request('/metrics',row);
    }catch(e){console.warn('Receiver stats:',e);}
    finally{busyStats=false;}
}
if(!sender)setInterval(collectReceiverStats,2000);

if(sender){document.getElementById('senderControls').hidden=false;start.onclick=startSharing;stop.onclick=stopSharing;status('Ready. Choose a screen, window or tab.');}else{receive().catch(function(e){status('Error: '+e.message);});}
</script></html>'''

TEST_HTML = '<!doctype html><html lang="en"><meta charset="utf-8"><title>RGB 16 test</title><style>html,body{height:100%;margin:0}body{display:grid;grid-template-columns:repeat(8,1fr);grid-template-rows:repeat(2,1fr);font:bold 18px Arial}div{text-align:center;padding-top:12px;min-width:0;overflow:hidden}</style><div style="background:rgb(0,0,0);color:#fff">0,0,0</div><div style="background:rgb(8,8,8);color:#fff">8,8,8</div><div style="background:rgb(16,16,16);color:#fff">16,16,16</div><div style="background:rgb(24,24,24);color:#fff">24,24,24</div><div style="background:rgb(32,32,32);color:#fff">32,32,32</div><div style="background:rgb(64,64,64);color:#fff">64,64,64</div><div style="background:rgb(235,235,235);color:#000">235,235,235</div><div style="background:rgb(255,255,255);color:#000">255,255,255</div><div style="background:rgb(10,10,10);color:#fff">10,10,10</div><div style="background:rgb(16,16,16);color:#fff">16,16,16</div><div style="background:rgb(16,24,32);color:#fff">16,24,32</div><div style="background:rgb(128,128,128);color:#fff">128,128,128</div><div style="background:rgb(192,32,32);color:#fff">192,32,32</div><div style="background:rgb(32,192,32);color:#fff">32,192,32</div><div style="background:rgb(32,32,192);color:#fff">32,32,192</div><div style="background:rgb(192,160,128);color:#000">192,160,128</div></html>'

class Handler(BaseHTTPRequestHandler):
    timeout = 20

    def allowed_request(self, post=False):
        ip = self.client_address[0]
        if ip not in ('127.0.0.1', TV_IP):
            return False
        host = f'127.0.0.1:{HTTP_PORT}' if ip == '127.0.0.1' else f'{MAC_IP}:{HTTP_PORT}'
        if self.headers.get('Host') != host:
            return False
        if post:
            origin = self.headers.get('Origin')
            if origin and origin != 'http://' + host:
                return False
            if self.headers.get('Sec-Fetch-Site') in ('cross-site', 'same-site'):
                return False
        return True

    def respond(self, obj, html=False):
        data = obj.encode() if html else json.dumps(obj).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8' if html else 'application/json')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)
    def do_GET(self):
        ip = self.client_address[0]
        if not self.allowed_request():
            self.send_error(403); return
        if (self.path == '/send' and ip == '127.0.0.1') or (self.path == '/' and ip == TV_IP):
            self.respond(HTML.replace('__STUN_ADDRESS__', f'{MAC_IP}:{STUN_PORT}').replace('__RECEIVER_URL__', f'http://{MAC_IP}:{HTTP_PORT}'), True)
        elif self.path == '/test' and ip == '127.0.0.1':
            self.respond(TEST_HTML, True)
        elif self.path.split('?',1)[0] == '/reference.png' and ip == TV_IP:
            with lock: data = reference_png
            if data is None:
                self.send_error(404); return
            self.send_response(200)
            self.send_header('Content-Type','image/png')
            self.send_header('Cache-Control','no-store')
            self.send_header('Content-Length',str(len(data)))
            self.end_headers(); self.wfile.write(data)
        elif self.path == '/state':
            with lock: snapshot = dict(state)
            self.respond(snapshot)
        else: self.send_error(404)
    def do_POST(self):
        global reference_png
        if not self.allowed_request(post=True):
            self.send_error(403); return
        ip = self.client_address[0]
        if self.path == '/reference.png':
            if ip != '127.0.0.1':
                self.send_error(403); return
            try:
                n = int(self.headers.get('Content-Length',0))
                if not 0 < n <= 24*1024*1024: raise ValueError()
                data = self.rfile.read(n)
                if len(data)!=n or not data.startswith(b'\x89PNG\r\n\x1a\n'): raise ValueError()
            except ValueError:
                self.send_error(400); return
            with lock:
                if not state['offer'] or state['offer']['id'] != self.headers.get('X-Stream-Id'):
                    self.send_error(409); return
                reference_png = data
            print('Reference PNG ready:',len(data),'byte',flush=True)
            self.respond({'ok':True}); return
        if not ((ip == '127.0.0.1' and self.path in ('/offer','/stop')) or (ip == TV_IP and self.path in ('/ready','/answer','/metrics'))):
            self.send_error(403); return
        try:
            n = int(self.headers.get('Content-Length',0))
            if not 0 < n <= 131072: raise ValueError()
            if self.headers.get('Content-Type','').split(';',1)[0].strip().lower() != 'application/json': raise ValueError()
            raw = self.rfile.read(n)
            if len(raw) != n: raise ValueError()
            data = json.loads(raw)
            if not isinstance(data,dict): raise ValueError()
        except (ValueError, TypeError):
            self.send_error(400); return
        if self.path == '/metrics':
            from datetime import datetime
            if VERBOSE or data.get('event'):
                print('TV', datetime.now().strftime('%H:%M:%S'), json.dumps(data, ensure_ascii=True), flush=True)
            self.respond({'ok': True}); return
        with lock:
            result = {'ok': True}
            if self.path == '/ready':
                state['epoch'] += 1; state['offer'] = state['answer'] = None; reference_png = None
                result['epoch'] = state['epoch']
            elif self.path == '/offer':
                if data.get('epoch') == state['epoch'] and data.get('id') and isinstance(data.get('sdp'),dict):
                    state['offer'] = data; state['answer'] = None; reference_png = None
                    print('New stream:',data['id'],flush=True)
                else: result['ok'] = False
            elif self.path == '/answer':
                if state['offer'] and data.get('id') == state['offer']['id'] and data.get('epoch') == state['epoch'] and isinstance(data.get('sdp'),dict):
                    state['answer'] = data; print('TV answer received',flush=True)
                else: result['ok'] = False
            elif self.path == '/stop':
                if state['offer'] and data.get('id') == state['offer']['id']:
                    state['offer'] = state['answer'] = None; reference_png = None
        self.respond(result)
    def log_message(self,*args): pass

def ipv4_address(value):
    try:
        addr = ipaddress.IPv4Address(value.strip())
    except (ValueError, AttributeError):
        raise argparse.ArgumentTypeError('Enter an IPv4 address, e.g. 192.168.1.50.')
    if addr.is_loopback or addr.is_multicast or addr.is_unspecified or not addr.is_private or int(addr) == 0xffffffff:
        raise argparse.ArgumentTypeError('Use a private, non-loopback LAN IPv4 address.')
    return str(addr)


def port_number(value):
    try:
        port = int(value)
        if not 1024 <= port <= 65535:
            raise ValueError()
        return port
    except ValueError:
        raise argparse.ArgumentTypeError('Choose a port between 1024 and 65535.')


def detect_host_ip(tv_ip):
    # UDP connect selects the route without sending a packet.
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect((tv_ip, 9))
        return probe.getsockname()[0]


def main(argv=None):
    global MAC_IP, TV_IP, HTTP_PORT, STUN_PORT, VERBOSE, stun
    parser = argparse.ArgumentParser(description='Philips LAN Mirror — local WebRTC screen sharing')
    parser.add_argument('--tv-ip', type=ipv4_address, help='TV IPv4 address (prompted if omitted)')
    parser.add_argument('--host-ip', type=ipv4_address, help='Override automatic host IPv4 detection')
    parser.add_argument('--port', type=port_number, default=8765, help='HTTP port (default: 8765)')
    parser.add_argument('--stun-port', type=port_number, default=3478, help='UDP STUN port (default: 3478)')
    parser.add_argument('--verbose', action='store_true', help='Print receiver statistics every two seconds')
    parser.add_argument('--no-browser', action='store_true', help='Do not open the sender automatically')
    parser.add_argument('--version', action='version', version=VERSION)
    args = parser.parse_args(argv)
    TV_IP, HTTP_PORT, STUN_PORT, VERBOSE = args.tv_ip, args.port, args.stun_port, args.verbose
    if not TV_IP:
        print('Find your TV IPv4 address in its network settings.')
        while not TV_IP:
            try:
                TV_IP = ipv4_address(input('TV IP address: '))
            except argparse.ArgumentTypeError as e:
                print(e)
            except (EOFError, KeyboardInterrupt):
                print('Cancelled.'); return 1
    try:
        MAC_IP = args.host_ip or ipv4_address(detect_host_ip(TV_IP))
        if MAC_IP == TV_IP:
            raise ValueError('The host and TV must have different IP addresses.')
        stun = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        stun.bind((MAC_IP, STUN_PORT))
        server = ThreadingHTTPServer(('0.0.0.0', HTTP_PORT), Handler)
    except (OSError, ValueError, argparse.ArgumentTypeError) as e:
        if stun is not None:
            stun.close()
        print(f'Unable to start: {e}. Check the IP addresses, ports and network.', file=sys.stderr)
        return 1
    threading.Thread(target=stun_server, daemon=True).start()
    sender_url = f'http://127.0.0.1:{HTTP_PORT}/send'
    print(f'\nPhilips LAN Mirror {VERSION}\nSender: {sender_url}\nTV:     http://{MAC_IP}:{HTTP_PORT}\nAllowed TV: {TV_IP}\nOpen the TV URL in its browser. Keep this window open. Ctrl+C stops sharing.\n', flush=True)
    if not args.no_browser:
        try:
            if sys.platform == 'darwin':
                subprocess.run(['open', '-a', 'Google Chrome', sender_url], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            else:
                webbrowser.open(sender_url)
        except (OSError, subprocess.SubprocessError):
            print('Open the sender URL manually in Chrome.')
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print('Stopping Philips LAN Mirror.')
    finally:
        server.server_close()
        stun.close()
    return 0


if __name__ == '__main__':
    sys.exit(main())
