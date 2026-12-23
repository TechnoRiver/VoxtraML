// Local English CTC recognition. The worker processes overlapping 10 s blocks;
// only the central part of each block contributes letter times.
(() => {
  function recognize(){
    self.onmessage=async ({data:{model,wasm,pcm,glue}})=>{
      try{
        ort.env.wasm.numThreads=1;
        ort.env.wasm.wasmBinary=wasm;
        const url=URL.createObjectURL(new Blob([glue],{type:'text/javascript'}));
        ort.env.wasm.wasmPaths={mjs:url,wasm:'ort-wasm-simd-threaded.wasm'};
        const session=await ort.InferenceSession.create(model,{executionProviders:['wasm']});
        URL.revokeObjectURL(url);
        const vocab="____|ETAONIHSRDLUMWCFGYPBVK'XJQZ",letters=[];
        const step=160000;
        for(let i=0;i<pcm.length;i+=step){
          const start=Math.max(0,i-16000);
          let x=pcm.slice(start,i+step+16000),mean=0,energy=0;
          if(x.length<3200){const padded=new Float32Array(3200);padded.set(x);x=padded;}
          for(const v of x){mean+=v;energy+=v*v;}
          mean/=x.length;
          const sigma=Math.sqrt(Math.max(0,energy/x.length-mean*mean));
          if(sigma>.0008){
            for(let k=0;k<x.length;k++)x[k]=(x[k]-mean)/(sigma+1e-5);
            const {logits:y}=await session.run({input_values:new ort.Tensor('float32',x,[1,x.length])});
            let last=-1;
            for(let k=0;k<y.data.length;k+=32){
              let token=0;
              for(let j=1;j<32;j++)if(y.data[k+j]>y.data[k+token])token=j;
              const t=start/16+k/32*20+12;
              if(token>=4 && token!==last && t>=i/16 && t<Math.min(pcm.length,i+step)/16)letters.push([t,vocab[token]]);
              last=token;
            }
          }
          postMessage({progress:Math.min(1,(i+step)/pcm.length)});
        }
        postMessage({letters});
      }catch(e){postMessage({error:e.message||String(e)});}
    };
  }
  async function decode(input,report,signal){
    const blocks={};
    function read(key,n,start,b64){
      if(key!=='wasm' && key!=='speech')return;
      const dst=blocks[key] ||= new Uint8Array(n);
      if(dst.setFromBase64)dst.subarray(start).setFromBase64(b64);
      else{
        const s=atob(b64);
        for(let j=0;j<s.length;j++)dst[start+j]=s.charCodeAt(j);
      }
    }
    const previous=window.voxBlock;
    window.voxBlock=read;
    window.speechBlock=(...params)=>read('speech',...params);
    try{
      report('Loading speech timing model',0);
      for(const name of ['neural/part00',...Array.from({length:6},(_,i)=>'speech/acoustic'+i)]){
        signal.throwIfAborted();
        const script=document.createElement('script');
        try{
          await new Promise((resolve,reject)=>{
            script.src=name+'.js';script.onload=resolve;
            script.onerror=()=>reject(Error('Cannot load '+name));
            document.head.append(script);
          });
        }finally{script.remove();}
      }
    }finally{window.voxBlock=previous;delete window.speechBlock;}
    signal.throwIfAborted();
    const url=URL.createObjectURL(new Blob([window.voxOrt,'\n(',recognize.toString(),')();'],{type:'text/javascript'}));
    const worker=new Worker(url);
    let cancel;
    try{
      return await new Promise((resolve,reject)=>{
        cancel=()=>reject(Error('Analysis stopped'));
        signal.addEventListener('abort',cancel,{once:true});
        worker.onerror=e=>reject(Error(e.message||'Speech worker failed'));
        worker.onmessage=({data})=>{
          if(data.error)reject(Error(data.error));
          else if(data.letters)resolve(data.letters);
          else report('Finding English speech',data.progress);
        };
        const pcm=input.slice();
        worker.postMessage({model:blocks.speech,wasm:blocks.wasm,glue:window.voxGlue,pcm},
          [blocks.speech.buffer,blocks.wasm.buffer,pcm.buffer]);
      });
    }finally{signal.removeEventListener('abort',cancel);worker.terminate();URL.revokeObjectURL(url);}
  }
  function timedWords(letters){
    const groups=[];
    let word=null;
    for(const [t,c] of letters){
      if(c==='|'){word=null;continue;}
      if(!word||t-word.last>280){word={text:'',first:t,last:t,marks:[]};groups.push(word);}
      word.text+=c.toLowerCase();word.last=t;word.marks.push(t);
    }
    const valid=groups.filter(w=>/[a-z]/.test(w.text) && (w.text.length>1 || /[ai]/.test(w.text)));
    return boundaries(valid);
  }
  function boundaries(valid){
    for(let i=0;i<valid.length;i++){
      const w=valid[i],p=valid[i-1],n=valid[i+1];
      w.start=Math.max(0,Math.round(w.first-Math.min(78,p?(w.first-p.last)*.55:78)));
      w.end=Math.round(w.last+Math.min(92,n?(n.first-w.last)*.45:92));
    }
    return valid;
  }
  // Align characters, ignoring spaces. This handles joined words, spelling
  // corrections and missing short words without shifting the rest of a phrase.
  function correct(words,script){
    const chars=[],times=[],target=[],ranges=[];
    for(const w of words)for(let i=0;i<w.text.length;i++){
      if(!/[a-z]/.test(w.text[i]))continue;
      chars.push(w.text[i]);times.push(w.marks[i]);
    }
    for(const word of script){
      const start=target.length;
      for(const c of word.text.toLowerCase())if(/[a-z]/.test(c))target.push(c);
      if(start===target.length)return null;
      ranges.push([start,target.length]);
    }
    const a=chars.length,b=target.length;
    if(!a||!b||a*b>16000000)return null;
    const d=Array.from({length:a+1},()=>new Uint16Array(b+1));
    for(let i=0;i<=a;i++)d[i][0]=i;
    for(let j=0;j<=b;j++)d[0][j]=j;
    const sub=(i,j)=>chars[i-1]===target[j-1]?0:1;
    for(let i=1;i<=a;i++)for(let j=1;j<=b;j++)
      d[i][j]=Math.min(d[i-1][j]+1,d[i][j-1]+1,d[i-1][j-1]+sub(i,j));
    if(d[a][b]>.45*Math.max(a,b))return null;
    const out=new Array(b);
    let i=a,j=b;
    while(i&&j){
      if(d[i][j]===d[i-1][j-1]+sub(i,j))out[--j]=times[--i];
      else if(d[i][j]===d[i-1][j]+1)i--;else j--;
    }
    for(let k=0;k<b;){
      if(out[k]!=null){k++;continue;}
      const start=k;
      while(k<b&&out[k]==null)k++;
      const prev=out[start-1]??Math.max(0,(out[k]??0)-(k-start+1)*40);
      let next=out[k]??prev+(k-start+1)*40;
      const word=ranges.find(([l,h])=>start>=l&&start<h);
      if(word && start>word[0] && k<=word[1])next=Math.min(next,prev+(k-start+1)*54);
      for(let t=start;t<k;t++)out[t]=Math.round(prev+(next-prev)*(t-start+1)/(k-start+1));
    }
    // Keep unmatched letters of a known word near its detected sounds.
    // A missing final letter must not stretch the mouth into a long pause.
    for(const [l,h] of ranges){
      for(let k=l+1;k<h;k++){
        const gap=out[k]-out[k-1];
        if(gap<=260)continue;
        if(k-l>=h-k){
          const step=Math.min(48,((out[h]??(out[k]+100))-out[k-1])/(h-k+1));
          for(let m=k;m<h;m++)out[m]=out[m-1]+step;
        }else{
          const step=Math.min(48,(out[k]-(out[l-1]??0))/(k-l+1));
          for(let m=k-1;m>=l;m--)out[m]=out[m+1]-step;
        }
      }
    }
    const corrected=script.map((word,index)=>{
      const [l,h]=ranges[index],marks=out.slice(l,h);
      return {...word,marks,first:marks[0],last:marks.at(-1)};
    });
    return boundaries(corrected);
  }
  function timeline(letters,script,toPhones,info,total,A){
    let words=timedWords(letters);
    if(script?.length)words=correct(words,script);
    if(!words?.length)return null;
    const segs=[];
    let cursor=0;
    for(const [k,w] of words.entries()){
      const phs=w.phs||toPhones(w.text)[0]?.phs;
      if(!phs?.length)continue;
      const start=Math.max(w.start,cursor),end=Math.min(total,w.end);
      if(end-start<phs.length)continue;
      if(start>cursor)segs.push({ipa:'sil',startMs:cursor,endMs:start,word:-1});
      cursor=start;
      const weights=phs.map(p=>info(p).dur),sum=weights.reduce((x,y)=>x+y,0);
      let cum=0;
      for(let i=0;i<phs.length;i++){
        const ipa=phs[i],u=(cum+=weights[i])/sum;
        const x=u*w.marks.length-.5,lo=Math.floor(x);
        const mark=j=>j<0?start:j>=w.marks.length?end:w.marks[j]-9;
        const anchor=mark(lo)+(x-lo)*(mark(lo+1)-mark(lo));
        const ideal=start+u*(end-start);
        let edge=Math.round(.62*ideal+.38*anchor);
        if(i===phs.length-1)edge=end;
        else edge=Math.max(cursor+1,Math.min(end-(phs.length-i-1),edge));
        const f=A.frames[Math.min(A.frames.length-1,Math.floor((cursor+edge)/2/A.hopMs))];
        segs.push({ipa,startMs:cursor,endMs:edge,word:k,weight:info(ipa).seal?.94:Math.min(.98,.62+.4*f.rmsN)});
        cursor=edge;
      }
    }
    if(cursor<total)segs.push({ipa:'sil',startMs:cursor,endMs:total,word:-1});
    return {words,segs};
  }
  window.VoxAlign={decode,timeline,timedWords};
})();
