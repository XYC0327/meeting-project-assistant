/** Plays PCM16 little endian at the provider's 24kHz rate; stop removes all queued audio. */
export class VoicePlayer {
 private sources=new Set<AudioBufferSourceNode>()
 private next=0
 private context:AudioContext
 private onIdle?:()=>void
 constructor(context:AudioContext,onIdle?:()=>void){this.context=context;this.onIdle=onIdle}
 get playing(){return this.sources.size>0}
 play(encoded:string){
  const raw=atob(encoded)
  if(!raw.length||raw.length%2)throw new Error('实时音频格式无效，请重新开始。')
  if(this.next-this.context.currentTime>20)throw new Error('播报排队过长，请打断后缩小问题范围。')
  const buffer=this.context.createBuffer(1,raw.length/2,24000),data=buffer.getChannelData(0)
  for(let i=0;i<data.length;i++){let v=raw.charCodeAt(i*2)|(raw.charCodeAt(i*2+1)<<8);if(v>=32768)v-=65536;data[i]=v/32768}
  const source=this.context.createBufferSource();source.buffer=buffer;source.connect(this.context.destination)
  const start=Math.max(this.context.currentTime+.015,this.next);this.next=start+buffer.duration
  this.sources.add(source);source.onended=()=>{source.disconnect();this.sources.delete(source);if(!this.sources.size)this.onIdle?.()};source.start(start)
  return Math.max(0,(start-this.context.currentTime)*1000)
 }
 stop(){for(const source of this.sources){try{source.stop()}catch{}source.disconnect()}this.sources.clear();this.next=this.context.currentTime}
}
