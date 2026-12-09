'use strict';
const q=id=>document.getElementById(id);
const make=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
let appToken='',state=null,busy=false,epoch=0,showAll=false,showAllResults=false,pendingAction=null,startFailure=false,resultsKey='';
const signalNumbers=new Map(),cards=new Map(),rooms=['Room 1','Room 2','Room 3'];
const roomName=key=>rooms[Number(key.slice(-1))-1];
function message(text='',where='search'){for(const id of ['message','room-message']){q(id).textContent='';q(id).hidden=true;}const box=q(where==='room'?'room-message':'message');box.textContent=text;box.hidden=!text;}
function explainError(error){const text=error.message||String(error);if(/dependency is missing/.test(text))return 'Bluetooth search is not installed. Run Setup Bluetooth Finder.cmd in the app folder, then reopen this page.';if(/Bluetooth search could not/.test(text))return 'Bluetooth search could not start or continue. Check that Bluetooth is switched on in Windows, then try again.';return text;}
async function request(path,body){let response;const send=()=>fetch(path,body===undefined?{cache:'no-store'}:{method:'POST',cache:'no-store',headers:{'Content-Type':'application/json','X-App-Token':appToken},body:JSON.stringify(body)});try{response=await send();if(response.status===403&&body!==undefined){const fresh=await fetch('/api/bootstrap',{cache:'no-store'});if(fresh.ok){appToken=(await fresh.json()).token;response=await send();}}}catch(_){throw new Error('The local finder is not responding. Reopen Start Simple iPhone Finder.cmd.');}const data=await response.json();if(!response.ok)throw new Error(data.error||'The search could not continue.');return data;}
function labelFor(device){if(device.iphone_name_hint&&device.name)return device.name;if(device.signal_number)return `Unidentified Apple signal ${device.signal_number}`;if(!signalNumbers.has(device.address))signalNumbers.set(device.address,signalNumbers.size+1);return `Unidentified Apple signal ${signalNumbers.get(device.address)}`;}
function apply(data){
  if(state&&state.session_id!==data.session_id){signalNumbers.clear();cards.forEach(c=>c.root.remove());cards.clear();showAll=false;showAllResults=false;resultsKey='';}
  state=data;if(data.running)startFailure=false;if(data.error)message(explainError(new Error(data.error)));
  paint();
}
async function action(path,body){if(busy)return false;busy=true;pendingAction=path;epoch++;message();if(path==='/api/finder/start')startFailure=false;let success=false;try{paint();let data;try{data=await request(path,body);}catch(e){if(path==='/api/finder/start'&&/already running/.test(e.message)){data=await request('/api/finder/status');if(!data.running)throw e;}else throw e;}apply(data);success=true;}catch(e){if(path==='/api/finder/start')startFailure=true;message(explainError(e),path==='/api/finder/rooms/start'?'room':'search');}finally{busy=false;pendingAction=null;paint();}return success;}
function paint(){
  if(!state)return;
  const survey=state.room_survey,active=survey?.measurement,measuring=active?.status==='measuring',visits=survey?.visits||[];
  q('start-search').hidden=state.running;q('start-search').disabled=busy;q('start-search').textContent=busy&&pendingAction==='/api/finder/start'?'Starting search…':state.started?'Start a new search':'Search with this laptop';
  q('stop-search').hidden=!state.running;q('stop-search').disabled=busy;
  q('scan-status').textContent=busy&&pendingAction==='/api/finder/start'?'Starting search…':startFailure||state.phase==='error'?'Search could not start. See the message below.':state.running?(state.phase==='starting'?'Starting Bluetooth search…':state.phase==='stopping'?'Stopping search…':'Listening for nearby iPhone names and Apple signals…'):state.stop_reason==='time_limit'?'Search paused after ten minutes. You can start again.':state.started?'Search stopped. You can start again.':'Ready when you are.';
  const available=state.running&&state.phase==='searching'&&!!survey;
  for(let i=0;i<3;i++){
    const key=`Room ${i+1}`,checks=visits.filter(v=>v.label===key),last=checks[checks.length-1],count=last?.results.filter(r=>r.status==='measured').length||0;
    q(`room-title-${i}`).textContent=rooms[i];q(`measure-${i}`).textContent=`${checks.length?'Check again':'Check'} ${rooms[i]}`;
    q(`measure-${i}`).disabled=busy||measuring||!available;
    q(`room-result-${i}`).textContent=measuring&&active.label===key?'Checking all matching signals…':last?`${checks.length} ${checks.length===1?'check':'checks'} · ${count} ${count===1?'signal':'signals'} measured${count?'':' — try again'}`:'Not checked yet';
    q(`measure-${i}`).closest('article').classList.toggle('checking',measuring&&active.label===key);
    q(`room-name-${i}`).disabled=measuring||busy;
  }
  q('save-room-names').disabled=measuring||busy;
  q('measuring').hidden=!measuring;q('measure-progress').value=active?.elapsed||0;
  q('measure-status').textContent=measuring?`Hold still in ${roomName(active.label)}… ${Math.max(0,Math.ceil(active.duration-active.elapsed))} seconds left. Collecting every matching signal.`:'';
  const checked=new Set(visits.map(v=>v.label)).size;
  q('guidance-title').textContent=measuring?`Hold still in ${roomName(active.label)}`:!available?'Start a search to check your rooms':checked===3?'Your three room checks are saved':checked?`${checked} of 3 rooms checked`:'Go to any room with the laptop';
  q('guidance-copy').textContent=measuring?'Keep the laptop facing the same way. All matching signals are measured together.':!survey?'Reload after the finder server has been updated.':!state.running&&visits.length?'Your saved results remain below. Starting a new search clears them.':checked===3?'Read the clues below. For a repeat check, revisit all three rooms and press each button again. Earlier checks are kept.':'Click the room you are in and hold still for 20 seconds. Then take the laptop to the next room. No signal selection is needed.';
  paintResults(visits);
  paintCandidates();
}
function paintCandidates(){
  const eligible=SimpleFinderModel.shortlist(state.devices,true),visible=showAll?eligible:eligible.slice(0,4),ids=new Set(visible.map(d=>d.address));
  q('signals-count').textContent=`${eligible.length} matching ${eligible.length===1?'signal':'signals'} heard recently. Every matching signal heard during a room check is included, even if it is not shown in this preview.`;
  for(const [address,card] of cards)if(!ids.has(address)){card.root.remove();cards.delete(address);}
  q('candidates').querySelector('.empty')?.remove();
  if(!visible.length)q('candidates').append(make('p',state.running?'No recent matching signal. You can still check a room while we listen.':'Start searching to listen for nearby signals.','empty'));
  for(const device of visible){
    let card=cards.get(device.address);
    if(!card){const root=make('article',undefined,'candidate'),title=make('h4'),description=make('p'),details=make('details'),raw=make('p');details.append(make('summary','Signal details'),raw);root.append(title,description,details);q('candidates').append(root);card={root,title,description,raw};cards.set(device.address,card);}
    card.title.textContent=labelFor(device);card.description.textContent='Included automatically in room checks. Ownership is unconfirmed.';
    card.raw.textContent=`${device.address}; ${device.rssi} dBm; last heard ${Math.round(device.age_seconds)} seconds ago. Signal numbers are labels, not distance rankings.`;
  }
  q('more-signals').hidden=showAll||eligible.length<=4;q('more-signals').textContent=`Show ${Math.max(0,eligible.length-4)} more signals`;
}
function paintResults(visits){
  q('results-section').hidden=!visits.length;
  const key=JSON.stringify([visits,rooms,state.running,showAllResults]);if(key===resultsKey)return;resultsKey=key;
  const signals=SimpleFinderModel.surveySignals(visits),body=q('comparison-body'),quality=new Map();body.replaceChildren();
  for(const signal of signals){const cells=SimpleFinderModel.compareSurvey(visits,signal.address).cells,valid=cells.filter(c=>c.result?.status==='measured');quality.set(signal.address,{count:valid.length,peak:Math.max(-128,...valid.map(c=>c.result.rssi))});}
  signals.sort((a,b)=>quality.get(b.address).count-quality.get(a.address).count||Number(!!b.iphone_name_hint)-Number(!!a.iphone_name_hint)||quality.get(b.address).peak-quality.get(a.address).peak||(a.signal_number??0)-(b.signal_number??0));
  q('more-results').hidden=signals.length<=4;q('more-results').textContent=showAllResults?'Show fewer signals':`Show all ${signals.length} measured or attempted signals`;
  q('results-count').textContent=signals.length>4&&!showAllResults?`Showing four signals with the most usable room readings. All ${signals.length} signal addresses have been kept.`:`${signals.length} signal addresses kept. These are not necessarily separate devices.`;
  for(let i=0;i<3;i++)q(`column-room-${i}`).textContent=rooms[i];
  q('empty-results').hidden=signals.length>0;
  q('comparison-table').hidden=!signals.length;
  q('result-summary').textContent=state.running?'Each row follows one signal across your three rooms. Compare rooms within the same row. No signal is confirmed as your iPhone.':'Search stopped. These are saved readings from this search; they are not live. No signal is confirmed as your iPhone.';
  for(const [index,signal] of signals.entries()){
    const comparison=SimpleFinderModel.compareSurvey(visits,signal.address),row=make('tr');row.dataset.address=signal.address;row.hidden=!showAllResults&&index>=4;
    const identity=make('th');identity.scope='row';identity.append(make('span',labelFor(signal),'signal-title'));
    const details=make('details'),raw=make('p',`${signal.address}. ${comparison.cells.map(c=>`${roomName(c.room)}: ${c.result?.status==='measured'?`${c.result.sample_seconds} observed seconds`:'no usable reading'}`).join('; ')}. The signal address does not establish ownership.`);details.append(make('summary','Signal details'),raw);identity.append(details);row.append(identity);
    for(const cell of comparison.cells){
      const td=make('td');td.dataset.label=roomName(cell.room);
      const status=!cell.checked?'Not checked':!cell.result?'Not heard':cell.result.status!=='measured'?'Too few readings':comparison.room===cell.room?'Strongest here':'Heard';
      const reading=make('div',undefined,'room-cell-reading');
      if(cell.result?.status==='measured'){reading.append(make('strong',`${cell.result.rssi} dBm`,'room-reading'));td.classList.add('heard');}
      reading.append(make('span',status,'room-signal-status'));td.append(reading);
      td.setAttribute('aria-label',`${roomName(cell.room)}: ${cell.result?.status==='measured'?`${cell.result.rssi} dBm; `:''}${status}`);
      if(comparison.room===cell.room)td.classList.add('strongest');row.append(td);
    }
    const clue=make('td',undefined,'search-clue');clue.dataset.label='Where to investigate';
    const best=comparison.room?roomName(comparison.room):'';
    let title,copy;
    if(comparison.state==='repeated'){title=`Check ${best} first`;copy='This room was strongest in the last two comparisons. This is a search clue, not a confirmed location.';}
    else if(comparison.state==='first_pass'){title=`Strongest in ${best}`;copy='First comparison only. Recheck all three rooms to see whether this holds.';}
    else if(comparison.state==='repeat_pending'){title=`Strongest in ${best}`;copy='Repeat check in progress. Check the other rooms again before judging consistency.';}
    else if(comparison.state==='repeat_incomplete'){title=`Strongest in ${best}`;copy='Not enough earlier readings to verify a repeat result. Recheck all three rooms.';}
    else if(comparison.state==='inconsistent'){title='The strongest room changed';copy='The last two comparisons do not agree. Recheck the rooms before following this clue.';}
    else if(comparison.state==='unclear'){title='Rooms are too similar';copy='No clear starting room from these readings. Try a different spot in each room.';}
    else {title='More readings needed';copy=`Get a usable reading in ${comparison.missing.map(roomName).join(', ')}. A missing reading does not mean the signal is outside that room.`;}
    clue.append(make('strong',title),make('p',copy));row.append(clue);body.append(row);
  }
}
async function measureRoom(index){if(await action('/api/finder/rooms/start',{label:`Room ${index+1}`}))q('measuring').scrollIntoView({block:'nearest'});}
q('start-search').addEventListener('click',()=>action('/api/finder/start',{}));
q('stop-search').addEventListener('click',()=>action('/api/finder/stop',{}));
q('more-signals').addEventListener('click',()=>{showAll=true;paintCandidates();});
q('more-results').addEventListener('click',()=>{showAllResults=!showAllResults;paintResults(state.room_survey.visits);});
for(let i=0;i<3;i++)q(`measure-${i}`).addEventListener('click',()=>measureRoom(i));
q('save-room-names').addEventListener('click',()=>{const proposed=rooms.map((name,i)=>q(`room-name-${i}`).value.trim()||name);if(new Set(proposed.map(s=>s.toLocaleLowerCase())).size<3){message('Use a different name for each room so the readings stay separate.','room');return;}proposed.forEach((name,i)=>rooms[i]=name);message();paint();});
async function poll(){const version=epoch;try{const data=await request('/api/finder/status');if(version===epoch&&!busy)apply(data);}catch(e){if(!busy)message(explainError(e));}setTimeout(poll,state?.running?1000:4000);}
async function init(){try{appToken=(await request('/api/bootstrap')).token;apply(await request('/api/finder/status'));}catch(e){message(explainError(e));}poll();}
window.addEventListener('DOMContentLoaded',init,{once:true});
