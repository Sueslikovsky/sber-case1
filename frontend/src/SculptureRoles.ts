import type {Shape,Point} from './SculptureDesign'

export type Part={center:Point,half:Point,bevel:number,tilt:number,hue:number}
// Centred rounded solids in a two-unit coordinate system. The SVG uses the same
// parts in painter's order, with all foreground marks attached to their faces.
export function symbols(shape:Shape){
 const pieces:Part[]=[]
 function slab(x:number,y:number,w:number,h:number,hue=.5,z=0,depth=.26,round=.08,tilt=0){
  pieces.push({center:[x,y,z],half:[w/2,h/2,depth/2],hue,bevel:Math.min(round,w*.49,h*.49,depth*.49),tilt})
 }
 function rod(x:number,y:number,u:number,v:number,r:number,hue:number,z=0){
  slab((x+u)/2,(y+v)/2,Math.hypot(u-x,v-y)+r,r,hue,z,r,r,Math.atan2(v-y,u-x))
 }
 function dot(x:number,y:number,size:number,hue:number,z=0){
  slab(x,y,size,size,hue,z,size,size)
 }
 switch(shape){
  case 'data':
   for(const [i,h] of [.55,.91,.73,1.31].entries())slab((i-1.5)*.417,h/2-.65,.32,h,[.42,.62,.27,.87][i],0,.4,.065)
   break
  case 'tech':
   for(const side of [-1,1]){
    rod(side*.43,.36,side*.78,0,.165,.67)
    rod(side*.43,-.36,side*.78,0,.165,.67)
   }
   rod(-.17,-.55,.17,.55,.16,1,.04)
   break
  case 'robot':
   slab(0,.44,.07,.45,.48)
   dot(0,.72,.21,.97)
   slab(0,.11,1.24,.8,.67,0,.55,.19)
   for(const sign of [-1,1]){
    slab(sign*.7,.09,.19,.36,.25,0,.28)
    slab(sign*.24,.14,.15,.25,.07,.295,.088)
   }
   slab(0,-.08,.27,.054,.1,.288,.047)
   slab(0,-.56,.86,.37,.31,0,.4,.16)
   break
  case 'finance':
   for(let i=0;i<5;i++)slab(-.2,.35-i*.205,1.0,.172,.78-i*.04,0,.49,.075)
   slab(.43,-.19,.78,.78,.97,.37,.52,.256)
   // The two strokes and the bowl of a rouble sign.
   slab(.36,-.19,.068,.40,.07,.635,.055)
   slab(.443,-.02,.191,.062,.07,.635,.055)
   slab(.537,-.104,.068,.204,.07,.635,.055)
   slab(.42,-.19,.29,.059,.07,.635,.055)
   slab(.407,-.304,.262,.048,.07,.635,.055)
   break
  case 'people':
   for(const side of [-1,1]){
    const x=side*.34,y=-side*.11
    slab(x,y-.2,.82,.59,side<0?.93:.36,-side*.22,.34,.16)
    dot(x,y+.43,.54,side<0?.97:.48,-side*.22)
   }
   break
  case 'guard':
   // Lock with a three-piece shackle and a raised keyhole.
   for(const side of [-1,1])slab(side*.385,.35,.17,.6,.87,0,.21)
   slab(0,.61,.94,.18,.88,0,.21)
   slab(0,-.21,1.37,1.02,.52,0,.52,.16)
   dot(0,-.10,.24,.0,.25)
   slab(0,-.28,.116,.34,.0,.29,.12)
   break
  case 'mobile':
   slab(0,0,.93,1.59,.66,0,.28,.13)
   slab(0,.055,.78,1.29,.21,.151,.078)
   slab(0,.66,.29,.067,.88,.18,.05)
   slab(0,-.68,.22,.047,.92,.16,.05)
   for(let i=0;i<4;i++)slab(i%2?.17:-.17,.33-.315*Math.floor(i/2),.255,.24,[1,.7,.56,.98][i],.199,.055)
   break
  case 'law':
   slab(0,-.65,.91,.16,.48)
   rod(0,-.57,0,.64,.115,.86)
   rod(-.62,.39,.62,.39,.10,.95)
   dot(0,.65,.196,.48)
   for(const s of [-1,1]){
    const a=s*.55
    for(const t of [-1,1])rod(a,.38,a+t*.226,-.156,.04,.65)
    slab(a,-.2,.58,.19,.51,0,.34)
   }
   break
  case 'server':
   for(const i of [-1,0,1]){
    const y=i*.47
    slab(0,y,1.46,.403,.5+i*.11,0,.7,.094)
    dot(-.53,y,.13,.98,.35)
    slab(.27,y,.58,.072,.15,.353,.059)
   }
   break
  case 'testing':
   slab(0,-.03,1.14,1.45,.32,0,.24,.11)
   slab(0,.66,.54,.27,.97,.113,.13)
   for(const i of [0,1,2]){
    const y=.32-.35*i
    rod(-.393,y,-.294,y-.079,.06,1,.15)
    rod(-.294,y-.079,-.181,y+.085,.06,1,.15)
    slab(.152,y,.48,.071,.86,.145,.06)
   }
   break
  case 'art':
   // Coloured pencils.
   for(let i=-2;i<=2;i++){
    const a=-i*.29,x=Math.sin(-a),y=Math.cos(a)
    slab(x*.63,y*.63-.24,.19,.89,.48+.21*i,i*.05,.22,.048,a)
    slab(x*.98,y*.98-.24,.213,.143,.94,i*.05,.232,.033,a)
   }
   slab(0,-.4,.98,.78,.2,.29,.52,.155)
   break
 }
 return pieces.sort((a,b)=>a.center[2]-b.center[2])
}
