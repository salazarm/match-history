const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
test('bundled images share requests, retry transient failures and bound concurrent loads',async()=>{
  let active=0,maximum=0,calls=0,retries=0;
  const sandbox={console,setTimeout,Image:class{async decode(){}},URL:{createObjectURL:()=>`blob:${calls}`,revokeObjectURL:()=>{}},
    fetch:async source=>{calls++;active++;maximum=Math.max(maximum,active);await new Promise(resolve=>setTimeout(resolve,2));active--;if(source==='/assets/retry.png'){retries++;return{ok:false,status:503};}return{ok:true,blob:async()=>({})};}};
  sandbox.globalThis=sandbox;vm.createContext(sandbox);vm.runInContext(fs.readFileSync(path.join(__dirname,'../shared_dom.js'),'utf8'),sandbox);
  const images=Array.from({length:20},()=>({style:{},async decode(){}}));
  await Promise.all(images.map((image,i)=>sandbox.SharedDOM.loadImage(image,i<10?'/assets/shared.png':`/assets/icon-${i}.png`)));
  assert.equal(calls,11);assert.ok(maximum<=6);assert.ok(images.every(image=>image.style.opacity==='1'&&image.src.startsWith('blob:')));
  const retry={style:{},async decode(){}};await sandbox.SharedDOM.loadImage(retry,'/assets/retry.png');assert.equal(retries,1);assert.equal(retry.style.opacity,'1');
});

test('current-view preload deduplicates and reveals remounted images synchronously',async()=>{
  let calls=0,decodes=0;
  const sandbox={console,setTimeout,Image:class{async decode(){decodes++;}},URL:{createObjectURL:()=>`blob:${calls}`,revokeObjectURL(){}},fetch:async()=>{calls++;return{ok:true,blob:async()=>({})};}};
  sandbox.globalThis=sandbox;vm.createContext(sandbox);vm.runInContext(fs.readFileSync(path.join(__dirname,'../shared_dom.js'),'utf8'),sandbox);
  await sandbox.SharedDOM.preloadImages(['/assets/portrait.png','/assets/portrait.png']);
  const image={style:{},async decode(){throw Error('Warm image must be immediately usable');}};
  const loaded=sandbox.SharedDOM.loadImage(image,'/assets/portrait.png');
  assert.equal(image.style.opacity,'1');assert.ok(image.src.startsWith('blob:'));await loaded;
  assert.equal(calls,1);assert.equal(decodes,1);
  await sandbox.SharedDOM.preloadImages(Array.from({length:150},(_,i)=>`/assets/${i}.png`));
  assert.equal(calls,129);
});

test('late image requests cannot overwrite a newer source or remove its element',async()=>{
  const pending=new Map();let serial=0;
  const sandbox={console,setTimeout,Image:class{async decode(){}},URL:{createObjectURL:()=>`blob:${++serial}`,revokeObjectURL(){}},fetch:source=>new Promise(resolve=>pending.set(source,()=>resolve({ok:true,blob:async()=>({})})))};
  sandbox.globalThis=sandbox;vm.createContext(sandbox);vm.runInContext(fs.readFileSync(path.join(__dirname,'../shared_dom.js'),'utf8'),sandbox);
  const image={src:'blob:previous',style:{opacity:'1'},async decode(){}};
  const old=sandbox.SharedDOM.loadImage(image,'/assets/old.png');
  assert.equal(image.style.opacity,'1');
  const current=sandbox.SharedDOM.loadImage(image,'/assets/current.png');
  pending.get('/assets/current.png')();await current;const expected=image.src;
  pending.get('/assets/old.png')();await old;
  assert.equal(image.src,expected);assert.equal(image.style.opacity,'1');
});
