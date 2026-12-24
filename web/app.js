"use strict";
const $ = id => document.getElementById(id);
const ns = "http://www.w3.org/2000/svg";
function storageGet(key) { try { return sessionStorage.getItem(key); } catch (_) { return null; } }
function storageSet(key, value) { try { sessionStorage.setItem(key, value); } catch (_) {} }
let key = new URLSearchParams(location.hash.slice(1)).get("key") || storageGet("liveplot-key");
if (key) storageSet("liveplot-key", key);
if (location.hash) history.replaceState(null, "", location.pathname);
let owner = storageGet("liveplot-owner");
if (!owner) {
  owner = Array.from(crypto.getRandomValues(new Uint8Array(16)), b => b.toString(16).padStart(2,"0")).join("");
  storageSet("liveplot-owner", owner);
}
let generation = -1, sequence = 0, completed = 0, queueCount = 0;
let outbox = [], retryBatch = null, sending = false, polling = false, stopping = false, resetting = false;
let pollEpoch = 0;
let online = false, stopped = false, writable = false, resetAllowed = false;
let resumed = false, initialSync = true, serverOwner = null, pointer = null;
let localPath = null, localPoints = [], plotPath = null, plotPoints = [], plotPosition = [0,0];
let dimensions = {width:148,height:105,margin:5};
const input = $("input"), trace = $("trace"), ink = $("ink");

function notice(message, error = false) {
  $("notice").textContent = message;
  $("notice").classList.toggle("error", error);
}
function controls() {
  input.classList.toggle("disabled", !online || !writable || stopped || stopping || resetting);
  $("stop").disabled = !online || stopped || stopping;
  $("reset").disabled = !online || !resetAllowed || (serverOwner && serverOwner !== owner)
    || sending || resetting || outbox.length > 0 || pointer !== null || queueCount > 0;
  $("save").disabled = !online;
  $("buffer").textContent = outbox.length + " buffered";
}
class ApiError extends Error {
  constructor(message, status, code) { super(message); this.status=status; this.code=code; }
}
async function api(path, payload) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 1600);
  const start = performance.now();
  try {
    const response = await fetch(path, {
      method: payload === undefined ? "GET" : "POST",
      headers: {"Authorization":"Bearer " + key, ...(payload === undefined ? {} : {"Content-Type":"application/json"})},
      body: payload === undefined ? undefined : JSON.stringify(payload),
      cache:"no-store", signal:controller.signal
    });
    $("latency").textContent = Math.round(performance.now()-start) + " ms";
    if (!response.ok) {
      const result = await response.json();
      throw new ApiError(result.error || "Request failed", response.status, result.code);
    }
    return path === "/api/svg" ? response.blob() : response.json();
  } finally { clearTimeout(timeout); }
}
function pathElement(group, points) {
  const path = document.createElementNS(ns, "path");
  group.append(path);
  renderPath(path, points);
  return path;
}
function renderPath(path, points) {
  if (!path || !points.length) return;
  const [first,...rest] = points;
  const tail = rest.length ? rest : [first];
  path.setAttribute("d","M "+first.join(" ")+" "+tail.map(p=>"L "+p.join(" ")).join(" "));
}
function resizeSheet() {
  const {width,height,margin}=dimensions;
  for (const id of ["input","output"]) {
    const svg=$(id);
    svg.setAttribute("viewBox", "0 0 "+width+" "+height);
    svg.style.aspectRatio=width+" / "+height;
    const rect=$(id+"-border");
    rect.setAttribute("x",margin);rect.setAttribute("y",margin);
    rect.setAttribute("width",width-2*margin);rect.setAttribute("height",height-2*margin);
  }
  $("size").textContent=width+" × "+height+" mm · "+margin+" mm margins";
}
function clearTrace() {
  trace.replaceChildren(); plotPath=null; plotPoints=[]; plotPosition=[0,0]; completed=0;
}
function processCommands(commands) {
  for (const c of commands) {
    if (c.kind==="travel") { plotPosition=c.xy; plotPath=null; }
    else if (c.kind==="down") {
      plotPoints=[plotPosition]; plotPath=pathElement(trace,plotPoints);
    } else if (c.kind==="draw") {
      plotPosition=c.xy; plotPoints.push(c.xy); renderPath(plotPath,plotPoints);
    } else if (c.kind==="up") { plotPath=null; plotPoints=[]; }
  }
}
function applyStatus(status) {
  if (status.generation < generation) return;
  if (status.generation !== generation) {
    generation=status.generation; clearTrace();
    ink.replaceChildren(); localPath=null; localPoints=[]; pointer=null;
    outbox=[]; retryBatch=null; sequence=status.next_seq;
    resumed=initialSync && status.next_seq>0;
    initialSync=false;
  }
  dimensions={width:status.width,height:status.height,margin:status.margin};resizeSheet();
  if (status.from_index!==completed) clearTrace();
  processCommands(status.commands);completed=status.completed;
  serverOwner=status.owner; queueCount=status.queued; stopped=status.stopped;
  resetAllowed=status.reset_allowed; online=true;
  writable=!resumed && (!serverOwner || serverOwner===owner) && !stopped;
  $("mode").textContent=status.mode;$("monitor-mode").textContent=status.mode;
  $("dot").classList.add("connected");$("pair").classList.add("hidden");
  $("queued").textContent=queueCount;$("completed").textContent=completed;
  $("pen").textContent=stopped && !resetAllowed ? "Unknown" : status.pen_down ? "Down" : "Up";
  $("position").textContent=status.position.map(v=>v.toFixed(1)).join(", ")+" mm";
  $("cursor").setAttribute("cx",status.position[0]);$("cursor").setAttribute("cy",status.position[1]);
  $("writer").textContent=serverOwner===owner?"This browser":serverOwner?"Other browser":"Waiting for writer";
  if (stopped) {
    outbox=[];retryBatch=null;pointer=null;notice(status.reason || "Stream stopped.", true);
  } else if (resumed) notice("Existing drawing: monitor or export it. Stop or start a new drawing to capture again.");
  else if (!writable) notice("Monitor only: another browser owns the drawing.");
  else if (queueCount>50) notice("Plotter catching up — write more slowly to reduce delay.");
  else notice(status.mode==="Simulator"?"Ready — write on the left; watch the simulator on the right.":"EXPERIMENTAL HARDWARE — keep the pen removed and supervise motion.");
  controls();
}
async function poll() {
  if (!key || polling || resetting) return;
  polling=true;
  const epoch=pollEpoch;
  try { const status=await api("/api/status?after="+completed+"&generation="+generation); if(epoch===pollEpoch) applyStatus(status); }
  catch(error) {
    if(epoch!==pollEpoch) return;
    online=false;$("dot").classList.remove("connected");
    if (error.status===401) { $("pair").classList.remove("hidden"); notice(error.message,true); }
    else notice("Bridge unavailable. Motion watchdog will stop an unfinished stream.",true);
    controls();
  } finally { polling=false; }
}
async function flush() {
  if (!key || sending || stopping || resetting || stopped || !online || !writable || !outbox.length) return;
  sending=true;
  if (!retryBatch) retryBatch={events:outbox.slice(0,32),seq:sequence,generation};
  const {events:batch,seq,generation:gen}=retryBatch;
  try {
    const response=await api("/api/events",{owner,generation:gen,seq,events:batch});
    if (gen===generation && !stopped && !stopping) {
      outbox.splice(0,batch.length); retryBatch=null; sequence=response.next_seq; queueCount=response.queued;
    }
  } catch(error) {
    if (error.status===409 && error.code==="queue_full") notice("Queue full — waiting for the plotter.",true);
    else if (error.status===409) {
      notice(error.message+" Stream stopped; export or reset.",true);
      await emergencyStop();
    } else notice("Transmission interrupted; retrying identical batch.",true);
  } finally { sending=false;controls(); }
}
async function heartbeat() {
  if (!key || !online || !writable || stopped || stopping || resetting || (serverOwner && serverOwner!==owner) || generation<0) return;
  try { await api("/api/heartbeat",{owner,generation}); } catch (_) { /* watchdog handles outage */ }
}
function coordinate(event, clamp=false) {
  const transform=input.getScreenCTM();
  if (!transform) return null;
  const point=input.createSVGPoint();point.x=event.clientX;point.y=event.clientY;
  const p=point.matrixTransform(transform.inverse());
  const {width,height,margin}=dimensions;
  const x=(p.x-margin)/(width-2*margin),y=(p.y-margin)/(height-2*margin);
  if (!clamp && (x<0||x>1||y<0||y>1)) return null;
  const bound=n=>Math.round(Math.max(0,Math.min(1,n))*1000000)/1000000;
  return [bound(x),bound(y)];
}
function actual(p) {
  const {width,height,margin}=dimensions;
  return [+(margin+p[0]*(width-2*margin)).toFixed(3), +(margin+p[1]*(height-2*margin)).toFixed(3)];
}
function emit(kind,p) {
  if (outbox.length>=5000) {
    notice("Local buffer limit reached; stopping stream.",true);
    emergencyStop();return false;
  }
  outbox.push(p?{type:kind,x:p[0],y:p[1]}:{type:kind});
  controls();return true;
}
input.addEventListener("pointerdown", ev=>{
  if (!online||!writable||stopped||stopping||resetting||pointer!==null||ev.button!==0
      ||(ev.pointerType==="touch"&&!$("touch").checked)) return;
  const p=coordinate(ev);
  if (!p) return;
  ev.preventDefault();
  if (!emit("begin",p)) return;
  pointer=ev.pointerId;input.setPointerCapture(pointer);
  localPoints=[actual(p)];localPath=pathElement(ink,localPoints);
  flush();
});
function addPoint(ev) {
  const p=coordinate(ev,true);
  if (!p) return;
  const xy=actual(p),last=localPoints[localPoints.length-1];
  if (last && Math.hypot(xy[0]-last[0],xy[1]-last[1])<.15) return;
  if (emit("point",p)) {localPoints.push(xy);renderPath(localPath,localPoints);}
}
input.addEventListener("pointermove",ev=>{
  if (pointer!==ev.pointerId||stopped||stopping) return;
  ev.preventDefault();
  const points=ev.getCoalescedEvents?.()||[];
  for(const p of points.length?points:[ev]) { if(pointer!==null) addPoint(p); }
});
function finish(ev,includePoint) {
  if (pointer!==ev.pointerId) return;
  ev.preventDefault();
  if (includePoint) addPoint(ev);
  if(pointer!==null) emit("end");
  pointer=null;localPath=null;localPoints=[];flush();controls();
}
input.addEventListener("pointerup",ev=>finish(ev,true));
input.addEventListener("pointercancel",ev=>finish(ev,false));
input.addEventListener("lostpointercapture",ev=>finish(ev,false));
async function emergencyStop() {
  if (stopping) return;
  stopping=true;writable=false;pointer=null;outbox=[];retryBatch=null;controls();
  try { await api("/api/stop",{});stopped=true;notice("Stream stopped; queued commands discarded.",true); }
  catch (_) { notice("Stop not confirmed. If hardware is connected, use the physical power switch.",true); }
  finally { stopping=false;controls();poll(); }
}
$("stop").addEventListener("click",emergencyStop);
$("reset").addEventListener("click",async()=>{
  if (!confirm("Start a new drawing? Export the accepted artwork first if you need it.")) return;
  resetting=true;pollEpoch++;controls();
  try { await api("/api/reset",{owner,generation});resumed=false;generation=-1;sequence=0;outbox=[];retryBatch=null; }
  catch(error) {notice(error.message,true);}
  finally {resetting=false;poll();}
});
$("save").addEventListener("click",async()=>{
  try {
    const blob=await api("/api/svg");
    const url=URL.createObjectURL(blob),a=document.createElement("a");
    a.href=url;a.download="Live-Plot-Studio.svg";a.click();
    setTimeout(()=>URL.revokeObjectURL(url),2000);
  } catch(error) {notice(error.message,true);}
});
$("pair-form").addEventListener("submit",ev=>{
  ev.preventDefault();key=$("key").value.trim();storageSet("liveplot-key",key);$("key").value="";poll();
});
if (!key) {$("pair").classList.remove("hidden");notice("Enter the pairing key or use the Mac's pairing link.");}
else poll();
setInterval(poll,150);setInterval(flush,25);setInterval(heartbeat,750);
