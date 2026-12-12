import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {runInNewContext} from 'node:vm'
import {readEvents,latencySummary,readableAnswer} from '../src/utils/assistantStream.ts'
import {VoicePlayer} from '../src/utils/voiceAudio.ts'
import {LiveTranscript,inputHealth} from '../src/utils/liveTranscript.ts'

test('stream decoder preserves Chinese and emoji across byte boundaries and final unterminated event',async()=>{
 const bytes=new TextEncoder().encode('{"type":"delta","text":"中文🙂"}\n{"type":"done"}')
 const body=new ReadableStream({start(c){for(const byte of bytes)c.enqueue(Uint8Array.of(byte));c.close()}}),events:unknown[]=[]
 await readEvents(new Response(body),e=>events.push(e))
 assert.deepEqual(events,[{type:'delta',text:'中文🙂'},{type:'done'}])
})
test('stream processing error cancels the underlying response',async()=>{
 let cancelled=false
 const body=new ReadableStream({start(c){c.enqueue(new TextEncoder().encode('{"type":"error"}\n'))},cancel(){cancelled=true}})
 await assert.rejects(readEvents(new Response(body),()=>{throw new Error('invalid response')}))
 assert.equal(cancelled,true)
})
test('latency metrics have no fabricated samples and use measured nearest ranks',()=>{
 assert.equal(latencySummary([]),null)
 assert.deepEqual(latencySummary([500,100,300,NaN,-1]),{count:3,p50:300,p95:500})
})
test('answers present readable references without exposing provider identifiers',()=>{
 assert.equal(readableAnswer('确认安排[E123]。🙂',['E123']),'确认安排[依据1]。🙂')
 assert.equal(readableAnswer('有待核查[Eunknown]。',['E123']),'有待核查[引用待核查]。')
 assert.equal(readableAnswer('确认安排[E12',['E123']),'确认安排')
})
test('playback stop clears all queued sources and next answer starts without stale queue delay',()=>{
 const sources:{stopped:boolean;start:number;onended:(()=>void)|null}[]=[]
 const ctx={currentTime:2,destination:{},createBuffer(_channels:number,length:number,rate:number){return {duration:length/rate,getChannelData(){return new Float32Array(length)}}},createBufferSource(){const source={stopped:false,start:0,onended:null as (()=>void)|null,buffer:null,connect(){},disconnect(){},start(when:number){this.start=when},stop(){this.stopped=true}};sources.push(source as never);return source}}
 const player=new VoicePlayer(ctx as unknown as AudioContext),encoded=btoa('\0\0'.repeat(2400))
 player.play(encoded);player.play(encoded);assert.equal(player.playing,true)
 player.stop();assert.equal(player.playing,false);assert.equal(sources.every(s=>s.stopped),true)
 player.play(encoded);assert.ok(sources[2]!.start<2.02)
 assert.throws(()=>player.play(btoa('x')))
})
test('capture worklet produces 100ms PCM16 frames at both browser sample rates',()=>{
 const script=readFileSync(new URL('../public/pcm-capture.js',import.meta.url),'utf8')
 for(const rate of [16000,48000]){
  const frames:{pcm:ArrayBuffer;rms:number}[]=[];let Processor:any
  runInNewContext(script,{sampleRate:rate,AudioWorkletProcessor:class{port={postMessage(packet:{pcm:ArrayBuffer;rms:number}){frames.push(packet)}}},registerProcessor(_name:string,c:any){Processor=c},Int16Array,Math})
  const processor=new Processor();processor.process([[new Float32Array(rate/10).fill(.5)]])
  assert.equal(frames.length,1);const samples=new Int16Array(frames[0]!.pcm);assert.equal(samples.length,1600);assert.equal(samples[0],16384);assert.equal(frames[0]!.rms,.5)
 }
})
test('live subtitles show provisional text then authoritative final without mixing turns',()=>{
 const live=new LiveTranscript()
 live.accept({type:'speech.started',id:'one'})
 live.accept({type:'user.partial',id:'one',confirmed:'请问',stash:'谁负'})
 assert.equal(live.phase,'partial');assert.equal(live.confirmed,'请问');assert.equal(live.tentative,'谁负')
 live.accept({type:'user.final',id:'one',text:'请问谁负责？🙂'})
 assert.equal(live.phase,'final');assert.equal(live.confirmed,'请问谁负责？🙂');assert.equal(live.tentative,'')
 live.accept({type:'speech.started',id:'two'})
 live.accept({type:'user.final',id:'one',text:'迟到的旧句'})
 assert.equal(live.id,'two');assert.equal(live.confirmed,'')
 live.accept({type:'user.failed',id:'two',message:'请重新说'})
 assert.equal(live.phase,'failed');assert.equal(live.detail,'请重新说')
})
test('ambient speech and silent input are distinguished from a recognized question',()=>{
 const live=new LiveTranscript();live.ambient({type:'user.ambient',text:'嗯'})
 assert.equal(live.phase,'ambient');assert.equal(live.confirmed,'嗯')
 live.accept({type:'speech.started',id:'q'});live.ambient({type:'user.ambient',text:'旁人说话'})
 assert.equal(live.phase,'speaking');assert.equal(live.confirmed,'')
 live.accept({type:'user.final',id:'q',text:''});assert.equal(live.phase,'failed')
 assert.match(inputHealth(10000,0,0,0,0),/暂未收到麦克风/)
 assert.match(inputHealth(10000,0,9999,9999,0),/尚未收到后端/)
 assert.match(inputHealth(10000,0,9999,0,9999),/暂未检测到明显声音/)
 assert.match(inputHealth(10000,0,9999,9999,9999),/本机检测到声音/)
})
