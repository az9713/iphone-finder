async function lifecycleE2E(){
  const checks=[];const started=new Date().toISOString();
  const delay=ms=>new Promise(r=>setTimeout(r,ms));
  const status=()=>fetch('/api/finder/status',{cache:'no-store'}).then(r=>r.json());
  const ensure=(condition,name,evidence={})=>{if(!condition)throw new Error(name+' failed: '+JSON.stringify(evidence));checks.push({name,passed:true,...evidence});};
  async function until(test,label,timeout=15000){const end=Date.now()+timeout;while(Date.now()<end){const value=await test();if(value)return value;await delay(150);}throw new Error('Timed out: '+label);}
  async function stop(){await until(()=>!document.getElementById('stop-search').hidden&&!document.getElementById('stop-search').disabled,'stop enabled');document.getElementById('stop-search').click();return until(async()=>{const s=await status();return !s.running&&!document.getElementById('start-search').hidden&&!document.getElementById('start-search').disabled?s:false;},'search stopped');}
  async function start(){await until(()=>!document.getElementById('start-search').hidden&&!document.getElementById('start-search').disabled,'start enabled');document.getElementById('start-search').click();const pending=document.getElementById('scan-status').textContent;ensure(pending==='Starting search…','Immediate starting feedback',{text:pending});return until(async()=>{const s=await status();return s.running&&s.phase==='searching'?s:false;},'scanner ready');}
  try{
    await until(()=>typeof appToken==='string'&&appToken.length>0&&state,'page initialized');
    let s=await status();if(s.running)await stop();
    s=await start();const firstSession=s.session_id;ensure(s.running,'Fresh start reached real scanner',{session_id:s.session_id});
    s=await until(async()=>{const s=await status();return s.devices.length?s:false;},'actual Bluetooth advertisements');
    ensure(s.devices.length>0,'Real Bluetooth reception',{advertisers:s.devices.length});
    await delay(2000);s=await status();ensure(s.running,'Search stayed running after start',{session_id:s.session_id,advertisers:s.devices.length});
    s=await stop();ensure(s.stop_reason==='requested','Stop reason is explicit',{reason:s.stop_reason});
    appToken='expired-session-e2e';
    s=await start();ensure(s.running&&s.session_id===firstSession+1,'Expired-key start recovered automatically',{session_id:s.session_id});
    await until(()=>document.getElementById('message').hidden,'no stale-key error displayed');
    ensure(document.getElementById('message').hidden,'Recovered authentication did not leave an error');
    await stop();
    const nativeFetch=window.fetch;
    try{
      window.fetch=(url,options)=>url==='/api/finder/start'&&options?.method==='POST'?Promise.reject(new TypeError('Simulated request failure')):nativeFetch(url,options);
      document.getElementById('start-search').click();
      await until(()=>document.getElementById('scan-status').textContent.includes('could not start'),'failure status beside start');
      const error=document.getElementById('message'),button=document.getElementById('start-search');
      ensure(!error.hidden&&error.textContent.includes('not responding'),'Request failure is visible',{message:error.textContent});
      ensure(document.getElementById('laptop-search').contains(error)&&error.getBoundingClientRect().top>=button.getBoundingClientRect().top,'Failure message is beside the search controls');
      ensure(!(await status()).running,'Failed request did not pretend to start a scan');
    }finally{window.fetch=nativeFetch;}
    s=await start();ensure(s.running&&s.session_id===firstSession+2,'Restart after failure succeeded',{session_id:s.session_id});
    await until(()=>document.getElementById('message').hidden,'old error cleared');
    ensure(document.getElementById('message').hidden,'Successful restart cleared previous failure');
    return {passed:true,started,ended:new Date().toISOString(),checks,note:'Real Bluetooth receiver; deliberately expired client key and simulated request failure are labelled tests. No phone identity was asserted.'};
  }catch(error){return {passed:false,started,ended:new Date().toISOString(),checks,error:error.message};}
}
