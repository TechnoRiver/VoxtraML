// Offline constant-frame-rate renderer. No playback clock or captureStream.
window.exportVoxFrames=async function({canvas,draw,width,height,fps,samples,sr,stereo,progress,cancel}){
  if(!window.VideoEncoder||!window.AudioEncoder||!window.WebMMuxer)
    throw Error('Frame export needs WebCodecs. Try desktop Chrome or select Live recording.');
  let config;
  for(const codec of ['vp8','vp09.00.10.08']){
    const c={codec,width,height,framerate:fps,bitrate:Math.round(width*height*fps*.20),latencyMode:'quality'};
    if((await VideoEncoder.isConfigSupported(c)).supported){config=c;break;}
  }
  const channels=stereo?2:1,rate=48000;
  const ac={codec:'opus',numberOfChannels:channels,sampleRate:rate,bitrate:channels===2?160000:96000};
  if(!config||!(await AudioEncoder.isConfigSupported(ac)).supported)
    throw Error('No compatible VP8/VP9 and Opus encoders. Select Live recording.');
  const duration=samples.length/sr,count=Math.ceil(duration*fps-1e-8);
  const mux=new WebMMuxer.Muxer({target:new WebMMuxer.ArrayBufferTarget(),
    video:{codec:config.codec==='vp8'?'V_VP8':'V_VP9',width,height,frameRate:fps},
    audio:{codec:'A_OPUS',numberOfChannels:channels,sampleRate:rate},firstTimestampBehavior:'offset'});
  let failure,encoded=0,packets=0,ap=0;
  const fail=e=>{failure=e;};
  const stamp=i=>Math.round(i*1e6/fps);
  const video=new VideoEncoder({error:fail,output:(c,m)=>{
    try{
      if(c.timestamp!==stamp(encoded))throw Error('Unexpected frame timestamp at '+encoded);
      mux.addVideoChunk(c,m);encoded++;
    }catch(e){fail(e);}
  }});
  const audio=new AudioEncoder({error:fail,output:(c,m)=>{
    try{mux.addAudioChunk(c,m);packets++;}catch(e){fail(e);}
  }});
  const yieldUI=()=>new Promise(r=>setTimeout(r,0));
  const check=()=>{if(failure)throw failure;if(cancel())throw Error('stopped');};
  try{
    const length=Math.round(duration*rate);
    const ctx=new OfflineAudioContext(channels,length,rate);
    const src=ctx.createBufferSource();
    src.buffer=ctx.createBuffer(channels,stereo?stereo.left.length:samples.length,stereo?stereo.sr:sr);
    if(stereo){src.buffer.copyToChannel(stereo.left,0);src.buffer.copyToChannel(stereo.right,1);}
    else src.buffer.copyToChannel(samples,0);
    src.connect(ctx.destination);src.start();
    const pcm=await ctx.startRendering();
    video.configure(config);audio.configure(ac);
    for(let i=0;i<count;i++){
      check();
      while(video.encodeQueueSize>4 || audio.encodeQueueSize>12){await yieldUI();check();}
      const end=Math.min(length,Math.round((i+1)*rate/fps));
      while(ap<end){
        const n=Math.min(960,length-ap);
        const values=new Float32Array(n*channels);
        for(let k=0;k<channels;k++)values.set(pcm.getChannelData(k).subarray(ap,ap+n),k*n);
        const block=new AudioData({format:'f32-planar',numberOfChannels:channels,numberOfFrames:n,
          sampleRate:rate,timestamp:Math.round(ap*1e6/rate),data:values});
        try{audio.encode(block);}finally{block.close();}
        ap+=n;
      }
      draw(i*1000/fps);
      const frame=new VideoFrame(canvas,{timestamp:stamp(i),duration:stamp(i+1)-stamp(i),alpha:'discard'});
      try{video.encode(frame,{keyFrame:i%(fps*2)===0});}finally{frame.close();}
      progress(i+1,count);
      if(i%3===0)await yieldUI();
    }
    await Promise.all([video.flush(),audio.flush()]);check();
    if(encoded!==count||!packets)throw Error('Incomplete output. Expected '+count+' frames and received '+encoded);
    mux.finalize();
    return {blob:new Blob([mux.target.buffer],{type:'video/webm'}),frames:encoded,fps,channels};
  }finally{
    if(video.state!=='closed')video.close();
    if(audio.state!=='closed')audio.close();
  }
};
