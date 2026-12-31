import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createHash } from 'node:crypto';
import { mkdtempSync, writeFileSync, chmodSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { ManagerAudit, executeManagerTool, loadManagerPolicy, managerCaller } from '../src/manager-binding.js';
import { toolByName } from '../src/tools.js';

const pin = createHash('sha256').update('isolated-client-certificate').digest('hex');
const policy = { kind: 'MANAGER_MCP_POLICY_V1', enabled: true, managerUrl: 'https://manager.invalid', principals: [
  { id: 'observer', certificateSHA256: pin, instances: ['cpp-1','lsp-1'], observations: ['pe_state','streams','audit'], controls: ['push'] },
] };
function fixture() {
  const root = mkdtempSync(join(tmpdir(),'manager-mcp-')); chmodSync(root,0o700);
  const audit = new ManagerAudit(root); const requests = [];
  return { root, audit, requests, done: () => { audit.close(); rmSync(root,{recursive:true,force:true}); },
    deps(args, name='manager.observe') { return { audit, caller: { certificateSHA256: pin, admissionAllowed: true, tool: name,
        instance: args.instance ?? null, operation: args.operation ?? null, operationId: args.operationId ?? null, session: 'fixture' },
      loadPolicy: () => ({ policy, sha256: 'policy-pin' }), request: async (method,path) => {
        requests.push({method,path});
        if (path === '/api/manager/capabilities') return { instanceBinding: 'window-v1' };
        if (path === '/api/engines') return { instances: [{id:'cpp-1'},{id:'secret-1'},{id:'lsp-1'}] };
        if (path === '/api/engine-streams') return { streams: [{id:'cpp-1',viewers:2},{id:'lsp-1',viewers:4}] };
        return { ok: true };
      } }; },
  };
}
test('exact admitted principal observes only its permitted instance with durable result', async () => {
  const f=fixture(); try {
    const args={instance:'cpp-1',operation:'pe_state'};
    const result=await executeManagerTool(toolByName('manager.observe'),args,true,f.deps(args));
    assert.equal(result.instance,'cpp-1'); assert.equal(result.principal,'observer');
    assert.equal(f.audit.read('observer','cpp-1')[0].event.phase,'COMPLETED'); assert.equal(f.audit.verify().entries,2);
    assert.equal(f.requests[1].path,'/api/pe/state');
  } finally {f.done();}
});
test('caller/header substitution, missing instance, runtime aliases and disallowed controls fail without network', async () => {
  for (const change of ['spoof','missing','runtime','instance','admission','mutation']) {
    const f=fixture(); try {
      const args={instance:'cpp-1',operation:'pe_state'};const deps=f.deps(args);
      if(change==='spoof')deps.caller.certificateSHA256='0'.repeat(64);
      if(change==='missing'){delete args.instance;deps.caller.instance=null;}
      if(change==='runtime'){args.instance='cpp';deps.caller.instance='cpp';}
      if(change==='instance'){args.instance='lsp-1';}
      if(change==='admission')deps.caller.admissionAllowed=false;
      await assert.rejects(executeManagerTool(toolByName('manager.observe'),args,change!=='mutation',deps));
      assert.equal(f.requests.length,0); assert.equal(f.audit.verify().entries,1);
    } finally {f.done();}
  }
});
test('inventory and stream diagnostics do not expose unpermitted instances', async () => {
  const f=fixture();try {
    const inventory=await executeManagerTool(toolByName('manager.instances'),{},true,f.deps({},'manager.instances'));
    assert.deepEqual(inventory.result.instances.map(i=>i.id),['cpp-1','lsp-1']);
    const args={instance:'cpp-1',operation:'streams'};
    const streams=await executeManagerTool(toolByName('manager.observe'),args,true,f.deps(args));
    assert.deepEqual(streams.result.streams,[{id:'cpp-1',viewers:2}]);
  } finally {f.done();}
});
test('operation reservation survives restart and never replays a POST', async () => {
  const f=fixture();try {
    const args={instance:'cpp-1',operation:'push',operationId:'fixture-operation-0001'};
    await executeManagerTool(toolByName('manager.control'),args,true,f.deps(args,'manager.control'));
    const reopened=new ManagerAudit(f.root);
    try {await assert.rejects(executeManagerTool(toolByName('manager.control'),args,true,{...f.deps(args,'manager.control'),audit:reopened}));}
    finally {reopened.close();}
    assert.equal(f.requests.filter(r=>r.method==='POST').length,1);assert.equal(f.audit.verify().entries,3);
  } finally {f.done();}
});
test('audit failure blocks side effects and ambiguous completion is not a success', async () => {
  const f=fixture();try {
    const args={instance:'cpp-1',operation:'push',operationId:'fixture-operation-0002'};
    const deps=f.deps(args,'manager.control');deps.audit={append(){throw Error('disk unavailable');}};
    await assert.rejects(executeManagerTool(toolByName('manager.control'),args,true,deps),/uncertain/);assert.equal(f.requests.length,0);
    let count=0;deps.audit={append(body,reserve){if(++count>1)throw Error('terminal unavailable');return f.audit.append(body,reserve);}};
    await assert.rejects(executeManagerTool(toolByName('manager.control'),args,true,deps),/uncertain/);
    assert.equal(f.requests.filter(r=>r.method==='POST').length,1);
  } finally {f.done();}
});
test('policy is owner-private and canonical JSON refuses duplicate fields', () => {
  const f=fixture();try {
    const file=join(f.root,'policy.json');writeFileSync(file,JSON.stringify(policy),{mode:0o600});assert.equal(loadManagerPolicy(file).policy.enabled,true);
    chmodSync(file,0o644);assert.throws(()=>loadManagerPolicy(file));chmodSync(file,0o600);
    writeFileSync(file,'{"enabled":false,"enabled":true}');assert.throws(()=>loadManagerPolicy(file));
  } finally {f.done();}
});
test('mTLS-derived fingerprint cannot be supplied by an identity header', () => {
  const raw=Buffer.from('certificate');const hash=createHash('sha256').update(raw).digest('hex');
  const req={headers:{'x-acs-agent-id':'admin'},socket:{authorized:false,getPeerCertificate:()=>({raw})}};
  assert.equal(managerCaller(req,{allowed:true},{params:{name:'manager.instances'}}).certificateSHA256,null);
  req.socket.authorized=true;assert.equal(managerCaller(req,{allowed:true},{params:{name:'manager.instances'}}).certificateSHA256,hash);
});
test('audit corruption refuses startup', () => {
  const f=fixture();try {
    f.audit.append({phase:'PREPARED',principal:'observer',instance:'cpp-1'});
    f.audit.db.exec("UPDATE events SET body='{}' WHERE seq=1");assert.throws(()=>f.audit.verify(),/chain invalid/);
  } finally {f.done();}
});

test('preflight denies native bypasses and certificate/header capability substitution', async () => {
  const { managerPreflight }=await import('../src/manager-binding.js');
  const root=mkdtempSync(join(tmpdir(),'manager-preflight-'));chmodSync(root,0o700);
  const file=join(root,'policy.json');writeFileSync(file,JSON.stringify(policy),{mode:0o600});
  const previous=process.env.RE_MCP_MANAGER_POLICY;process.env.RE_MCP_MANAGER_POLICY=file;
  try {
    const req={socket:{authorized:true,getPeerCertificate:()=>({raw:Buffer.from('isolated-client-certificate')})},headers:{'x-acs-agent-id':'forged'}};
    const body={method:'tools/call',params:{name:'manager.observe',arguments:{instance:'cpp-1',operation:'pe_state'}}};
    assert.equal(managerPreflight(req,body),null);
    assert.equal(managerPreflight(req,{...body,params:{...body.params,arguments:{instance:'secret-1',operation:'pe_state'}}}).allowed,false);
    assert.equal(managerPreflight({...req,socket:{authorized:false}},body).allowed,false);
    assert.equal(managerPreflight(req,{method:'tools/call',params:{name:'re.read_state',arguments:{}}}).reasonCode,'manager_tools_only');
    assert.equal(managerPreflight(req,{method:'resources/read'}).allowed,false);
  } finally {if(previous===undefined)delete process.env.RE_MCP_MANAGER_POLICY;else process.env.RE_MCP_MANAGER_POLICY=previous;rmSync(root,{recursive:true,force:true});}
});

test('replacement of the live audit file blocks subsequent writes', async () => {
  const { renameSync }=await import('node:fs');const f=fixture();
  try {renameSync(f.audit.file,f.audit.file+'.preserved');writeFileSync(f.audit.file,'',{mode:0o600});assert.throws(()=>f.audit.append({phase:'MUST_NOT_WRITE'}),/identity changed/);}
  finally {f.done();}
});

test('authorized own audit remains readable without Manager availability', async () => {
  const f=fixture();try {
    const args={instance:'cpp-1',operation:'audit'};const deps=f.deps(args);deps.request=async()=>{throw new Error('Manager is offline');};
    const result=await executeManagerTool(toolByName('manager.observe'),args,true,deps);assert.ok(result.audit.hash);assert.equal(result.result.events[0].event.principal,'observer');
  } finally {f.done();}
});


test('audit canonicalization retains nested objects and array contents', () => {
  const f=fixture();try {
    const payload={phase:'FIXTURE',nested:{z:2,a:{retained:true}},items:[{field:'value'}]};
    f.audit.append(payload);const row=f.audit.db.prepare('SELECT body FROM events').get();
    assert.deepEqual(JSON.parse(row.body),payload);assert.equal(f.audit.verify().entries,1);
  } finally {f.done();}
});
