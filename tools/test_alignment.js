// node tools/test_alignment.js [optional path to a 1.0 project]
const fs=require('node:fs'),assert=require('node:assert/strict');
const input=process.argv[2]&&require('node:path').resolve(process.argv[2]);
process.chdir(__dirname+'/..');
global.window={};
require('../webapps/speech/align.js');
const {timeline}=window.VoxAlign;
const tokens=Array.from('THE|BIRD|IN|THENET',(c,i)=>[300+i*60,c]);
const script='the bird in the net'.split(' ').map(text=>({text,phs:[...text]}));
const args=[s=>[{phs:[...s]}],p=>({dur:70,seal:p==='b'}),1800,{hopMs:10,frames:Array.from({length:181},()=>({rmsN:.5}))}];
const r=timeline(tokens,script,...args);
assert.deepEqual(r.words.map(w=>w.text),script.map(w=>w.text));
assert.equal(r.segs[0].ipa,'sil'); assert.equal(r.segs.at(-1).ipa,'sil');
assert.equal(r.segs.at(-1).endMs,1800);
let end=0;
for(const p of r.segs){
 assert.equal(p.startMs,end);assert(p.endMs>p.startMs);end=p.endMs;
}
assert.equal(timeline([],null,...args),null);
console.log('Transcript alignment, pause boundaries and missing speech checked');
if(input){
 const html=fs.readFileSync('webapps/voxtraml-studio.html','utf8');
 const section=(a,b)=>html.slice(html.indexOf(a),html.indexOf(b,html.indexOf(a)));
 const solve=new Function(section('const clamp = (v, a, b)','function backdropTexture')+
   section('const W = {};        // final','function applyMorphs')+'return computeMorphs')();
 const xml=fs.readFileSync(input,'utf8');
 const ps=Array.from(xml.matchAll(/<phoneme\s+([^>]+)/g),m=>{
   const a=Object.fromEntries(Array.from(m[1].matchAll(/([\w-]+)="([^"]*)"/g),z=>z.slice(1)));
   return {ipa:a.ipa,viseme:a.viseme,startMs:+a['start-ms'],endMs:+a['end-ms'],weight:+(a.weight??.85),seal:a.seal==='true',attackMs:+a['attack-ms'],releaseMs:+a['release-ms']};
 });
 const frame=tMs=>({...solve({},{},0,{phonemes:ps,tMs,playing:true,energy:.7})});
 const duration=+xml.match(/<source-audio.*?duration-ms="(\d+)"/)[1];
 const total=Math.ceil(duration*.06);
 for(let k=0;k<total;k++){
   const v=frame(k*1000/60);
   for(const x of Object.values(v))assert(x>=0&&x<=1);
 }
 let seals=0;
 for(const p of ps.filter(x=>['b','m','p'].includes(x.ipa))){
   const v=frame((p.startMs+p.endMs)/2);
   assert(v.jawOpen<.001&&v.viseme_PP>.85);seals++;
 }
 console.log({total,phones:ps.length,seals});
}
