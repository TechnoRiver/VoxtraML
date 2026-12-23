// Classic local scripts support offline file: launches without a web server.
(() => {
  const sr=24000;
  const voices={af_heart:'Heart',af_bella:'Bella',af_nicole:'Nicole',af_sarah:'Sarah',
    am_michael:'Michael',am_adam:'Adam',am_fenrir:'Fenrir',am_puck:'Puck'};
  let worker,pending,backend=null,failedGPU='',preferred='';
  const cache=new Map();
  let cacheBytes=0;
  function workerBody(){
    let session,voices;
    self.onmessage=async ({data})=>{
      try {
        if(data.weights){
          const {model,wasm,...banks}=data.weights;
          voices=Object.fromEntries(Object.entries(banks).map(([k,v])=>[k,new Float32Array(v.buffer)]));
          ort.env.wasm.numThreads=1;
          ort.env.wasm.wasmBinary=wasm;
          const glue=URL.createObjectURL(new Blob([data.glue],{type:'text/javascript'}));
          ort.env.wasm.wasmPaths={mjs:glue,wasm:data.gpu?'ort-wasm-simd-threaded.jsep.wasm':'ort-wasm-simd-threaded.wasm'};
          try{
            if(data.gpu){
              const adapter=await navigator.gpu?.requestAdapter({powerPreference:'high-performance'});
              if(!adapter)throw Error('WebGPU unavailable in worker');
              ort.env.webgpu.adapter=adapter;
            }
            session=await ort.InferenceSession.create(model,{executionProviders:data.gpu?['webgpu','wasm']:['wasm']});
            if(data.gpu && !ort.env.webgpu.device)throw Error('WebGPU device unavailable');
          }finally{URL.revokeObjectURL(glue);}
          postMessage({ready:true});
          return;
        }
        const {ids,voice,speed}=data;
        const start=(ids.length-2)*256;
        const result=await session.run({
          input_ids:new ort.Tensor('int64',BigInt64Array.from(ids,BigInt),[1,ids.length]),
          style:new ort.Tensor('float32',voices[voice].slice(start,start+256),[1,256]),
          speed:new ort.Tensor('float32',Float32Array.of(speed),[1])
        });
        const pcm=result.waveform.data.slice();
        const durations=Array.from(result['/encoder/Gather_output_0'].data,Number);
        if(pcm.length<96 || !pcm.every(Number.isFinite) || !pcm.some(x=>Math.abs(x)>.002) ||
          durations.length!==ids.length || durations.some(x=>x<=0) || pcm.length%12) throw Error('Invalid neural output');
        postMessage({pcm,durations},[pcm.buffer]);
      }catch(e){postMessage({error:String(e.message||e)});}
    };
  }
  function reset(){
    worker?.terminate();worker=null;backend=null;
    pending?.reject(Error('Stopped'));pending=null;
  }
  function call(data,transfer=[],timeout=0){
    return new Promise((resolve,reject)=>{
      const timer=timeout?setTimeout(()=>{reject(Error('Backend timed out'));reset();},timeout):null;
      pending={resolve:v=>{clearTimeout(timer);resolve(v)},reject:e=>{clearTimeout(timer);reject(e)}};
      try{worker.postMessage(data,transfer);}catch(e){pending.reject(e);pending=null;}
    });
  }
  function concat(...parts){
    const out=new Uint8Array(parts.reduce((n,x)=>n+x.length,0));
    let offset=0;
    for(const p of parts){out.set(p,offset);offset+=p.length;}
    return out;
  }
  async function prepare(mode,report,signal){
    if(worker&&backend===mode)return;
    reset();
    const gpu=mode==='webgpu';
    const weights={},counts={};
    window.voxBlock=(key,size,offset,b64)=>{
      if(gpu && key==='wasm')return;
      const bytes=weights[key] ||= new Uint8Array(size);
      if(bytes.setFromBase64){bytes.subarray(offset).setFromBase64(b64);counts[key]=(counts[key]||0)+Math.floor(b64.length*3/4)-(b64.endsWith('==')?2:b64.endsWith('=')?1:0);return;}
      const block=atob(b64);
      for(let i=0;i<block.length;i++)bytes[offset+i]=block.charCodeAt(i);
      counts[key]=(counts[key]||0)+block.length;
    };
    const parts=['part00','part01','part02','part03','part04','part05','voices'];
    if(gpu)parts.push('gpu','gpu0','gpu1');
    try{
      for(const [i,file] of parts.entries()){
        signal.throwIfAborted();
        report('Loading '+(gpu?'WebGPU':'CPU')+' · '+(i+1)+' / '+parts.length);
        const script=document.createElement('script');
        try{
          await new Promise((ok,fail)=>{
            script.src='neural/'+file+'.js';script.onload=ok;
            script.onerror=()=>fail(Error('Missing '+file+'.js. Extract the complete ZIP.'));
            document.head.append(script);
          });
        }finally{script.remove();}
      }
    }finally{delete window.voxBlock;}
    signal.throwIfAborted();
    if(!weights.model || Object.keys(weights).some(k=>weights[k].length!==counts[k]) ||
       Object.keys(voices).some(k=>counts[k]!==522240))throw Error('Incomplete voice or model data');
    const info=gpu?window.voxGpuInfo:{ort:window.voxOrt,glue:window.voxGlue};
    if(gpu){
      weights.model=concat(weights.prefix,weights.model.subarray(info.start,info.end),weights.suffix);
      weights.wasm=concat(weights.jsep0,weights.jsep1);
      for(const k of ['prefix','suffix','jsep0','jsep1'])delete weights[k];
    }
    report('Preparing '+(gpu?'WebGPU':'CPU')+'…');
    const url=URL.createObjectURL(new Blob([info.ort,'\n(',workerBody.toString(),')();'],{type:'text/javascript'}));
    try{worker=new Worker(url);}finally{URL.revokeObjectURL(url);}
    worker.onerror=e=>{pending?.reject(Error(e.message||'Worker unavailable'));reset();};
    worker.onmessage=({data})=>{
      const req=pending;pending=null;
      if(data.error)req?.reject(Error(data.error));else req?.resolve(data);
    };
    await call({weights,glue:info.glue,gpu},Object.values(weights).map(a=>a.buffer),90000);
    backend=mode;
  }
  async function choose(mode){
    if(mode==='cpu'||(mode==='auto'&&preferred==='cpu'))return 'cpu';
    if(mode==='auto' && failedGPU)return 'cpu';
    if(backend==='webgpu')return backend;
    try{
      const a=await navigator.gpu?.requestAdapter({powerPreference:'high-performance'});
      if(!a){failedGPU='WebGPU unavailable';return 'cpu';}
      if(mode==='auto' && (a.isFallbackAdapter||a.info?.isFallbackAdapter||/swiftshader|llvmpipe/i.test(a.info?.architecture||''))){
        failedGPU='Software graphics adapter';return 'cpu';
      }
      failedGPU='';
      return 'webgpu';
    }catch(e){failedGPU='WebGPU unavailable';return 'cpu';}
  }
  const name=mode=>mode==='webgpu'?'WebGPU':'CPU';
  const keyFor=(mode,ids,voice,speed)=>JSON.stringify([mode,voice,speed,ids]);
  function remember(key,result){
    if(cache.has(key))return;
    cache.set(key,result);cacheBytes+=result.pcm.byteLength;
    while(cacheBytes>16*1024*1024 || cache.size>48){
      const oldest=cache.keys().next().value;
      cacheBytes-=cache.get(oldest).pcm.byteLength;cache.delete(oldest);
    }
  }
  const symbols={'aɪ':'I','eɪ':'A','ɔɪ':'Y','oʊ':'O','aʊ':'W','tʃ':'ʧ','dʒ':'ʤ','ɝ':'ɜɹ','ɜː':'ɜɹ','g':'ɡ','r':'ɹ'};
  function encodeWord(word){
    const entries=[];
    for(const syl of word.syllables){
      let stressed=syl.stress;
      for(const phone of syl.phonemes){
        let code=symbols[phone.ipa] || phone.ipa;
        if(phone.isVowel && stressed){
          code=(stressed===1?'ˈ':'ˌ')+code;
          stressed=0;
        }
        const ids=Array.from(code,x=>window.voxVocab[x]).filter(Number.isInteger);
        if(!ids.length)throw Error('Unsupported phoneme '+phone.ipa);
        entries.push({phone,ids});
      }
    }
    return entries;
  }
  function plan(items){
    const chunks=[];
    for(const phrase of items.filter(x=>x.kind==='phrase')){
      let ids=[0],links=[];
      const flush=(mark,gap)=>{
        if(!links.length)return;
        ids.push(window.voxVocab[mark],0);
        chunks.push({ids,links,gap});
        ids=[0];links=[];
      };
      phrase.words.forEach((w,i)=>{
        const entries=encodeWord(w);
        const len=entries.reduce((n,e)=>n+e.ids.length,0);
        if(len>480)throw Error('Please split the very long word.');
        if(ids.length+len>240)flush(',',0);
        if(links.length)ids.push(window.voxVocab[' ']);
        for(const entry of entries){
          const from=ids.length;ids.push(...entry.ids);
          links.push({phone:entry.phone,from,to:ids.length});
        }
        if(phrase.inlineBreaks[i])ids.push(window.voxVocab[',']);
      });
      flush(phrase.phraseType.includes('question')?'?':phrase.phraseType==='exclamation'?'!':phrase.phraseType==='continuation'?',':'.',0);
    }
    if(!chunks.length)throw Error('Type some English text to speak.');
    return chunks;
  }
  async function synth(items,voice,speed,report,signal,mode='auto'){
    const chunks=plan(items);
    const stop=()=>reset();
    signal.addEventListener('abort',stop,{once:true});
    let offset=0,hits=0,rerouted=false,runMs=0;
    const buffers=[];
    let target=await choose(mode);
    try{
      for(const [i,chunk] of chunks.entries()){
        signal.throwIfAborted();
        const key=()=>keyFor(target,chunk.ids,voice,speed);
        const run=async()=>{
          if(cache.has(key())){hits++;return cache.get(key());}
          await prepare(target,report,signal);
          signal.throwIfAborted();
          report('Generating · '+name(target)+' · '+(i+1)+' / '+chunks.length);
          const t=performance.now();
          const result=await call({ids:chunk.ids,voice,speed},[],target==='webgpu'?120000:0);
          runMs+=performance.now()-t;
          remember(key(),result);return result;
        };
        let result;
        try{result=await run();}
        catch(e){
          signal.throwIfAborted();
          reset();
          if(target==='cpu')throw e;
          console.warn('WebGPU failed; retrying on CPU',e);
          failedGPU='WebGPU failed';rerouted=true;target='cpu';
          report('Retrying on CPU…');result=await run();
        }
        const {pcm:raw,durations}=result;
        const boundaries=[0];
        for(const duration of durations)boundaries.push(boundaries.at(-1)+duration);
        // Remove excess leading/trailing silence, keeping breath and stop onsets.
        const pos=idx=>Math.round(raw.length*boundaries[idx]/boundaries.at(-1));
        let first=0,last=raw.length;
        while(first<last && Math.abs(raw[first])<.002)first++;
        while(last>first && Math.abs(raw[last-1])<.002)last--;
        if(first===last)throw Error("The voice returned silence.");
        const start=Math.max(0,Math.floor((Math.min(first,pos(1))-2400)/12)*12);
        const end=Math.min(raw.length,Math.ceil((Math.max(last,pos(boundaries.length-3))+2880)/12)*12);
        const pcm=raw.slice(start,end);
        const ms=idx=>Math.round((offset+pos(idx)-start)/24);
        for(const {phone,from,to} of chunk.links){
          phone.startMs=ms(from);phone.endMs=ms(to);
          phone.attackMs=Math.min(phone.attackMs,Math.floor((phone.endMs-phone.startMs)/3));
          phone.releaseMs=Math.min(phone.releaseMs,Math.floor((phone.endMs-phone.startMs)/3));
        }
        // Short fades suppress clicks at independently generated clause joins.
        for(let k=0;k<96;k++){pcm[k]*=k/96;pcm[pcm.length-1-k]*=k/96;}
        buffers.push({offset,pcm});
        offset+=pcm.length+chunk.gap*24;
      }
    }finally{signal.removeEventListener('abort',stop);}
    const samples=new Float32Array(offset);
    for(const b of buffers)samples.set(b.pcm,b.offset);
    const span=(o,children)=>{o.startMs=children[0].startMs;o.endMs=children.at(-1).endMs;};
    for(const p of items.filter(x=>x.kind==='phrase')){
      for(const w of p.words){
        for(const s of w.syllables)span(s,s.phonemes);
        span(w,w.syllables);
      }
      for(const k in p.inlineBreaks)p.inlineBreaks[k]=[p.words[k].endMs,p.words[Number(k)+1].startMs];
      span(p,p.words);
    }
    const totalMs=Math.round(offset*1000/sr);
    items.forEach((p,i)=>{
      if(p.kind!=='pause')return;
      p.startMs=items[i-1]?.endMs??0;
      p.endMs=items[i+1]?.startMs??totalMs;
    });
    return {items,totalMs,samples,sr,hits,runMs,device:name(target),
      note:mode!=='cpu'&&target==='cpu'?(rerouted?failedGPU:preferred==='cpu'&&mode==='auto'?'Speed test chose CPU':failedGPU):''};
  }
  // Benchmark the same phone sequence at identical settings, bypassing the phrase cache.
  async function benchmark(voice,report,signal){
    const ids=Array.from('$ɡˈʊd mˈɔɹnɪŋ!$',x=>window.voxVocab[x]);
    const stop=()=>reset();
    signal.addEventListener('abort',stop,{once:true});
    const rates={};
    try{
      const gpu=await choose('webgpu');
      for(const target of gpu==='webgpu'?['cpu','webgpu']:['cpu']){
        signal.throwIfAborted();
        await prepare(target,report,signal);
        let seconds=0,audio=0;
        for(let i=0;i<3;i++){
          signal.throwIfAborted();
          report(name(target)+(i?' · speed test '+i+' / 2':' · warming up…'));
          const start=performance.now();
          const r=await call({ids,voice,speed:1},[],90000);
          if(i){seconds+=(performance.now()-start)/1000;audio+=r.pcm.length/sr;}
        }
        rates[target]=audio/seconds;
      }
    }catch(e){
      reset();
      signal.throwIfAborted();
      if(!rates.cpu)throw e;
      failedGPU='WebGPU test failed';
    }finally{signal.removeEventListener('abort',stop);}
    preferred=rates.webgpu>rates.cpu?'webgpu':'cpu';
    return {rates,preferred:name(preferred),reason:rates.webgpu?'':failedGPU};
  }
  window.voxNeural={synth,voices,benchmark};

})();
