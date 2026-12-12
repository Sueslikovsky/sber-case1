import {useId} from 'react'
import {silhouette,type Params,type Point} from './SculptureDesign'
import {symbols} from './SculptureRoles'

const degrees=180/Math.PI
const rgb=(vs:Point)=>'rgb('+vs.map(v=>Math.round(255*v)).join(',')+')'
const round=(v:number)=>Math.round(v*1000)/1000

function Emblem({p,id}:{p:Params,id:string}){
 const tones=p.colors.map(rgb)
 const parts=symbols(p.shape)
 return <g transform="scale(1 -1)">
   <defs>
    {parts.map(({hue},i)=><linearGradient key={i} id={id+i} x1=".15" y1="1" x2=".7" y2="0">
      <stop offset="0" stopColor={tones[hue>.68?3:hue>.35?2:hue>.14?1:0]}/>
      <stop offset="1" stopColor={tones[hue>.68?2:hue>.35?1:0]}/>
    </linearGradient>)}
   </defs>
   {parts.map(({center,half,bevel,tilt},i)=>
     <rect key={i} x={-half[0]} y={-half[1]} width={2*half[0]} height={2*half[1]} rx={bevel}
       transform={'translate('+center[0]+' '+center[1]+')rotate('+tilt*degrees+')'} fill={'url(#'+id+i+')'}/>)}
 </g>
}

function Monument({p,id,small}:{p:Params,id:string,small:boolean}){
 const {rows,midX,midY,scale}=silhouette(p,small?29:62,small?52:92)
 const [ink,body,sky,tip]=p.colors.map(rgb)
 const line=(values:number[])=>values.map((x,i)=>round(x)+','+round(rows[i].h))
 const path=(a:number[],b:number[])=>'M'+line(a).concat(line(b).reverse()).join(' ')+'Z'
 const outline=path(rows.map(r=>r.lo),rows.map(r=>r.hi))
 const cell=Math.PI*2/p.folds
 const strips=[]
 const phase=p.phase%cell
 // Unroll the front half of each ring onto the shared outline. Clamping
 // at either silhouette avoids jumps where a rib rolls behind the model.
 const edge=(k:number)=>rows.map(({y,lo,hi})=>{
   const a=p.twist*(.54*y+.08*y**3)+p.twirl*y*y+phase+k*cell
   const x=.5+.5*Math.cos(Math.min(Math.PI,Math.max(0,a)))
   return lo+x*(hi-lo)
 })
 const start=-Math.ceil(3/cell)-1,end=Math.ceil((Math.PI+3)/cell)
 for(let k=start;k<end;k++){
   const a=edge(k-.5),b=edge(k+.5)
   if(!a.some((x,i)=>Math.abs(x-b[i])>.001))continue
   const parts=small?4:8
   for(let j=0;j<parts;j++){
     const x=j/parts-.5
     const brightness=Math.cos((x-.12)*Math.PI*2)
     strips.push(<path key={k+'-'+j} d={path(edge(k+x),edge(k+x+1.01/parts))}
       fill={brightness>0?'white':ink} opacity={Math.abs(brightness)*(brightness>0?.32:.38)}/>)
   }
 }
 return <g transform={'scale('+scale+' '+(-scale)+')translate('+(-midX)+' '+(-midY)+')rotate('+p.tilt*degrees+')'}>
  <defs>
   <linearGradient id={id} x1=".27" y1="1" x2=".8" y2="0">
    <stop stopColor={tip}/><stop offset=".29" stopColor={sky}/><stop offset=".66" stopColor={body}/><stop offset="1" stopColor={ink}/>
   </linearGradient>
   <linearGradient id={id+'side'}>
    <stop stopColor={ink} stopOpacity=".23"/><stop offset=".4" stopColor="white" stopOpacity=".06"/>
    <stop offset="1" stopColor={ink} stopOpacity=".42"/>
   </linearGradient>
   {!small&&<filter id={id+'blur'} x="-.1" y="-.1" width="1.2" height="1.2"><feGaussianBlur stdDeviation=".035"/></filter>}
   <clipPath id={id+'cut'}><path d={outline}/></clipPath>
  </defs>
  <path d={outline} fill={'url(#'+id+')'}/>
  <g clipPath={'url(#'+id+'cut)'}>
   <g filter={small?undefined:'url(#'+id+'blur)'}>{strips}</g>
   <path d={outline} fill={'url(#'+id+'side)'}/>
  </g>
 </g>
}

export function Slice({params:p,small}:{params:Params,small:boolean}){
 const id='pulse-slice'+useId().replace(/[^a-zA-Z0-9]/g,'')
 return <svg viewBox="-1 -1 2 2" width="100%" height="100%" focusable="false" aria-hidden="true">
   {p.shape==='profile'?<Monument p={p} id={id} small={small}/>:<Emblem p={p} id={id}/>}
 </svg>
}
