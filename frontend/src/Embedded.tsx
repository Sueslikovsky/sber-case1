import {useEffect,useRef,useState} from 'react'
import App from './App'
import type {Profile} from './api'

function safeProfile(value:unknown):Partial<Profile>{
 if(!value||typeof value!=='object')return {}
 const obj=value as Record<string,unknown>
 const text=(v:unknown,n:number)=>typeof v==='string'?v.trim().slice(0,n):''
 const score=(v:unknown,max:number)=>typeof v==='number'&&v>=0&&v<=max?v:undefined
 return {area:text(obj.area,90),year:text(obj.year,20),project:text(obj.project,700),minor:typeof obj.minor==='boolean'?obj.minor:undefined,
    results:{logic:score(obj.logic,10),numeric:score(obj.numeric,12)}}
}

export default function Embedded(){
 const [seed,load]=useState<Partial<Profile>>()
 const parent=useRef('')
 useEffect(()=>{
   if(window.parent===window){load({});return}
   const origin=new URLSearchParams(location.search).get('origin')??''
   try{if(new URL(origin).origin!==origin||!/^https?:/.test(origin))return}catch{return}
   parent.current=origin
   const message=(e:MessageEvent)=>{
     if(e.source!==window.parent||e.origin!==origin||e.data?.type!=='pulse:init')return
     load(safeProfile(e.data.profile))
     window.removeEventListener('message',message)
   }
   window.addEventListener('message',message)
   window.parent.postMessage({type:'pulse:ready',version:1},origin)
   return ()=>window.removeEventListener('message',message)
 },[])
 if(!seed)return <section className="conversation"><h2>Подключаем помощника…</h2><button className="link" onClick={()=>load({})}>Начать без данных профиля</button></section>
 return <App embedded seed={seed} notify={track=>{
    if(parent.current)window.parent.postMessage({type:'pulse:chosen',version:1,roleId:track.id,title:track.title,materialIds:track.steps.map(s=>s.id)},parent.current)
 }}/>
}
