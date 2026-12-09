/* GitHub Pages adapter: synthetic data only. Never accesses a radio or a local API. */
'use strict';
(() => {
  const examples=[
    {address:'A2:00:00:00:00:01',signal_number:1,values:[-68,-45,-72]},
    {address:'A2:00:00:00:00:02',signal_number:2,values:[-48,-67,-73]},
    {address:'A2:00:00:00:00:03',signal_number:3,values:[-63,-65,-64]},
    {address:'A2:00:00:00:00:04',signal_number:4,values:[-71,-78,null]},
    {address:'A2:00:00:00:00:05',signal_number:5,values:[-78,-67,-59]},
  ];
  let timer=null,currentRoom=0;
  const state={running:false,phase:'idle',error:null,started:null,session_id:0,stop_reason:null,
    devices:[],target:null,reference:null,checkpoints:[],room_measurement:null,
    room_survey:{measurement:null,visits:[]}};
  const metadata=x=>({address:x.address,signal_number:x.signal_number,name:null,
    apple_company_data:true,iphone_name_hint:false});
  function snapshot(){
    state.devices=state.started?examples.map(x=>({...metadata(x),rssi:x.values[currentRoom]??-95,
      median_rssi:x.values[currentRoom]??-95,sample_seconds:8,age_seconds:1,packets:20})):[];
    const active=state.room_survey.measurement;
    if(active?.status==='measuring')active.elapsed=Math.min(20,(Date.now()-active.clock)/40);
    return JSON.parse(JSON.stringify(state));
  }
  function finishRoom(){
    const active=state.room_survey.measurement;
    if(!state.running||active?.status!=='measuring')return;
    const visits=state.room_survey.visits,prior=visits.filter(v=>v.label===active.label);
    const sequence=(prior.at(-1)?.sequence||0)+1;
    const results=examples.map(x=>({...metadata(x),status:x.values[currentRoom]===null?'insufficient':'measured',
      rssi:x.values[currentRoom]===null?null:x.values[currentRoom]+(sequence-1)%2,
      sample_seconds:x.values[currentRoom]===null?1:16}));
    visits.push({label:active.label,sequence,started:active.started,ended:active.started+20,duration:20,results});
    const same=visits.filter(v=>v.label===active.label);if(same.length>3)visits.splice(visits.indexOf(same[0]),1);
    Object.assign(active,{status:'complete',elapsed:20,measured_count:results.filter(r=>r.status==='measured').length});
  }
  globalThis.fetch=async (input,options={})=>{
    const path=new URL(typeof input==='string'?input:input.url,location.href).pathname;
    const method=(options.method||'GET').toUpperCase();
    const reply=(data,status=200)=>new Response(JSON.stringify(data),{status,headers:{'Content-Type':'application/json'}});
    if(path==='/api/bootstrap'&&method==='GET')return reply({token:'static-demo-only'});
    if(path==='/api/finder/status'&&method==='GET')return reply(snapshot());
    if(path==='/api/finder/start'&&method==='POST'){
      if(state.running)return reply({error:'Bluetooth search is already running.'},409);
      clearTimeout(timer);Object.assign(state,{running:true,phase:'searching',error:null,started:new Date().toISOString(),
        session_id:state.session_id+1,stop_reason:null,room_survey:{measurement:null,visits:[]}});
      return reply(snapshot());
    }
    if(path==='/api/finder/stop'&&method==='POST'){
      clearTimeout(timer);state.running=false;state.phase='stopped';state.stop_reason='requested';
      if(state.room_survey.measurement?.status==='measuring')state.room_survey.measurement.status='cancelled';
      return reply(snapshot());
    }
    if(path==='/api/finder/rooms/start'&&method==='POST'){
      const body=JSON.parse(options.body||'{}');
      if(!state.running)return reply({error:'Start the example search first.'},400);
      if(!['Room 1','Room 2','Room 3'].includes(body.label))return reply({error:'Choose one of the three rooms.'},400);
      if(state.room_survey.measurement?.status==='measuring')return reply({error:'A room check is already in progress.'},400);
      currentRoom=Number(body.label.slice(-1))-1;
      state.room_survey.measurement={label:body.label,started:Date.now()/1000,clock:Date.now(),
        status:'measuring',duration:20,elapsed:0};
      timer=setTimeout(finishRoom,800);
      return reply(snapshot());
    }
    throw new Error('This static demo only uses synthetic data. Download the Windows app for live measurements.');
  };
})();
