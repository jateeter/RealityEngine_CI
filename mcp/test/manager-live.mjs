// Real mTLS + signed ACS + native PE proof. Invoked only by the owned live fixture.
import assert from 'node:assert/strict';
import { readFileSync, writeFileSync } from 'node:fs';
import https from 'node:https';
import { randomUUID } from 'node:crypto';
import { PROFILE_SUITES, PROFILE_SIGALGS, profileGroups } from '../src/lane-tls.js';
import { ManagerAudit } from '../src/manager-binding.js';
const config=JSON.parse(readFileSync(process.argv[2]));const checks=[];let next=1;
const check=(name,fn)=>Promise.resolve().then(fn).then(()=>{checks.push({name,result:'PASS'});console.log('PASS',name);});
function wire(origin,path,identity,body,headers={}) {
  const material=config.identities[identity];
  return new Promise((resolve,reject)=>{
    const req=https.request(new URL(path,origin),{method:body===undefined?'GET':'POST',
      ca:readFileSync(material.ca),crl:readFileSync(material.crl),cert:readFileSync(material.cert),key:readFileSync(material.key),
      minVersion:'TLSv1.3',maxVersion:'TLSv1.3',ciphers:PROFILE_SUITES,sigalgs:PROFILE_SIGALGS,ecdhCurve:profileGroups(),
      headers:{accept:'application/json, text/event-stream',...(body===undefined?{}:{'content-type':'application/json'}),...headers}},res=>{
      let raw='';res.setEncoding('utf8');res.on('data',c=>raw+=c);res.on('end',()=>{
        try {const text=raw.trim().startsWith('data:') || raw.includes('\ndata:') ? raw.split('\n').filter(l=>l.startsWith('data:')).map(l=>l.slice(5).trim()).filter(Boolean).at(-1):raw;
          resolve({status:res.statusCode,headers:res.headers,body:text?JSON.parse(text):null,tls:res.socket?.getProtocol()});
        }catch(error){reject(new Error(`HTTP ${res.statusCode}: ${raw.slice(0,300)}; ${error.message}`));}
      });
    });req.setTimeout(20000,()=>req.destroy(new Error('wire timeout')));req.on('error',reject);req.end(body===undefined?undefined:JSON.stringify(body));
  });
}
async function client(identity) {
  const init=await wire(config.mcp,'/mcp',identity,{jsonrpc:'2.0',id:next++,method:'initialize',params:{protocolVersion:'2025-03-26',capabilities:{},clientInfo:{name:'manager-owned-fixture',version:'1'}}});
  assert.equal(init.status,200);assert.ok(init.body.result,JSON.stringify(init.body));
  const headers={'mcp-session-id':init.headers['mcp-session-id'],'mcp-protocol-version':'2025-03-26'};
  await wire(config.mcp,'/mcp',identity,{jsonrpc:'2.0',method:'notifications/initialized'},headers);
  return {identity,headers,call:(name,args,extra={})=>wire(config.mcp,'/mcp',identity,{jsonrpc:'2.0',id:next++,method:'tools/call',params:{name,arguments:args}},{...headers,...extra})};
}
function result(reply) {assert.equal(reply.status,200);assert.ok(!reply.body.error,JSON.stringify(reply.body));assert.ok(!reply.body.result?.isError,JSON.stringify(reply.body));return JSON.parse(reply.body.result.content[0].text);}
function denied(reply){assert.ok(reply.body?.error || reply.body?.result?.isError || reply.status===403,JSON.stringify(reply));}
try {
  const operator=await client('harness'),observer=await client('observer');
  await check('dedicated profile exposes only scoped Manager tools',async()=>{
    const r=await wire(config.mcp,'/mcp','harness',{jsonrpc:'2.0',id:next++,method:'tools/list'},operator.headers);
    assert.deepEqual(r.body.result.tools.map(t=>t.name).sort(),['manager.control','manager.instances','manager.observe']);
  });
  await check('certificate-bound inventory filters hidden instances',async()=>{
    const r=result(await observer.call('manager.instances',{}));assert.deepEqual(r.result.instances.map(i=>i.id),['lsp-1']);
  });
  await check('native PE observation carries exact selected instance and receipt',async()=>{
    const r=result(await observer.call('manager.observe',{instance:'lsp-1',operation:'pe_state'}));assert.equal(r.instance,'lsp-1');assert.ok(r.audit.hash);assert.equal(r.principal,'fixture-observer');
  });
  await check('spoofed identity and foreign instance fail before approval',async()=>denied(await observer.call('manager.observe',{instance:'cpp-1',operation:'pe_state'},{'x-acs-agent-id':'fixture-operator'})));
  await check('read-only principal cannot request control',async()=>denied(await observer.call('manager.control',{instance:'lsp-1',operation:'push',operationId:'forbidden-operation-0001'})));
  await check('unlisted trusted certificate cannot observe',async()=>{
    const caller=await client('intruder');denied(await caller.call('manager.instances',{}, {'x-acs-agent-id':'fixture-operator'}));
  });
  await check('direct native tool and global audit bypasses refused',async()=>{
    denied(await operator.call('re.read_state',{}));assert.equal((await wire(config.mcp,'/audit','observer')).status,403);
  });
  await check('MCP sessions cannot be reused by another certificate',async()=>{
    denied(await wire(config.mcp,'/mcp','observer',{jsonrpc:'2.0',id:next++,method:'tools/call',params:{name:'manager.instances',arguments:{}}},operator.headers));
    assert.equal((await wire(config.mcp,'/mcp','observer',undefined,operator.headers)).status,403);
  });
  await check('strict tool arguments refuse supplied destinations',async()=>denied(await operator.call('manager.observe',{instance:'lsp-1',operation:'pe_state',url:config.manager})));
  await check('control requires separate certificate approval then returns durable completion',async()=>{
    const body={jsonrpc:'2.0',id:next++,method:'tools/call',params:{name:'manager.control',arguments:{instance:'lsp-1',operation:'push',operationId:'live-'+randomUUID()}}};
    const pending=await wire(config.mcp,'/mcp','harness',body,operator.headers);assert.equal(pending.status,202,JSON.stringify(pending.body));
    const ask=pending.body.deferred.ask_id;
    assert.equal((await wire(config.manager,`/api/acs/asks/${ask}`,'harness',{decision:'approve'})).status,403);
    const approval=await wire(config.manager,`/api/acs/asks/${ask}`,'reviewer',{decision:'approve',reason:'Isolated synthetic native Manager MCP qualification'});assert.equal(approval.status,200,JSON.stringify(approval.body));
    const completed=result(await wire(config.mcp,'/mcp','harness',body,{...operator.headers,'x-acs-ask-id':ask}));
    assert.equal(completed.instance,'lsp-1');assert.ok(completed.audit.hash);assert.equal(completed.principal,'fixture-operator');
    denied(await wire(config.mcp,'/mcp','harness',body,{...operator.headers,'x-acs-ask-id':ask}));
  });
  await check('own-scope audit readable and durable chain verifies',async()=>{
    const r=result(await observer.call('manager.observe',{instance:'lsp-1',operation:'audit'}));assert.ok(r.result.events.length);assert.ok(r.result.events.every(e=>e.event.principal==='fixture-observer'&&e.event.instance==='lsp-1'));
  });
  const audit=new ManagerAudit(config.auditDirectory);const checkpoint=audit.verify();audit.close();
  writeFileSync(process.argv[3],JSON.stringify({qualified:true,checks,audit:checkpoint,scope:'synthetic native workflow; fixture identities; no production authorization'},null,2)+'\n');
} catch(error) {writeFileSync(process.argv[3],JSON.stringify({qualified:false,checks,error:error.message},null,2)+'\n');throw error;}
