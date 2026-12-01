const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),os=require('node:os'),path=require('node:path');
const {createResourceHandler}=require('./protocol.cjs');
test('bundled static resources open without any network request',async()=>{
 const root=await fs.mkdtemp(path.join(os.tmpdir(),'match-static-'));let calls=0;
 try{
  await fs.writeFile(path.join(root,'shared_dom.js'),'const bundled=true;');
  const handle=createResourceHandler(root,()=>null,()=>{calls++;throw Error('Network unavailable');});
  const response=await handle(new Request('match-history://app/shared_dom.js'));
  assert.equal(response.status,200);assert.equal(await response.text(),'const bundled=true;');assert.match(response.headers.get('content-type'),/javascript/);assert.equal(calls,0);
  assert.equal((await handle(new Request('match-history://app/state/private.json'))).status,404);
 }finally{await fs.rm(root,{recursive:true,force:true});}
});
test('analysis API forwards locally without carrying the custom origin',async()=>{
 let observed;
 const handle=createResourceHandler('.',()=> 'http://127.0.0.1:8767',async(url,options)=>{observed={url,options};return new Response('{"recorded":true}');});
 const response=await handle(new Request('match-history://app/api/diagnostics',{method:'POST',headers:{'Content-Type':'application/json','Origin':'match-history://app'},body:'{"message":"test"}'}));
 assert.equal(response.status,200);assert.equal(observed.url,'http://127.0.0.1:8767/api/diagnostics');assert.equal(observed.options.headers.Origin,undefined);assert.equal(observed.options.body.toString(),'{"message":"test"}');
});
