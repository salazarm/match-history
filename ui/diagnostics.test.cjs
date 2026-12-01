const test=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
test('reports exceptions and rejected promises with page and selected view',()=>{
 const listeners={},sent=[];
 const window={addEventListener:(kind,fn)=>listeners[kind]=fn};
 const context={window,location:{pathname:'/matches/NA1_1.html'},document:{querySelector:()=>({textContent:'STATS'})},fetch:(_url,request)=>{sent.push(JSON.parse(request.body));return Promise.resolve({ok:true});},Date,Math,Map};
 vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../app_diagnostics.js'),'utf8'),context);
 listeners.error({target:window,error:{message:'Broken view',stack:'render at test.js:42'},lineno:42});
 listeners.unhandledrejection({reason:{message:'Rejected fetch',stack:'fetch at test.js:12'}});
 assert.equal(sent.length,2);assert.equal(sent[0].page,'/matches/NA1_1.html');assert.equal(sent[0].view,'STATS');assert.equal(sent[0].line,42);assert.match(sent[0].stack,/render/);assert.equal(sent[1].kind,'unhandled-rejection');
});
