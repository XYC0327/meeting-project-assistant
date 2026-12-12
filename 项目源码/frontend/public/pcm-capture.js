// AudioWorklet: continuous PCM16 at 16kHz, 100ms per message. No recorder/file upload.
class PcmCapture extends AudioWorkletProcessor {
 constructor(){super();this.phase=0;this.sum=0;this.count=0;this.chunk=new Int16Array(1600);this.offset=0;this.energy=0}
 process(inputs){
  const input=inputs[0]?.[0];if(!input)return true
  for(const sample of input){
   this.sum+=sample;this.count++;this.phase+=16000
   if(this.phase>=sampleRate){
    this.phase-=sampleRate;const value=Math.max(-1,Math.min(1,this.sum/this.count));this.sum=0;this.count=0
    this.chunk[this.offset++]=Math.round(value*(value<0?32768:32767))
    this.energy+=value*value
    if(this.offset===1600){this.port.postMessage({pcm:this.chunk.buffer,rms:Math.sqrt(this.energy/1600)},[this.chunk.buffer]);this.chunk=new Int16Array(1600);this.offset=0;this.energy=0}
   }
  }
  return true
 }
}
registerProcessor('pcm-capture',PcmCapture)
