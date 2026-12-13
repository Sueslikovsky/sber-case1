import {demoStudent,demoHeaders} from './demoStudent'
import type {Plan} from './api'

// Only this tab knows its random dialogue identifier. No account ID or free text.
const storageKey=demoStudent?'pulse.demo.dialogue.v1':'pulse.dialogue.v1'
const ephemeral=location.pathname==='/embed'||new URLSearchParams(location.search).has('study')||new URLSearchParams(location.search).get('assistant')==='1'
let current=''
function restoreId(){
  if(ephemeral)return ''
  try{return sessionStorage.getItem(storageKey)??''}catch{return ''}
}
function replaceId(value:string){
  current=value
  if(ephemeral)return
  try{if(value)sessionStorage.setItem(storageKey,value);else sessionStorage.removeItem(storageKey)}catch{/* in-memory only */}
}
export function conversation(){
  if(!current)current=restoreId()
  if(!/^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/.test(current)){
    const bytes=crypto.getRandomValues(new Uint8Array(16))
    bytes[6]=bytes[6]&15|64
    bytes[8]=bytes[8]&63|128
    replaceId(Array.from(bytes,(v,i)=>([4,6,8,10].includes(i)?'-':'')+v.toString(16).padStart(2,'0')).join(''))
  }
  return current
}
export function endConversation(reason?:string){
  meter=undefined
  const id=current||restoreId()
  if(id&&reason)void fetch('/api/v1/economy/exit',{method:'POST',headers:{...demoHeaders(),'Content-Type':'application/json','X-Pulse-Session':id},body:JSON.stringify({reason}),keepalive:true}).catch(()=>{})
  replaceId('')
}
type Meter={tokens:number,estimated:number,limit:number,remaining:number}
let meter:Meter|undefined
export function updateMeter(res:Response){
 if(!res.ok||!res.headers.has('X-Pulse-Tokens')||res.headers.get('X-Pulse-Session')!==current)return
 meter={tokens:Number(res.headers.get('X-Pulse-Tokens')),estimated:Number(res.headers.get('X-Pulse-Estimated')),
        limit:Number(res.headers.get('X-Pulse-Token-Limit')),remaining:Number(res.headers.get('X-Pulse-Remaining'))}
}
export const readMeter=()=>meter
export function recordMap(plan:Plan,track_id:string,stage:'map'|'choices'='map'){
  const id=current||restoreId()
  if(!id)return
  const post=()=>fetch('/api/v1/economy/'+stage,{method:'POST',headers:{...demoHeaders(),'Content-Type':'application/json','X-Pulse-Session':id},
    body:JSON.stringify({plan,track_id}),signal:AbortSignal.timeout(10000)})
  void post().then(r=>{if(r.status>=500)throw Error()}).catch(()=>{
    setTimeout(()=>{if(current===id)void post().catch(()=>{})},1500)
  })
}
