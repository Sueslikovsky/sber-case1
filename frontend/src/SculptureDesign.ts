// The same deterministic shape, palette and projection drive both the mesh and the SVG.
export const ids=['logic','communication','code','product','system'] as const
export const clamp=(n:number)=>Math.min(1,Math.max(0,Number.isFinite(n)?n:.5))
export type Shape='profile'|'data'|'tech'|'people'|'guard'|'robot'|'art'|'finance'|'mobile'|'testing'|'law'|'server'
export type Point=[number,number,number]
type Palette=[Point,Point,Point,Point]
export type Params={
  axes:number[],progress:number,shape:Shape,family:number,variant:number,colors:Palette,
  folds:number,flute:number,twist:number,twirl:number,round:number,facet:number,tilt:number,
  bow:number,ratio:number,waist:number,taper:number,phase:number,flair:number,skew:number
}
const {sin,cos,PI}=Math
const TAU=2*PI
export function shapeFor(role?:string):Shape{
 if(!role)return 'profile'
 if(/безопас|pentest|защит|soc\b/i.test(role))return 'guard'
 if(/право|юрид|юрист|адвокат/i.test(role))return 'law'
 if(/финанс|трейд|эконом|инспектор|trader|кредит|бухгалтер/i.test(role))return 'finance'
 if(/android|ios\b|мобильн/i.test(role))return 'mobile'
 if(/тестир|qa\b|качества/i.test(role))return 'testing'
 if(/devops|дежурн|оборудован|инженер данных|баз данных|администр/i.test(role))return 'server'
 if(/анал|данн|data|sql/i.test(role))return 'data'
 if(/робот|инженер/i.test(role))return 'robot'
 if(/дизайн|медиа|креатив|текст|копирайт|маркет|реклам|design/i.test(role))return 'art'
 if(/менедж|клиент|сотруд|люд|управл|кандидат|hr\b|headstart/i.test(role))return 'people'
 return 'tech'
}
// Ink, middle, daylight and tip. The dominant axis sets the colour family.
const palettes=[
 ['1834ac','176be8','21c7f7','7efbea'],
 ['006354','01ad77','58e993','d0fb78'],
 ['ad263e','ef502d','ff9630','ffdd74'],
 ['52289e','8846eb','d074fa','ffb1d5'],
 ['074676','007b9e','0cd5bd','9bfae5'],
 ['10458b','008f89','26df94','bffc5b']
]
const roleFamily:Record<Exclude<Shape,'profile'>,number>={
 data:0,tech:2,people:1,guard:4,robot:2,art:3,finance:1,mobile:0,testing:5,law:2,server:4
}
function rgb(hex:string):Point {
 return [0,2,4].map(i=>parseInt(hex.slice(i,i+2),16)/255) as Point
}
function hash(text:string){
 let h=2166136261
 for(let i=0;i<text.length;i++)h=Math.imul(h^text.charCodeAt(i),16777619)
 h=Math.imul(h^(h>>>16),0x7feb352d)
 h=Math.imul(h^(h>>>15),0x846ca68b)
 return (h^(h>>>16))>>>0
}
export function design(shape:Shape,axes:number[],progress:number,seed=''):Params{
 const high=Math.max(...axes),low=Math.min(...axes)
 const key=seed?.trim()||axes.map(a=>Math.round(a*100)).join(',')
 const home=shape==='profile'&&high===low&&!seed?.trim()
 const dominant=high===low?hash(key)%5:axes.indexOf(high)
 const family=shape==='profile'?(home?5:dominant):roleFamily[shape]
 const variant=hash(key)%40
 const [logic,talk,code,art,system]=axes
 let next=hash(key+'|pulse')
 const rand=()=>{next=(Math.imul(next,1664525)+1013904223)>>>0;return next/4294967296}
 // Eight contours × five fluting patterns in every family. Secondary axes fine-tune the proportions.
 const mode=Math.floor(variant/5)
 const pattern=variant%5
 const forms=[
   [.57,.14,.98, .34,.07],
   [.90,.01,1.02,-.12,.16],
   [.47,.03,1.20, .04,.12],
   [1.16,.01,1.02, .26,.0],
   [.52,.32,1.23, .02,.07],
   [.48,.01, .87,-.06,.0],
   [.63,.02,1.14,-.34,.04],
   [.84,.24, .89, .09,.05]
 ]
 const [baseRound,waist,ratio,taper,bow]=forms[mode]
 const flute=[.14,.20,.21,.23,.12,.19][family]
 const facet=[.62,.02,.78,.08,.51,.02][family]
 const familyRound=[.88,1.16,.84,1.05,.77,1][family]
 const folds=[5,3,4,4,6,5][family]+pattern
 const light=rand()*.12
 const colors=palettes[family].map((c,i)=>{
   const tint=rgb(c),near=rgb(palettes[family][(i+1)%3+1])
   return tint.map((v,k)=>v*(1-light)+near[k]*light)
 }) as Palette
 const base={shape,axes,progress,family,variant,colors}
 if(home)return {...base,folds:7,flute:.215,twist:2.0+.56*progress,twirl:.15,round:.66,facet:.2,tilt:.35,
    ratio:1.08,waist:.06,taper:.07,phase:1.18,bow:.1,flair:.06,skew:.1}
 return {...base,folds,flute:flute*(.81+rand()*.30+art*.16),facet:clamp(facet+.11*logic+.05*code),
   twist:(rand()>.5?1:-1)*(.78+pattern*.28+rand()*.87+talk*.55+(family===3?.64:0)),
   twirl:(rand()-.5)*.8,round:baseRound*familyRound+.05*system,
   tilt:(rand()-.5)*1.22,ratio:ratio+rand()*.11-.04,waist,taper,bow,
   phase:(TAU/folds)*rand(),flair:.015+rand()*.075,skew:(rand()-.5)*.22}
}

export function radial(p:Params,y:number){
 const {folds:n,facet,flute}=p
 const e=Math.max(0,1-y*y)
 const radius=e**(p.round/2)*(1-p.waist*e*e)*(1+p.taper*y)
 const offset=p.phase+p.twist*(.54*y+.08*y**3)+p.twirl*y*y
 const cx=p.bow*Math.sin(PI*y)+p.skew*y
 const cy=p.ratio*y
 const depth=flute*(.58+.42*e)
 return (angle:number):Point=>{
   const a=angle-offset
   const c=cos(a*n)
   const soft=.5-.5*c
   const bevel=Math.sqrt(.017+soft)-.13
   const r=radius*(1+p.flair*sin(2*a+.41)*e)*(1-depth*2*(soft+(bevel-soft)*facet))
   return [cx+r*cos(angle),cy,r*sin(angle)]
 }
}
export function turn(x:number,y:number,angle:number){
 return [x*cos(angle)-y*sin(angle),x*sin(angle)+y*cos(angle)]
}
export function silhouette(p:Params,n:number,samples=112){
 const rows=[]
 let left=Infinity,right=-Infinity,bottom=Infinity,top=-Infinity
 for(let i=0;i<=n;i++){
   const y=-cos(PI*i/n),ring=radial(p,y)
   let lo=Infinity,hi=-Infinity
   for(let j=0;j<samples;j++){
    const [x,h]=ring(TAU*j/samples)
    lo=Math.min(lo,x);hi=Math.max(hi,x)
    const [u,v]=turn(x,h,p.tilt)
    left=Math.min(left,u);right=Math.max(right,u)
    bottom=Math.min(bottom,v);top=Math.max(top,v)
   }
   rows.push({lo,hi,y,h:p.ratio*y})
 }
 return {rows,midX:(left+right)/2,midY:(bottom+top)/2,scale:1.68/Math.max(right-left,top-bottom)}
}
