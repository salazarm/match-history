'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const os=require('node:os');
const path=require('node:path');
const {prepareRuntime}=require('./runtime.cjs');
test('clean first run and an update preserve personal cache and sync state',()=>{
 const temp=fs.mkdtempSync(path.join(os.tmpdir(),'rift-runtime-'));
 try{
  const resources=path.join(temp,'resources'),source=path.join(resources,'backend');fs.mkdirSync(source,{recursive:true});
  fs.writeFileSync(path.join(source,'runtime-manifest.json'),'v1');fs.writeFileSync(path.join(source,'server.py'),'version1');
  const root=prepareRuntime(resources,path.join(temp,'profile'));
  assert.deepEqual(JSON.parse(fs.readFileSync(path.join(root,'cache/index.json'))).matches,[]);
  fs.writeFileSync(path.join(root,'cache/matches/personal.json'),'saved match');
  fs.writeFileSync(path.join(root,'state/sync.json'),'saved timestamp');
  fs.writeFileSync(path.join(source,'runtime-manifest.json'),'v2');fs.writeFileSync(path.join(source,'server.py'),'version2');
  prepareRuntime(resources,path.join(temp,'profile'));
  assert.equal(fs.readFileSync(path.join(root,'server.py'),'utf8'),'version2');
  assert.equal(fs.readFileSync(path.join(root,'cache/matches/personal.json'),'utf8'),'saved match');
  assert.equal(fs.readFileSync(path.join(root,'state/sync.json'),'utf8'),'saved timestamp');
 }finally{fs.rmSync(temp,{recursive:true,force:true});}
});
