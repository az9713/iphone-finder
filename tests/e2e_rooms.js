// Browser-console integration check. Uses actual BLE reception; no fake radio data.
// For short tool calls, execute roomCheckE2E(0), (1), (2) individually.
async function roomCheckE2E(index){
  const status=()=>fetch('/api/finder/status',{cache:'no-store'}).then(r=>r.json());
  const delay=ms=>new Promise(r=>setTimeout(r,ms));
  const before=await status(),button=document.getElementById('measure-'+index);
  if(!before.running||button.disabled)throw new Error('Start searching, then wait for room buttons. No signal selection is needed.');
  const count=before.room_survey.visits.filter(v=>v.label==='Room '+(index+1)).at(-1)?.sequence||0;
  button.click();
  const end=Date.now()+27000;let state,visit;
  do{
    await delay(250);state=await status();visit=state.room_survey.visits.filter(v=>v.label==='Room '+(index+1)).at(-1);
    if(visit?.sequence>count)break;
  }while(Date.now()<end);
  if(!visit||visit.sequence<=count)throw new Error('Room check did not finish');
  const measured=visit.results.filter(r=>r.status==='measured');
  if(visit.duration!==20||!measured.length)throw new Error('No usable actual radio data; a result must not be invented');
  if(!measured.every(r=>r.sample_seconds>=3))throw new Error('Insufficient samples were accepted');
  return {passed:true,room:visit.label,sequence:visit.sequence,duration:visit.duration,candidates:visit.results.length,measured:measured.length};
}

async function roomsE2E(){
  const started=new Date().toISOString(),checks=[];
  try{
    for(let i=0;i<3;i++)checks.push(await roomCheckE2E(i));
    const status=await fetch('/api/finder/status').then(r=>r.json());
    const rows=document.querySelectorAll('#comparison-body tr');
    if(!rows.length||status.room_survey.visits.length<3)throw new Error('Saved comparison missing');
    return {passed:true,started,ended:new Date().toISOString(),checks,note:'Stationary reception test, not a verified three-room accuracy trial or phone identification. Scanning remains active for further checks.'};
  }catch(error){return {passed:false,started,ended:new Date().toISOString(),checks,error:error.message};}
}
