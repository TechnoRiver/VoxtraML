// Node 20+. Verify the Studio synths independently of browser transport.
const fs=require('node:fs'), assert=require('node:assert/strict');
process.chdir(__dirname+'/..');
const html=fs.readFileSync('webapps/voxtraml-studio.html','utf8');
const section=(a,b)=>html.slice(html.indexOf(a),html.indexOf(b,html.indexOf(a)));
const {world,formant,wav}=new Function(section('function makeCurveSampler','function timingFps')+
 section('function base64ToUint8Array','// Convert parsed XML')+
 section('const FORMANT_TABLE =','return buf;\n  }')+'return buf;} return {world:synthesizeWorldReconstruction,formant:synthesizeSamples,wav:encodeWavPcm16}')();
function attrs(tag){
 return Object.fromEntries(Array.from(tag.matchAll(/([\w-]+)="([^"]*)"/g),m=>[m[1].replace(/-(.)/g,(_,c)=>c.toUpperCase()),isNaN(+m[2])?m[2]:+m[2]]));
}
(async()=>{
 for(const dir of ['examples/articulation','examples/natural_from_webapp']){
  for(const file of fs.readdirSync(dir).filter(f=>f.endsWith('.voxtraml'))){
   const xml=fs.readFileSync(dir+'/'+file,'utf8');
   const rec=xml.match(/<acoustic-frames ([^>]+)>([^<]+)/);
   const curves={};
   for(const [,a,v] of xml.matchAll(/<curve ([^>]+)>([^<]+)/g))
    curves[attrs(a).name]={kind:'dense',stepMs:10,startMs:0,values:v.trim().split(/\s+/).map(Number)};
   const phonemes=Array.from(xml.matchAll(/<phoneme ([^>]+)/g),m=>({...attrs(m[1]),voiced:attrs(m[1]).voiced==='true'}));
   const totalMs=rec?attrs(xml.match(/<audio [^>]+/)[0]).durationMs:curves.f0.values.length*10;
   const {samples,sr}=rec?await world({phrases:[],words:[],reconstruction:{...attrs(rec[1]),payload:rec[2]}}):
      {sr:24000,samples:formant({totalMs,curves,phonemes,events:[],baseF0:118},24000)};
   assert(samples.every(v=>Number.isFinite(v)&&Math.abs(v)<=1)&&samples.some(v=>Math.abs(v)>.01));
   assert(Math.abs(samples.length/sr*1000-totalMs-(rec?0:250))<15);
   console.log(file,samples.length,sr);
   if(!rec&&process.argv.includes('--wav'))fs.writeFileSync(dir+'/'+file.replace('.voxtraml','.wav'),wav(samples,sr));
  }
 }
})();
