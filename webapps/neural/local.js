// Local speech engine. Classic scripts work on file: without a server or fetch().
(() => {
  const sr=24000;
  let worker, loading, pending;
  function workerBody(){
    let session,voices;
    self.onmessage=async ({data})=>{
      try {
        if(data.weights){
          const {model,wasm,af_heart,am_michael}=data.weights;
          voices={af_heart:new Float32Array(af_heart.buffer),am_michael:new Float32Array(am_michael.buffer)};
          ort.env.wasm.numThreads=1;
          ort.env.wasm.wasmBinary=wasm;
          const glue=URL.createObjectURL(new Blob([data.glue],{type:'text/javascript'}));
          ort.env.wasm.wasmPaths={mjs:glue,wasm:'ort-wasm-simd-threaded.wasm'};
          try {session=await ort.InferenceSession.create(model,{executionProviders:['wasm']});}
          finally {URL.revokeObjectURL(glue);}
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
        if(pcm.length<96 || !pcm.every(Number.isFinite) || durations.length!==ids.length) throw Error('Invalid neural output');
        postMessage({pcm,durations},[pcm.buffer]);
      }catch(e){postMessage({error:String(e.message||e)});}
    };
  }
  function call(data,transfer=[]){
    return new Promise((resolve,reject)=>{
      pending={resolve,reject};
      worker.postMessage(data,transfer);
    });
  }
  function reset(){
    worker?.terminate();worker=null;loading=null;
    pending?.reject(Error('Stopped'));pending=null;
  }
  async function load(report){
    const weights={};
    window.voxBlock=(key,size,offset,b64)=>{
      const bytes=weights[key] ||= new Uint8Array(size);
      const block=atob(b64);
      for(let i=0;i<block.length;i++)bytes[offset+i]=block.charCodeAt(i);
    };
    try{
      for(let part=0;part<6;part++){
        report('Loading the bundled voice · '+(part+1)+' / 6');
        const script=document.createElement('script');
        try{
          await new Promise((ok,fail)=>{
            script.src='neural/part0'+part+'.js';
            script.onload=ok;
            script.onerror=()=>fail(Error('Missing '+script.src.split('/').pop()+'. Extract the complete ZIP.'));
            document.head.append(script);
          });
        }finally{script.remove();}
      }
    }finally{delete window.voxBlock;}
    if(!weights.model)throw Error('Incomplete neural model');
    report('Preparing the local voice…');
    const url=URL.createObjectURL(new Blob([window.voxOrt,'\n(',workerBody.toString(),')();'],{type:'text/javascript'}));
    try{worker=new Worker(url);}finally{URL.revokeObjectURL(url);}
    worker.onerror=e=>{pending?.reject(Error(e.message||'Worker unavailable'));reset();};
    worker.onmessage=({data})=>{
      const req=pending;pending=null;
      if(data.error)req.reject(Error(data.error));else req.resolve(data);
    };
    const timer=setTimeout(()=>{
      pending?.reject(Error("Voice initialization timed out. Use a recent Chrome or Edge browser."));
      reset();
    },90000);
    try{await call({weights,glue:window.voxGlue},Object.values(weights).map(a=>a.buffer));}
    finally{clearTimeout(timer);}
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
  async function synth(items,voice,speed,report,signal){
    const chunks=plan(items);
    if(!loading){
      report('Loading the bundled voice…');
      loading=load(report).catch(e=>{reset();throw e;});
    }
    await loading;
    signal.throwIfAborted();
    const stop=()=>reset();
    signal.addEventListener('abort',stop,{once:true});
    let offset=0;
    const buffers=[];
    try{
      for(const [i,chunk] of chunks.entries()){
        report('Generating speech · '+(i+1)+' / '+chunks.length);
        const {pcm:raw,durations}=await call({ids:chunk.ids,voice,speed});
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
        const pcm=raw.subarray(start,end);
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
    return {items,totalMs,samples,sr};
  }
  window.voxNeural={synth};
})();
