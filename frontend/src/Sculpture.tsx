import {memo,useEffect,useMemo,useRef,useState,type CSSProperties} from 'react'
import {paint} from './SculptureGeometry'
import {clamp,design,ids,shapeFor,type Params} from './SculptureDesign'
import {Slice} from './SculptureSlice'
import './Sculpture.css'

export type SculptureProps={axes?:{id:string,value:number}[],progress?:number,role?:string,still?:boolean,small?:boolean,seed?:string}
const simple='(max-width: 720px), (prefers-reduced-motion: reduce), (forced-colors: active), (prefers-contrast: more)'

function ObjectView({params}:{params:Params}){
 const ref=useRef<HTMLCanvasElement>(null)
 const [lost,setLost]=useState(false)
 const target=useRef(params)
 useEffect(()=>{target.current=params},[params])
 useEffect(()=>{
  if(!ref.current||lost)return
  const canvas=ref.current
  const stop=()=>setLost(true)
  canvas.addEventListener('webglcontextlost',stop)
  const renderer=(()=>{
   try{return paint(canvas,target.current)}catch{return undefined}
  })()
  if(!renderer){
    stop()
    return ()=>canvas.removeEventListener('webglcontextlost',stop)
  }
  let x=0,y=0,px=0,py=0,active=true,visible=true,frame=0,last=0,elapsed=0
  const pointer=(e:PointerEvent)=>{
   if(e.pointerType!=='mouse')return
   px=(e.clientX/innerWidth-.5)*2
   py=(e.clientY/innerHeight-.5)*2
  }
  function tick(now:number){
   if(!active||!visible||document.hidden||!renderer)return
   if(now-last>=15.8){
     x+=(px-x)*.12
     y+=(py-y)*.12
     const step=Math.min(.07,(now-last)/1000)
     elapsed+=step
     last=now
     try{renderer.render(elapsed,x,y,target.current,step)}catch{stop();return}
   }
   frame=requestAnimationFrame(tick)
  }
  const restart=()=>{
   cancelAnimationFrame(frame)
   if(active&&visible&&!document.hidden)frame=requestAnimationFrame(tick)
  }
  const observer=typeof IntersectionObserver!=='undefined'?new IntersectionObserver(([entry])=>{visible=entry.isIntersecting;restart()}):null
  observer?.observe(canvas)
  window.addEventListener('pointermove',pointer,{passive:true})
  document.addEventListener('visibilitychange',restart)
  try{renderer.render(0,0,0,target.current,0);restart()}catch{stop()}
  return ()=>{
    active=false
    cancelAnimationFrame(frame)
    document.removeEventListener('visibilitychange',restart)
    window.removeEventListener('pointermove',pointer)
    canvas.removeEventListener('webglcontextlost',stop)
    observer?.disconnect()
    renderer.dispose()
  }
 },[lost])
 return lost?<Slice params={params} small={false}/>:<canvas ref={ref}/>
}

const StaticView=memo(Slice)
const DynamicView=memo(ObjectView)
export default function Sculpture({axes,role,progress=0,still=false,small=false,seed}:SculptureProps){
 const [simpleMode,setSimpleMode]=useState(()=>typeof window==='undefined'||matchMedia(simple).matches)
 useEffect(()=>{
  if(still||small)return
  const media=matchMedia(simple),check=()=>setSimpleMode(media.matches)
  check()
  media.addEventListener('change',check)
  return ()=>media.removeEventListener('change',check)
 },[small,still])
 const values=ids.map(id=>clamp((axes?.find(a=>a.id===id)?.value??50)/100))
 const shape=shapeFor(role)
 const [a,b,c,d,e]=values
 const params=useMemo(()=>design(shape,[a,b,c,d,e],clamp(progress),seed),[a,b,c,d,e,shape,progress,seed])
 const flat=simpleMode||still||small
 const [ink,body,sky]=params.colors.map(tone=>'rgb('+tone.map(v=>Math.round(v*255)).join(' ')+')')
 const palette={'--sculpture-ink':ink,'--sculpture-body':body,'--sculpture-sky':sky} as CSSProperties
 return <div className="sculpture" style={palette} aria-hidden="true" data-size={small?'small':'full'} data-shape={shape} data-flat={flat} data-style={ids[params.family]||'welcome'} data-variant={params.variant}>
   {flat?<StaticView params={params} small={small}/>:<DynamicView key={shape} params={params}/>}
 </div>
}
