import {radial,silhouette,turn,type Params,type Point} from './SculptureDesign'
import {symbols} from './SculptureRoles'

const {sin,cos,PI}=Math
const rings=104,samples=200
const TAU=2*PI
const diff=(a:Point,b:Point):Point=>[a[0]-b[0],a[1]-b[1],a[2]-b[2]]
const unit=(a:Point):Point=>{
 const d=Math.hypot(...a)||1
 return [a[0]/d,a[1]/d,a[2]/d]
}
const cross=(a:Point,b:Point):Point=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]]

// Orthographic camera. All elevations are made of the same rings so updates morph
// vertex-for-vertex, including transitions between different numbers of folds.
const vertex=`
attribute vec3 v,n,a,b;
attribute vec2 uv,old;
uniform float morph;
uniform vec3 spin;
varying vec3 pos;
varying vec3 normal;
varying vec2 st;
vec3 turn(vec3 p){
 vec3 d=sin(spin),c=cos(spin);
 p.yz=mat2(c.x,d.x,-d.x,c.x)*p.yz;
 p.xz=mat2(c.y,d.y,-d.y,c.y)*p.xz;
 p.xy=mat2(c.z,d.z,-d.z,c.z)*p.xy;
 return p;
}
void main(){
 st=mix(old,uv,morph);
 pos=turn(mix(a,v,morph));
 normal=turn(mix(b,n,morph));
 gl_Position=vec4(pos.xy,-pos.z*.49,1.);
}`

// A broad, soft light source and a coloured fill. No shadow maps or specular
// highlights. Keep dark folds saturated, with a continuous colour ramp.
const fragment=`
precision highp float;
varying vec3 pos;
varying vec3 normal;
varying vec2 st;
uniform vec3 ink,body,sky,tip;
uniform float role;
vec3 pigment(float u){
 float f=clamp(u,0.,1.);
 vec3 a=mix(ink,body,smoothstep(.00,.37,f));
 vec3 b=mix(body,sky,smoothstep(.36,.74,f));
 vec3 c=mix(sky,tip,smoothstep(.73,1.,f));
 return mix(mix(a,b,smoothstep(.27,.46,f)),c,smoothstep(.62,.85,f));
}
void main(){
 vec3 N=normalize(normal+vec3(0.,0.,.0001));
 float up=dot(N,normalize(vec3(-.57,.82,.59)));
 float edge=1.-clamp(N.z,0.,1.);
 float depth=smoothstep(-.4,.84,pos.z);
 float ridge=st.x;
 float u=.48+.50*pos.y-.23*pos.x+.06*pos.z+.24*(ridge-.5);
 u=mix(u,.48+.37*pos.y-.13*pos.x+.46*(st.y-.5),role);
 float key=.5+.5*up;
 vec3 colour=pigment(u+.32*(key-.65));
 vec3 fill=mix(ink,body,.5+.3*depth);
 colour=mix(fill,colour,.70+.22*key+.08*depth);
 colour*=.68+.26*key+.115*depth;
 colour=mix(colour,mix(sky,tip,.45),.155*pow(edge,3.));
 float satin=pow(max(0.,dot(N,normalize(vec3(-.46,.60,.83)))),4.);
 float glow=.25*satin+.055*pow(edge,2.)+.065*ridge;
 colour=mix(colour,vec3(.96,1.,.98),glow);
 if(role>.5&&st.y<.14)colour=mix(ink,body,.08+.17*key);
 if(role>.5&&st.y>.95)colour=mix(colour,tip,.45+.25*key);
 gl_FragColor=vec4(colour,1.);
}`

function profile(p:Params){
 const count=rings
 const {midX,midY,scale}=silhouette(p,40,80)
 const vertices=new Float32Array((count+1)*samples*8)
 const triangles=new Uint16Array(count*samples*6)
 const points:Point[][]=[]
 for(let i=0;i<=count;i++){
  const y=-cos(PI*i/count),ring=radial(p,y)
  const row:Point[]=[]
  for(let j=0;j<samples;j++){
   const a=TAU*j/samples+p.twist*(.54*y+.08*y**3)+p.twirl*y*y
   const [x,h,z]=ring(a)
   const [u,v]=turn(x,h,p.tilt)
   row.push([(u-midX)*scale,(v-midY)*scale,z*scale])
  }
  points.push(row)
 }
 for(let i=0;i<=count;i++){
  const y=-cos(PI*i/count)
  const row=points[i]
  for(let j=0;j<samples;j++){
   const next=(j+1)%samples
   const dx=diff(row[next],row[(j+samples-1)%samples])
   const dy=diff(points[Math.min(count,i+1)][j],points[Math.max(0,i-1)][j])
   const normal=i===0||i===count?[-sin(p.tilt)*y,cos(p.tilt)*y,0]:unit(cross(dy,dx))
   const ridge=.5+.5*cos((TAU*j/samples-p.phase)*p.folds)
   const k=i*samples+j
   vertices.set([...row[j],...normal,ridge,0],k*8)
   if(i<count){
    const l=i*samples+next
    triangles.set([k,k+samples,l,l,k+samples,l+samples],6*k)
   }
  }
 }
 return {vertices,triangles}
}

function model(p:Params){
 const verts:number[]=[],triangles:number[]=[]
 function box(center:Point,half:Point,bevel:number,tilt:number,hue:number){
  const n=12
  function rotate(x:Point):Point{return [x[0]*cos(tilt)-x[1]*sin(tilt),x[1]*cos(tilt)+x[0]*sin(tilt),x[2]]}
  for(let k=0;k<3;k++)for(const side of [-1,1]){
   const first=verts.length/8, j=(k+1)%3,l=(k+2)%3
   for(let iy=0;iy<=n;iy++)for(let ix=0;ix<=n;ix++){
    const v:Point=[0,0,0]
    v[k]=side*half[k];v[j]=cos(PI*ix/n)*half[j];v[l]=cos(PI*iy/n)*half[l]
    const base=v.map((t,idx)=>Math.sign(t)*Math.min(Math.abs(t),half[idx]-bevel)) as Point
    const normal=unit(diff(v,base))
    const pt=rotate(base.map((t,idx)=>t+normal[idx]*bevel) as Point)
    verts.push(...pt.map((t,idx)=>center[idx]+t),...rotate(normal),.4,hue)
    if(ix<n&&iy<n){
     const idx=first+ix+iy*(n+1)
     triangles.push(idx,idx+1,idx+n+1,idx+1,idx+n+2,idx+n+1)
    }
   }
  }
 }
 for(const s of symbols(p.shape))box(s.center,s.half,s.bevel,s.tilt,s.hue)
 return {vertices:new Float32Array(verts),triangles:new Uint16Array(triangles)}
}

export const geometry=(p:Params)=>p.shape==='profile'?profile(p):model(p)

// Align the old rings to the new polar coordinates before interpolation. A
// circular reindexing per latitude keeps opposite-handed spirals from pinching
// or turning inside out when a student changes the strongest axis.
function aligned(old:Float32Array,from:Params,to:Params){
 if(from.twist===to.twist&&from.twirl===to.twirl)return old
 const out=new Float32Array(old.length)
 const stride=samples*8
 for(let i=0;i<=rings;i++){
   const y=-cos(PI*i/rings)
   const delta=(to.twist-from.twist)*(.54*y+.08*y**3)+(to.twirl-from.twirl)*y*y
   const offset=(samples+Math.round(delta*samples/TAU))%samples*8
   const start=i*stride
   out.set(old.subarray(start+offset,start+stride),start)
   out.set(old.subarray(start,start+offset),start+stride-offset)
 }
 return out
}
export function paint(canvas:HTMLCanvasElement,p:Params){
 const gl=canvas.getContext('webgl',{antialias:true,alpha:true,depth:true,powerPreference:'low-power'})
 if(!gl)return
 const program=gl.createProgram()
 if(!program)return
 for(const [type,src] of [[gl.VERTEX_SHADER,vertex],[gl.FRAGMENT_SHADER,fragment]] as const){
  const s=gl.createShader(type)
  if(!s)return
  gl.shaderSource(s,src)
  gl.compileShader(s)
  if(!gl.getShaderParameter(s,gl.COMPILE_STATUS)){gl.deleteShader(s);gl.deleteProgram(program);return}
  gl.attachShader(program,s)
  gl.deleteShader(s)
 }
 gl.linkProgram(program)
 if(!gl.getProgramParameter(program,gl.LINK_STATUS)){gl.deleteProgram(program);return}
 gl.useProgram(program)
 const current=gl.createBuffer(),previous=gl.createBuffer(),ibo=gl.createBuffer()
 const {vertices,triangles}=geometry(p)
 function upload(buffer:WebGLBuffer|null,points:Float32Array,names:string[]){
  if(!gl||!program)return
  gl.bindBuffer(gl.ARRAY_BUFFER,buffer)
  gl.bufferData(gl.ARRAY_BUFFER,points,gl.STATIC_DRAW)
  names.forEach((name,idx)=>{
   const a=gl.getAttribLocation(program,name)
   if(a<0)return
   gl.enableVertexAttribArray(a)
   gl.vertexAttribPointer(a,idx===2?2:3,gl.FLOAT,false,32,idx*12)
  })
 }
 upload(previous,vertices,['a','b','old'])
 upload(current,vertices,['v','n','uv'])
 gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,ibo)
 gl.bufferData(gl.ELEMENT_ARRAY_BUFFER,triangles,gl.STATIC_DRAW)
 const spin=gl.getUniformLocation(program,'spin'),morph=gl.getUniformLocation(program,'morph')
 const tint=['ink','body','sky','tip'].map(key=>gl.getUniformLocation(program,key))
 gl.uniform1f(gl.getUniformLocation(program,'role'),p.shape==='profile'?0:1)
 gl.enable(gl.DEPTH_TEST)
 let state=p,from=p.colors,points=vertices,transition=1
 return {
  render(t:number,x:number,y:number,target:Params,seconds:number){
   // Coalesce rapid profile updates while keeping the current surface continuous.
   if(target!==state&&transition===1){
    if(target.shape!==state.shape)return
    if(target.shape==='profile'){
      upload(previous,aligned(points,state,target),['a','b','old'])
      points=geometry(target).vertices
      upload(current,points,['v','n','uv'])
    }
    from=state.colors
    state=target
    transition=0
   }
   transition=Math.min(1,transition+seconds/.77)
   const u=transition*transition*(3-2*transition)
   gl.uniform1f(morph,u)
   tint.forEach((loc,i)=>gl.uniform3fv(loc,from[i].map((c,k)=>c+(state.colors[i][k]-c)*u)))
   const size=Math.max(1,Math.min(1040,Math.round(canvas.clientWidth*Math.max(1.25,devicePixelRatio))))
   if(size!==canvas.width||size!==canvas.height){canvas.width=size;canvas.height=size}
   gl.viewport(0,0,size,size)
   gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT)
   const hero=p.shape==='profile'
   gl.uniform3f(spin,(hero?-.075:-.14)-.073*y+.049*sin(.42*t),(hero?0:.28)+.078*x+.098*sin(.34*t),.046*sin(.29*t))
   gl.drawElements(gl.TRIANGLES,triangles.length,gl.UNSIGNED_SHORT,0)
  },
  dispose(){
   gl.useProgram(null)
   gl.deleteBuffer(current);gl.deleteBuffer(previous);gl.deleteBuffer(ibo);gl.deleteProgram(program)
  }
 }
}
