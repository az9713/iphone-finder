'use strict';
const $ = id => document.getElementById(id);
const targetNames = {gateway: 'Router', cloudflare: 'Cloudflare', google: 'Google'};
let token = '', sessions = [], selectedId = null, activeId = null, selectedRun = null, pending = false, historySignature = '', deviceScan = null, scanActive = false, finderRunning = false;
const deviceCaveats = ['PC discovery can miss isolated or sleeping devices.', 'PC discovery cannot reliably distinguish Wi-Fi from Ethernet connections.', 'This is a best-effort IPv4 device list, not a complete router client list. ARP results can come from the Windows cache; cached mappings do not prove a device is currently online.'];
const text = (id, value) => { $(id).textContent = value; };
const number = (v, unit = '', digits = 1) => typeof v === 'number' && Number.isFinite(v) ? `${v.toLocaleString(undefined, {maximumFractionDigits: digits})}${unit}` : '—';
const timestamp = value => new Date(value).toLocaleString();
function el(tag, content, cls) { const n = document.createElement(tag); if (content !== undefined) n.textContent = content; if (cls) n.className = cls; return n; }
function error(message) { text('error', message || ''); $('error').hidden = !message; }
async function api(path, body) {
  const options = body === undefined ? {} : {method: 'POST', headers: {'Content-Type': 'application/json', 'X-App-Token': token}, body: JSON.stringify(body)};
  const response = await fetch(path, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || `Request failed (${response.status})`);
  return data;
}
function stats(values) {
  const good = values.filter(v => typeof v === 'number').sort((a,b) => a-b), n = good.length;
  const steps = values.slice(1).map((v,i) => v !== null && values[i] !== null ? Math.abs(v-values[i]) : null).filter(v => v !== null);
  return {sent: values.length, received: n, loss_percent: values.length ? 100*(values.length-n)/values.length : null,
    median_ms: n ? n%2 ? good[(n-1)/2] : (good[n/2-1]+good[n/2])/2 : null,
    p95_ms: n ? good[Math.ceil(n*.95)-1] : null, jitter_ms: steps.length ? steps.reduce((a,b)=>a+b,0)/steps.length : null};
}
function summary(s, target, phase='baseline') { return s.summary?.[target]?.[phase] || stats(s.samples.filter(x=>x.phase===phase).map(x=>x[target] ?? null)); }
function renderDevices(container, report, title) {
  container.replaceChildren();
  if(title)container.append(el('h3',title));
  const caveats=el('div',undefined,'discovery-caveats');
  // Repeat these caveats in every device view, including empty, partial, and error reports.
  for(const warning of report?.caveats || deviceCaveats)caveats.append(el('p',warning));
  container.append(caveats);
  if(!report || report.status==='not_run'){container.append(el('p','No device discovery was collected for this report.','muted'));return;}
  if(report.started)container.append(el('p',`${report.ssid || 'Wi-Fi'} · ${report.network || 'Reading subnet'} · ${timestamp(report.started)} · ${report.status}`,'device-report-meta'));
  if(report.error)container.append(el('p',report.error,'device-report-error'));
  const rows=report.devices||[];
  container.append(el('p',`${rows.length} addresses found${report.total ? ` · ${report.tested || 0} / ${report.total} addresses checked` : ''}. Counts include this PC and the gateway when found; multiple addresses may belong to one physical device.`,'device-count'));
  if(!rows.length)return;
  const wrap=el('div',undefined,'table-wrap'),table=el('table',undefined,'device-table'),thead=el('thead'),tr=el('tr');
  for(const name of ['IP address','MAC address','Name / role','Evidence','Ping'])tr.append(el('th',name));
  thead.append(tr);table.append(thead);const tbody=el('tbody');
  for(const device of rows){const row=el('tr'),mac=el('td');mac.append(el('code',device.mac||'Unavailable'));if(device.locally_administered_mac)mac.append(el('small','Locally administered / possibly randomized'));
    const label=el('td',device.name||device.role||'Device');if(device.name)label.append(el('small',device.role));row.append(el('td',device.ip),mac,label,el('td',device.evidence),el('td',number(device.ping_ms,' ms')));tbody.append(row);}
  table.append(tbody);wrap.append(table);container.append(wrap);
}
function deviceState(data){
  deviceScan=data.device_scan;scanActive=!!data.scan_active;
  $('device-scan').disabled=scanActive||!!activeId||pending||finderRunning;
  $('device-stop').hidden=!scanActive||!!activeId;
  $('device-export').disabled=!deviceScan||deviceScan.status==='running';
  text('device-stage',scanActive?(deviceScan?.stage||'Discovering devices…'):deviceScan?`Last discovery: ${deviceScan.status}`:'Ready');
  renderDevices($('device-report'),deviceScan);
  if(deviceScan?.ssid&&deviceScan.ssid!==data.snapshot.wifi.ssid)$('device-report').prepend(el('p','This saved device list belongs to a different Wi-Fi network. Rescan the current connection.','device-report-error'));
}
function connection(snap) {
  const w = snap.wifi, r = snap.route;
  text('connection-state', w.state === 'connected' ? 'Wi-Fi connected' : `Wi-Fi ${w.state}`);
  text('connection-heading', w.ssid || 'Wi-Fi not connected');
  text('adapter', w.adapter || 'Adapter details unavailable');
  text('signal', w.rssi_dbm != null ? number(w.rssi_dbm, ' dBm') : number(w.signal_percent, '%'));
  text('band', `${w.band || '—'} / ${number(w.channel, '', 0)}`);
  text('link-rate', number(w.rx_mbps, ' Mbps', 0));
  text('route', r.interface || 'Unavailable');
  text('connection-note', w.error || `Receive link rate, not internet speed. Default gateway: ${r.gateway || 'unavailable'}. Updated ${new Date(w.at).toLocaleTimeString()}.`);
}
function chart(s) {
  const canvas = $('chart'), ratio = window.devicePixelRatio || 1, width = canvas.clientWidth, height = canvas.clientHeight;
  if (!width) return;
  canvas.width = width*ratio; canvas.height = height*ratio;
  const c = canvas.getContext('2d'); c.scale(ratio, ratio);
  const rows = s?.samples || [], values = rows.flatMap(x=>Object.keys(targetNames).map(k=>x[k])).filter(v=>typeof v==='number');
  const max = Math.max(20, Math.ceil(Math.max(0,...values)/20)*20), l=43, t=12, rw=width-l-12, rh=height-42;
  c.font='11px Segoe UI'; c.lineWidth=1;
  for (let i=0;i<=4;i++) { const y=t+rh*i/4; c.strokeStyle='#33445b';c.beginPath();c.moveTo(l,y);c.lineTo(l+rw,y);c.stroke();c.fillStyle='#afbdd0';c.fillText(`${Math.round(max*(1-i/4))}`,5,y+4); }
  if (!rows.length) { c.fillStyle='#afbdd0';c.textAlign='center';c.fillText('Real latency readings appear when you start a test.',l+rw/2,t+rh/2); return; }
  const times=rows.map(x=>new Date(x.at).getTime()), span=Math.max(1000,times.at(-1)-times[0]);
  const xOf=i=>l+(times[i]-times[0])/span*rw;
  rows.forEach((r,i)=>{if(r.phase!=='baseline'){c.fillStyle=r.phase==='download'?'#8dbbff12':'#eac17a12';c.fillRect(xOf(i),t,Math.max(3,i<rows.length-1?xOf(i+1)-xOf(i):3),rh);}});
  for (const [key,color] of Object.entries({gateway:'#65d6c1',cloudflare:'#8dbbff',google:'#eac17a'})) {
    c.strokeStyle=color;c.fillStyle=color;c.lineWidth=1.8;let previous=null;
    rows.forEach((row,i)=>{const v=row[key];if(typeof v!=='number'){previous=null;return;}const x=xOf(i),y=t+rh*(1-v/max);if(previous){c.beginPath();c.moveTo(...previous);c.lineTo(x,y);c.stroke();}c.beginPath();c.arc(x,y,2.2,0,Math.PI*2);c.fill();previous=[x,y];});
  }
  c.fillStyle='#afbdd0';c.textAlign='left';c.fillText('0 s',l,height-6);c.textAlign='right';c.fillText(`${Math.round(span/1000)} s`,l+rw,height-6);
}
function results(s) {
  selectedRun = s; selectedId = s?.id || null;
  $('export').disabled = !s;
  if (!s) {chart(null);return;}
  text('selected-label', `${s.label} · ${timestamp(s.started)} · ${s.status}`);
  const body = $('metrics');body.replaceChildren();
  for (const [key,host] of Object.entries(s.targets)) {
    const a=summary(s,key), row=el('tr'), name=el('td',targetNames[key]);name.append(el('small',host));row.append(name);
    for (const value of [number(a.median_ms,' ms'),number(a.p95_ms,' ms'),number(a.jitter_ms,' ms'),number(a.loss_percent,'%'),`${a.received} / ${a.sent}`])row.append(el('td',value));
    body.append(row);
  }
  if (!Object.keys(s.targets).length) {const row=el('tr'),cell=el('td','Reading the current route…');cell.colSpan=6;row.append(cell);body.append(row);}
  for (const direction of ['download','upload']) {
    const transfer=s.bandwidth?.[direction];
    text(direction, transfer?.error ? 'Unavailable' : number(transfer?.mbps,' Mbps'));
    $(direction).title=transfer?.error || '';
  }
  text('transfer-note', s.budget==='none' ? 'Not included in this run.' : 'One HTTPS transfer per direction, including setup time. This can underestimate line capacity.');
  const findings=$('findings');findings.replaceChildren();
  if (s.status==='running') findings.append(el('div','Collecting evidence. Interpretation appears when the run finishes.','empty-box'));
  else if (s.findings?.length) for(const f of s.findings){const item=el('article',undefined,`finding ${f.level}`);item.append(el('h3',f.title),el('p',f.evidence),el('p',f.action,'action'));findings.append(item);}
  else findings.append(el('div','This run ended before enough evidence was collected. Start another baseline.','empty-box'));
  if (s.budget!=='none' && s.status!=='running') {
    const extra=el('article',undefined,'finding');extra.append(el('h3','Latency during transfers'));
    for (const phase of ['download','upload']) {const v=summary(s,'cloudflare',phase),base=summary(s,'cloudflare');extra.append(el('p',`${phase==='download'?'Download':'Upload'}: ${number(v.median_ms,' ms')} median (${v.received} replies). ${v.received>=3 && base.received>=5 ? `Baseline difference: ${number(v.median_ms-base.median_ms,' ms')}.` : 'Too few replies for a useful loaded-latency comparison.'}`));} findings.append(extra);
  }
  renderDevices($('run-devices'),s.device_discovery,'Devices included in this run');
  chart(s);
}
function histories() {
  const signature=JSON.stringify(sessions.map(s=>[s.id,s.status,s.route?.interface,s.wifi_start?.ssid]))+selectedId;
  if(signature===historySignature)return;
  historySignature=signature;
  const box=$('history-list');box.replaceChildren();
  if(!sessions.length)box.append(el('p','No saved runs yet.','muted'));
  for(const s of sessions) {
    const row=el('div',undefined,`history-row${s.id===selectedId?' selected':''}`), info=el('div');info.append(el('strong',s.label),el('p',`${timestamp(s.started)} · ${s.seconds}s baseline · ${s.budget==='none'?'no transfer':s.budget+' transfer'} · ${s.wifi_start?.ssid || s.route?.interface || 'connection unavailable'}`),el('span',s.status,'status'));
    const button=el('button','View','quiet');button.addEventListener('click',()=>{results(s);histories();$('results').scrollIntoView({behavior:'auto'});});row.append(info,button);box.append(row);
  }
  const completed=sessions.filter(s=>s.status==='complete');
  for(const id of ['before','after']){const current=$(id).value;$(id).replaceChildren(el('option','Choose a completed run'));$(id).firstChild.value='';for(const s of completed){const o=el('option',`${s.label} · ${timestamp(s.started)}`);o.value=s.id;$(id).append(o);}if(completed.some(s=>s.id===current))$(id).value=current;}
}
function comparison() {
  const a=sessions.find(s=>s.id===$('before').value), b=sessions.find(s=>s.id===$('after').value), box=$('comparison');box.replaceChildren();
  if(!a||!b){box.className='empty-box';box.append(el('p','Choose a before and after run to compare the measurements.'));return;}
  box.className='';
  if(a.id===b.id){box.append(el('p','Choose two different runs.','comparison-note'));return;}
  if(a.seconds!==b.seconds||a.budget!==b.budget)box.append(el('p','These runs used different durations or transfer budgets. Differences may reflect the test conditions.','comparison-note'));
  if(a.route?.interface!==b.route?.interface)box.append(el('p','The default interfaces differ. This can be useful for Ethernet versus Wi-Fi; it also changes the path being measured.','comparison-note'));
  const wrap=el('div',undefined,'table-wrap'),table=el('table',undefined,'compare-table'),head=el('thead'),header=el('tr');for(const v of ['Measurement','Before','After','Change'])header.append(el('th',v));head.append(header);table.append(head);const body=el('tbody');
  const rows=[['Router median',summary(a,'gateway').median_ms,summary(b,'gateway').median_ms,' ms','Lower is better'],['Cloudflare median',summary(a,'cloudflare').median_ms,summary(b,'cloudflare').median_ms,' ms','Lower is better'],['Google median',summary(a,'google').median_ms,summary(b,'google').median_ms,' ms','Lower is better'],['Router unanswered',summary(a,'gateway').loss_percent,summary(b,'gateway').loss_percent,'%','Change in percentage points'],['Cloudflare unanswered',summary(a,'cloudflare').loss_percent,summary(b,'cloudflare').loss_percent,'%','Change in percentage points'],['Google unanswered',summary(a,'google').loss_percent,summary(b,'google').loss_percent,'%','Change in percentage points'],['Download',a.bandwidth?.download?.mbps,b.bandwidth?.download?.mbps,' Mbps','Higher is better'],['Upload',a.bandwidth?.upload?.mbps,b.bandwidth?.upload?.mbps,' Mbps','Higher is better']];
  for(const [label,x,y,unit,hint] of rows){const r=el('tr');r.append(el('td',label),el('td',number(x,unit)),el('td',number(y,unit)));const change=el('td',typeof x==='number'&&typeof y==='number'?`${y-x>0?'+':''}${number(y-x,unit==='%'?' pp':unit)}`:'—');change.append(el('small',hint));r.append(change);body.append(r);}table.append(body);wrap.append(table);box.append(wrap,el('p','A difference in two short runs is not proof of improvement. Repeat the comparison several times.','footnote'));
}
function runningState(active) {
  const running=!!active; $('start').disabled=running||pending||scanActive||finderRunning; $('stop').hidden=!running;
  if(running){$('label').value=active.label;$('seconds').value=String(active.seconds);$('budget').value=active.budget;budgetNote();}
  if(running)$('discover-devices').checked=!!active.discover_devices;
  for(const id of ['label','seconds','budget','discover-devices'])$(id).disabled=running;
  $('progress-wrap').hidden=!running; text('run-state',running?'Test in progress':finderRunning?'Stop Bluetooth search before testing Wi-Fi':'Ready');
  if(running){$('progress').value=active.progress;text('stage',active.stage);}
}
async function refresh(force=false) {
  try {
    const data=await api(force?'/api/status?refresh=1':'/api/status');sessions=data.sessions;connection(data.snapshot);
    const oldActive=activeId;activeId=data.active_id;
    finderRunning=!!data.finder_running;
    deviceState(data);
    if(activeId&&activeId!==oldActive)selectedId=activeId;
    if(!selectedId&&sessions.length)selectedId=sessions[0].id;
    const selected=sessions.find(s=>s.id===selectedId);if(selected)results(selected);else chart(null);
    runningState(sessions.find(s=>s.id===activeId));histories();comparison();
    if(data.notice)error(data.notice);
    else if($('error').dataset.offline){error('');delete $('error').dataset.offline;}
  }catch(e){error(`Cannot reach the local app: ${e.message}. Open Start Wi-Fi Diagnostics.cmd to restart it.`);$('error').dataset.offline='1';}
}
function budgetNote(){text('budget-note', $('budget').value==='none'?'Sends small ping probes to your router, Cloudflare and Google. No bandwidth transfer.':`Adds a single-stream download and upload through Cloudflare, up to ${$('budget').value==='quick'?'25':'125'} MB of payload plus overhead. Other activity affects the result.`);}
$('budget').addEventListener('change',budgetNote);
$('test-form').addEventListener('submit',async e=>{e.preventDefault();if(pending||activeId||scanActive||finderRunning)return;pending=true;$('start').disabled=true;error('');try{const s=await api('/api/start',{label:$('label').value,seconds:Number($('seconds').value),budget:$('budget').value,discover_devices:$('discover-devices').checked});selectedId=s.id;await refresh();}catch(e){error(e.message);}finally{pending=false;$('start').disabled=!!activeId||scanActive||finderRunning;}});
$('stop').addEventListener('click',async()=>{try{await api('/api/stop',{});await refresh();}catch(e){error(e.message);}});
$('refresh').addEventListener('click',()=>refresh(true));
for(const id of ['before','after'])$(id).addEventListener('change',comparison);
function exportJson(report,name){const blob=new Blob([JSON.stringify(report,null,2)],{type:'application/json'}),url=URL.createObjectURL(blob),a=el('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
$('export').addEventListener('click',()=>{if(selectedRun)exportJson(selectedRun,`wifi-run-${selectedRun.id}.json`);});
$('device-scan').addEventListener('click',async()=>{if(scanActive||activeId||pending||finderRunning)return;pending=true;$('device-scan').disabled=true;error('');try{await api('/api/devices/start',{});await refresh();}catch(e){error(e.message);}finally{pending=false;$('device-scan').disabled=scanActive||!!activeId||finderRunning;}});
$('device-stop').addEventListener('click',async()=>{try{await api('/api/devices/stop',{});await refresh();}catch(e){error(e.message);}});
$('device-export').addEventListener('click',()=>{if(deviceScan)exportJson(deviceScan,`wifi-devices-${deviceScan.id}.json`);});
$('details-button').addEventListener('click',async()=>{const b=$('details-button'),box=$('inventory');b.disabled=true;b.textContent='Reading Windows connection history…';try{const data=await api('/api/inventory');box.replaceChildren(el('h3','Wi-Fi adapter and driver'),el('pre',data.drivers||'Unavailable'),el('h3','Connection events · last three days'));if(data.events_note)box.append(el('p',data.events_note));if(!data.events?.length)box.append(el('p','No readable connection events were returned.'));for(const v of Array.isArray(data.events)?data.events:[data.events]){const row=el('div',undefined,'event');row.append(el('strong',`${timestamp(v.at)} · Event ${v.Id}`),el('p',v.Message));box.append(row);}box.hidden=false;b.textContent='Driver and connection history loaded';}catch(e){error(e.message);b.textContent='Retry driver and connection history';b.disabled=false;}});
window.addEventListener('resize',()=>chart(selectedRun));
async function init(){try{token=(await api('/api/bootstrap')).token;await refresh();await refreshFinder();}catch(e){error(e.message);}finally{setTimeout(poll,1500);setTimeout(pollFinder,1000);}}
async function poll(){await refresh();setTimeout(poll,activeId||scanActive?1200:6000);}
window.addEventListener('DOMContentLoaded',init,{once:true});
