'use strict';
const SimpleFinderModel = {
  nearbyThreshold: -85,
  shortlist(devices, includeWeak=false) {
    return devices.filter(d => (d.iphone_name_hint || d.apple_company_data) && d.age_seconds !== null && d.age_seconds <= 12
      && typeof d.rssi === 'number' && (includeWeak || d.rssi >= this.nearbyThreshold))
      .sort((a,b)=>Number(!!b.iphone_name_hint)-Number(!!a.iphone_name_hint)||b.rssi-a.rssi);
  },
  fresh(target, running) {
    return !!(running && target && target.age_seconds !== null && target.age_seconds <= 6 && target.sample_seconds>=3 && typeof target.median_rssi==='number');
  },
  canStartMeasure(target, running) {
    return !!(running && target && target.age_seconds !== null && target.age_seconds <= 12 && typeof target.rssi==='number');
  },
  roomResults(checkpoints) {
    const latest=new Map();
    for(const point of checkpoints)latest.set(point.label,point);
    return [...latest.values()].sort((a,b)=>b.rssi-a.rssi);
  },
  bestRoom(checkpoints) {
    const ranked=this.roomResults(checkpoints);
    if(ranked.length<2)return {state:'need_more',room:null};
    if(ranked[0].rssi-ranked[1].rssi<4)return {state:'unclear',room:null};
    return {state:'strongest',room:ranked[0].label};
  },
  surveySignals(visits) {
    const signals=new Map();
    for(const visit of visits)for(const result of visit.results)signals.set(result.address,{...signals.get(result.address),...result});
    return [...signals.values()].sort((a,b)=>(a.signal_number??Infinity)-(b.signal_number??Infinity)||a.address.localeCompare(b.address));
  },
  compareSurvey(visits,address) {
    const keys=['Room 1','Room 2','Room 3'];
    const checks=keys.map(label=>visits.filter(v=>v.label===label));
    const read=visit=>visit?.results.find(r=>r.address===address);
    const latest=checks.map(list=>list.length?list[list.length-1]:null);
    const cells=latest.map((visit,i)=>({room:keys[i],checked:!!visit,result:read(visit)}));
    const valid=result=>result?.status==='measured'&&Number.isFinite(result.rssi);
    const missing=cells.filter(c=>!valid(c.result)).map(c=>c.room);
    if(missing.length)return {state:'incomplete',cells,missing,room:null};
    const winner=results=>{
      const ranked=results.map((result,i)=>({room:keys[i],rssi:result.rssi})).sort((a,b)=>b.rssi-a.rssi);
      return ranked[0].rssi-ranked[1].rssi>=4?ranked[0].room:null;
    };
    const room=winner(cells.map(c=>c.result));
    if(!room)return {state:'unclear',cells,room:null};
    if(checks.some(list=>list.length<2))return {state:'first_pass',cells,room};
    const rounds=latest.map((visit,i)=>visit.sequence??checks[i].length);
    if(new Set(rounds).size>1)return {state:'repeat_pending',cells,room};
    const previous=checks.map(list=>read(list[list.length-2]));
    if(!previous.every(valid))return {state:'repeat_incomplete',cells,room};
    const previousRoom=winner(previous);
    if(previousRoom!==room)return {state:'inconsistent',cells,room:null};
    return {state:'repeated',cells,room};
  }
};
if(typeof module!=='undefined' && module.exports)module.exports=SimpleFinderModel;
