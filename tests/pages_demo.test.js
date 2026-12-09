'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const model=require('../static/simple_model.js');
let pending=null,checks=0;
const context={URL,Response,location:{href:'https://example.invalid/iphone-finder/'},
  setTimeout:fn=>{pending=fn;return 1;},clearTimeout:()=>{pending=null;}};
vm.createContext(context);vm.runInContext(fs.readFileSync('scripts/pages-demo.js','utf8'),context);
async function api(path,body){const r=await context.fetch(path,body===undefined?{}:{method:'POST',body:JSON.stringify(body)});return {status:r.status,data:await r.json()};}
async function main(){
  assert.equal((await api('/api/finder/status')).data.running,false);checks++;
  let s=(await api('/api/finder/start',{})).data;assert.equal(s.running,true);assert.equal(s.devices.length,5);checks++;
  assert.equal((await api('/api/finder/rooms/start',{label:'invalid'})).status,400);checks++;
  for(let round=0;round<2;round++)for(let i=0;i<3;i++){
    const started=(await api('/api/finder/rooms/start',{label:`Room ${i+1}`})).data;
    assert.equal(started.room_survey.measurement.status,'measuring');pending();
    s=(await api('/api/finder/status')).data;
  }
  assert.equal(s.room_survey.visits.length,6);assert.equal(s.room_survey.visits[0].results.length,5);checks++;
  assert.equal(model.compareSurvey(s.room_survey.visits,'A2:00:00:00:00:01').room,'Room 2');
  assert.equal(model.compareSurvey(s.room_survey.visits,'A2:00:00:00:00:01').state,'repeated');checks++;
  assert.equal(model.compareSurvey(s.room_survey.visits,'A2:00:00:00:00:03').state,'unclear');checks++;
  assert.equal(model.compareSurvey(s.room_survey.visits,'A2:00:00:00:00:04').state,'incomplete');checks++;
  await api('/api/finder/rooms/start',{label:'Room 1'});await api('/api/finder/stop',{});
  s=(await api('/api/finder/status')).data;assert.equal(s.room_survey.measurement.status,'cancelled');assert.equal(s.room_survey.visits.length,6);checks++;
  await api('/api/finder/start',{});assert.equal((await api('/api/finder/status')).data.room_survey.visits.length,0);checks++;
  await assert.rejects(()=>context.fetch('https://example.invalid/non-demo-endpoint'),/static demo/);checks++;
  console.log(`${checks} static demo checks passed; no network fallback is provided.`);
}
main().catch(e=>{console.error(e);process.exitCode=1;});
