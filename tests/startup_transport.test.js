'use strict';
// Exercise the actual transport helper from simple.js without a browser or BLE mock.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const source=fs.readFileSync('static/simple.js','utf8');
const requestFunction=source.slice(source.indexOf('async function request('),source.indexOf('\nfunction labelFor('));
async function run(){
  let calls=[],attempt=0;
  const context={appToken:'expired',Error,JSON,fetch:async(path,options)=>{calls.push({path,token:options?.headers?.['X-App-Token']});if(path==='/api/bootstrap')return{ok:true,json:async()=>({token:'fresh'})};attempt++;return attempt===1?{status:403,ok:false,json:async()=>({error:'Reload'})}:{status:200,ok:true,json:async()=>({running:true})};}};
  vm.createContext(context);vm.runInContext(requestFunction+'\nthis.sendRequest=request;',context);
  const result=await context.sendRequest('/api/finder/start',{});
  assert.equal(result.running,true);assert.equal(calls.length,3);
  assert.equal(calls[0].token,'expired');assert.equal(calls[1].path,'/api/bootstrap');assert.equal(calls[2].token,'fresh');
  let rejectedCalls=0;context.fetch=async path=>{rejectedCalls++;return path==='/api/bootstrap'?{ok:true,json:async()=>({token:'another'})}:{status:403,ok:false,json:async()=>({error:'Still rejected'})};};
  await assert.rejects(()=>context.sendRequest('/api/finder/start',{}),/Still rejected/);assert.equal(rejectedCalls,3);
  context.fetch=async()=>{throw new Error('offline');};await assert.rejects(()=>context.sendRequest('/api/finder/start',{}),/local finder is not responding/);
  console.log('Startup transport: expired-key recovery, bounded retry, and offline failure passed.');
}
run().catch(e=>{console.error(e);process.exitCode=1;});
