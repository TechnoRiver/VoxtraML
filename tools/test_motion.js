// Run the same articulation code as Studio, without a GPU.
const fs=require('node:fs'), assert=require('node:assert/strict');
process.chdir(__dirname+'/..');
const html=fs.readFileSync('webapps/voxtraml-studio.html','utf8');
for(const m of html.matchAll(/<script>([\s\S]*?)<\/script>/g))new Function(m[1]);
const section=(a,b)=>html.slice(html.indexOf(a),html.indexOf(b,html.indexOf(a)));
const solve=new Function(section('const clamp = (v, a, b)','function backdropTexture')+
 section('const W = {};        // final','function applyMorphs')+'return computeMorphs')();
function frame(phonemes,tMs,style='conversational'){
 const m=solve({},{},0,{phonemes,tMs,style,playing:true});
 for(const [k,v] of Object.entries(m))assert(v>=0&&v<=1,k+' '+v);
 return {...m};
}
let count=0,contacts=0;
for(const dir of ['examples/articulation','examples/natural_from_webapp','examples']){
 for(const file of fs.readdirSync(dir).filter(x=>x.endsWith('.voxtraml'))){
  const xml=fs.readFileSync(dir+'/'+file,'utf8');
  const ps=Array.from(xml.matchAll(/<phoneme\s+([^>]+)/g),m=>{
   const a=Object.fromEntries(Array.from(m[1].matchAll(/([\w-]+)="([^"]*)"/g),z=>z.slice(1)));
   return {ipa:a.ipa,viseme:a.viseme,startMs:+a['start-ms'],endMs:+a['end-ms'],weight:+(a.weight??.85),seal:a.seal==='true',attackMs:+a['attack-ms'],releaseMs:+a['release-ms']};
  });
  assert(ps.length,file);
  for(let t=0;t<ps.at(-1).endMs+120;t+=10){frame(ps,t);count++}
  for(const p of ps.filter(p=>['p','m','b'].includes(p.ipa))){
   const m=frame(ps,(p.startMs+p.endMs)/2);
   assert(m.jawOpen<.001&&m.viseme_PP>.85,file);contacts++;
  }
 }
}
const poses={};
for(const ipa of ['sil','b','f','θ','ɑ','i','u','ʃ','s','aɪ','aʊ','ɔɪ']){
 const ps=[{ipa,startMs:0,endMs:200}];
 const a=frame(ps,40), b=frame(ps,165);
 if(ipa.length>1&&ipa!=='sil')assert(a.jawOpen>b.jawOpen+.06,ipa);
 assert.equal(a.jawOpen,frame(ps,40).jawOpen);
 poses[ipa]=a;
}
console.log({count,contacts});
if(process.argv[2])fs.writeFileSync(process.argv[2],JSON.stringify(poses));
const stop=[{ipa:'p',startMs:0,endMs:80},{ipa:'ɑ',startMs:80,endMs:200}];
assert(frame(stop,40).jawOpen===0 && frame(stop,80).jawOpen>.08);
assert(frame([{...stop[0],ipa:'m'},stop[1]],80).jawOpen===0);
assert(frame([{ipa:'?',visSet:'preston-blair-9',viseme:'A',startMs:0,endMs:100}],50).viseme_PP>.85);
for(const fps of [24,30,60,120]){
 for(let t=0;t<120;t+=1000/fps)frame(stop,t);
 assert.equal(frame(stop,40).jawOpen,0);
 assert.equal(frame(stop,300).jawOpen,0);
}
for(const f of ['webapps/text-to-voxtraml.html','webapps/voxtraml-to-wav.html']){
 for(const m of fs.readFileSync(f,'utf8').matchAll(/<script>([\s\S]*?)<\/script>/g))new Function(m[1]);
}
const bundle={};
new Function('window',fs.readFileSync('webapps/assets/drills.js','utf8'))(bundle);
for(const [dir,group] of [['articulation',bundle.voxDrills],['natural_from_webapp',bundle.voxConnected]]){
 for(const file of fs.readdirSync('examples/'+dir).filter(x=>x.endsWith('.voxtraml')))
  assert(Object.values(group).includes(fs.readFileSync('examples/'+dir+'/'+file,'utf8')));
}
