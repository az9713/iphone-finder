'use strict';
let finderState=null, finderPending=false, finderListSignature='';
function finderError(message){text('finder-error',message||'');$('finder-error').hidden=!message;}
function finderChart(target){
  const canvas=$('finder-chart'),w=canvas.clientWidth,h=canvas.clientHeight;if(!w)return;
  const ratio=window.devicePixelRatio||1;canvas.width=w*ratio;canvas.height=h*ratio;const c=canvas.getContext('2d');c.scale(ratio,ratio);
  const l=35,t=12,rw=w-47,rh=h-36;c.font='11px Segoe UI';
  for(const rssi of [-110,-90,-70,-50,-30]){const y=t+rh*(1-(rssi+110)/80);c.strokeStyle='#33445b';c.beginPath();c.moveTo(l,y);c.lineTo(l+rw,y);c.stroke();c.fillStyle='#afbdd0';c.fillText(String(rssi),0,y+4);}
  let previous=null;c.strokeStyle='#65d6c1';c.fillStyle='#65d6c1';c.lineWidth=2;
  for(const p of target?.history||[]){const x=l+rw*(1-p.age_seconds/120),y=t+rh*(1-(Math.max(-110,Math.min(-30,p.rssi))+110)/80);if(previous&&previous.age-p.age_seconds<=5){c.beginPath();c.moveTo(previous.x,previous.y);c.lineTo(x,y);c.stroke();}c.beginPath();c.arc(x,y,2,0,Math.PI*2);c.fill();previous={x,y,age:p.age_seconds};}
  c.fillStyle='#afbdd0';c.fillText('2 min ago',l,h-4);c.textAlign='right';c.fillText('Now',w-12,h-4);
}
function renderFinder(state){
  finderState=state;finderRunning=state.running;
  $('finder-start').disabled=state.running||finderPending||!!activeId||scanActive;
  $('finder-stop').hidden=!state.running;
  text('finder-phase',state.running?`${state.phase} · ${Math.ceil(state.seconds_remaining/60)} min remaining`:state.phase==='idle'?'Ready · stops automatically after 10 minutes':'Search stopped; readings below are historical');
  if(state.error)finderError(state.error);
  const signature=JSON.stringify(state.devices.map(x=>[x.address,x.name]).sort((a,b)=>a[0].localeCompare(b[0])));
  if(signature!==finderListSignature){const current=state.target?.address||'';finderListSignature=signature;const select=$('finder-target');select.replaceChildren();const first=el('option',state.devices.length?'Choose a signal you recognize':'No Bluetooth advertisers observed yet');first.value='';select.append(first);for(const x of state.devices){const o=el('option',`${x.name||'Unnamed Bluetooth advertiser'} — ${x.address}`);o.value=x.address;select.append(o);}select.value=current;}
  $('finder-target').disabled=!state.running||!state.devices.length;
  const target=state.target;$('finder-live').hidden=!target;
  $('finder-mark').disabled=!state.running||!target||target.sample_seconds<3||target.comparison==='stale'||finderPending;
  if(target){
    $('finder-target').value=target.address;text('finder-name',target.name||`Unidentified signal ${target.address}`);
    const fresh=state.running&&target.comparison!=='stale'&&target.median_rssi!==null;
    text('finder-rssi',fresh?number(target.median_rssi):'—');$('finder-meter').value=fresh?target.median_rssi:-110;
    const phrases={stopped:'Search stopped · no live position information',stale:'Signal not recently seen · no search guidance',collecting:'Pause for a few seconds to collect readings',no_reference:'Measure this spot, then move and compare',stronger:'Stronger signal · possibly warmer',weaker:'Weaker signal · possibly colder',similar:'No clear signal change'};
    text('finder-trend',`${phrases[target.comparison]}${fresh&&target.delta_db!==null?` (${target.delta_db>=0?'+':''}${number(target.delta_db)} dB vs last measured spot)`:''}`);
    text('finder-age',`Last observed ${number(target.age_seconds,' s')} ago · ${target.sample_seconds} recent seconds of readings · signal identity is not verified.`);finderChart(target);
  }
  const box=$('finder-spots');box.replaceChildren();
  if(!state.checkpoints.length){box.className='empty-box';box.append(el('p','Measured spots appear here. This labels where you take a measurement, not where the lost phone is.'));}
  else{box.className='';const sorted=[...state.checkpoints].sort((a,b)=>b.rssi-a.rssi);box.append(el('p',`Strongest measured spot: ${sorted[0].label} (${number(sorted[0].rssi,' dBm')}). This is a search clue, not an inferred phone location.`,'device-count'));const table=el('table'),head=el('tr');for(const label of ['Measured spot','Signal','Recorded'])head.append(el('th',label));const thead=el('thead');thead.append(head);table.append(thead);const body=el('tbody');for(const p of sorted){const row=el('tr');row.append(el('td',p.label),el('td',number(p.rssi,' dBm')),el('td',timestamp(p.at)));body.append(row);}table.append(body);const wrap=el('div',undefined,'table-wrap');wrap.append(table);box.append(wrap);}
  const caveats=$('finder-caveats');caveats.replaceChildren();for(const warning of state.caveats)caveats.append(el('p',warning));
  $('start').disabled=!!activeId||pending||scanActive||finderRunning;$('device-scan').disabled=scanActive||!!activeId||pending||finderRunning;
}
async function refreshFinder(){try{renderFinder(await api('/api/finder/status'));}catch(e){finderError(e.message);}}
async function finderAction(path,body={}){if(finderPending)return;finderPending=true;finderError('');try{renderFinder(await api(path,body));}catch(e){finderError(e.message);}finally{finderPending=false;if(finderState)renderFinder(finderState);}}
$('finder-start').addEventListener('click',()=>finderAction('/api/finder/start'));
$('finder-stop').addEventListener('click',()=>finderAction('/api/finder/stop'));
$('finder-target').addEventListener('change',()=>{if($('finder-target').value)finderAction('/api/finder/select',{address:$('finder-target').value});});
$('finder-mark').addEventListener('click',()=>finderAction('/api/finder/mark',{label:$('finder-spot').value}));
window.addEventListener('resize',()=>finderChart(finderState?.target));
async function pollFinder(){await refreshFinder();setTimeout(pollFinder,finderRunning?1000:6000);}
