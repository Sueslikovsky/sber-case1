import {useEffect,useState} from 'react'
import {ArrowRight,Check,ChevronRight,HelpCircle,Scale} from 'lucide-react'
import {Sheet} from './GalleryUI'
import {planRequest,type Journey,type Plan,type Track} from './api'

type Skill=Track['skills'][number]
type Change={plan:Plan,reason:string,track_id:string}
export type Estimate='example'|'beginner'|'unknown'
type Level=Estimate|'focus'
type Edit={journey:Journey,track:Track,skill:Skill,close:()=>void,apply:(plan:Plan)=>void,focus?:boolean,initial?:Estimate}
const choices=[['example','Пробовал в проекте или на учёбе'],['beginner','Хочу начать с нуля'],['unknown','Пока сложно ответить']] as const

export function gap(t:Track){
 return t.skills.find(x=>x.status==='Проверить'&&!x.selfReport)??t.skills.find(x=>x.status==='Развить'&&!x.selfReport)
}
export function GapButton({track:t,open}:{track:Track,open:(s:Skill)=>void}){
 const skill=gap(t)
 return skill?<button type="button" className="clarifyBtn" data-testid="clarify-gap" onClick={()=>open(skill)}>
  <HelpCircle size={16}/>Уточнить опыт · {skill.name}<ChevronRight size={16}/>
 </button>:null
}
export function Clarification({journey:j,track:t,skill,close,apply,focus,initial}:Edit){
 const [level,setLevel]=useState<Level|undefined>(focus?'focus':undefined)
 const [proposal,set]=useState<Change>()
 const [error,warn]=useState('')
 const [busy,working]=useState(false)
 const done=j.done[t.id]??[]
 async function preview(next:Level){
   if(busy)return
   working(true);setLevel(next);set(undefined);warn('')
   try{set(await planRequest<Change>('clarify',j.plan,t.id,done,{skill:skill.name,level:next}))}
   catch(e){warn(e instanceof Error&&e.name==='Error'?e.message:'Связь прервалась. Попробуй ещё раз.')}
   finally{working(false)}
 }
 useEffect(()=>{if(focus||initial)void preview(focus?'focus':initial!)},[])
 const updated=proposal?.plan.tracks.find(x=>x.id===t.id)
 const skillAfter=updated?.skills.find(s=>s.name===skill.name)
 const first=(a:Track)=>a.steps.find(s=>!done.includes(s.id))?.skill??'Все шаги выполнены'
 return <Sheet title={focus?'Приоритет шага':'Уточнить опыт'} close={close}>
  <div className="quickProof">
   <small>{t.school_area||t.title}</small>
   <h3>{focus?'Начать с темы «'+skill.name+'»?':'Что у тебя с навыком «'+skill.name+'»?'}</h3>
   {!focus&&choices.map(([id,text])=><button type="button" className="actionTile" key={id}
     data-testid={'level-'+id} disabled={busy} aria-pressed={id===level} onClick={()=>preview(id)}>
     {text}{id===level?<Check size={18}/>:<ChevronRight size={17}/>}
   </button>)}
   {busy&&<p role="status">Сверяю с картой…</p>}
   {error&&<p className="error" role="alert">{error}</p>}
   {proposal&&updated&&<div role="status" data-testid="clarify-preview">
     <div className="proofPreview">
       <div><small>{focus?'Сейчас начнёшь с':'Сейчас'}</small><strong>{focus?first(t):skill.status}</strong></div>
       <ArrowRight size={18}/>
       <div><small>{focus?'Новый первый шаг':'После правки'}</small><strong>{focus?first(updated):skillAfter?.status}</strong></div>
     </div>
     <p>{proposal.reason}</p>
   </div>}
   <div className="gEditActions">
    <button className="gPrimary" disabled={!proposal||busy} data-testid="confirm-clarify" onClick={()=>{if(proposal){apply(proposal.plan);close()}}}>Применить к карте</button>
    <button className="gText" onClick={close}>Отмена</button>
   </div>
  </div>
 </Sheet>
}

export function CompareRoles({journey:j,choose}:{journey:Journey,choose:(t:Track)=>void}){
 const [open,show]=useState(false)
 const tracks=j.plan.tracks
 if(tracks.length<2)return null
 const skills=Array.from(new Set(tracks.flatMap(t=>t.skills.map(s=>s.name))))
 const shared=skills.filter(name=>tracks.every(t=>t.skills.some(s=>s.name===name)))
 const name=(t:Track)=>t.school_area&&tracks[0].school_area!==tracks[1].school_area?t.school_area:t.title
 return <>
  <button type="button" className="softAction compareBtn" data-testid="compare-roles" onClick={()=>show(true)}><Scale size={17}/>Сравнить по навыкам</button>
  {open&&<Sheet title="Сравнить направления" close={()=>show(false)} wide>
   <table className="roleCompare">
    <thead><tr><th>Направление</th>{tracks.map(t=><th key={t.id} scope="col">{name(t)}</th>)}</tr></thead>
    <tbody>
     <tr><th scope="row">Что попробуешь</th>{tracks.map(t=><td key={t.id}>{t.next}</td>)}</tr>
     {[...shared,...skills.filter(s=>!shared.includes(s))].map(s=><tr key={s} className={shared.includes(s)?'sharedSkill':''}>
      <th scope="row">{s}{shared.includes(s)&&<small>Обе роли</small>}</th>
      {tracks.map(t=>{
        const skill=t.skills.find(x=>x.name===s)
        const step=t.steps.find(x=>x.skill===s)
        return <td key={t.id}>{skill?(skill.status==='Проверить'?'Нет данных':skill.status):'—'}
         {step&&<small>{j.done[t.id]?.includes(step.id)?'✓ ':''}{step.title}</small>}
        </td>
      })}
     </tr>)}
     <tr><th scope="row">Практика</th>{tracks.map(t=><td key={t.id}>{j.played[t.id]?.length?'Решено верно '+j.played[t.id].filter((v,i)=>t.scene[i].choices[v]?.correct).length+' из '+j.played[t.id].length:'Ещё не пробовал'}</td>)}</tr>
     <tr><th scope="row">Выбор</th>{tracks.map(t=><td key={t.id}><button className="gText" onClick={()=>{show(false);choose(t)}}>Выбрать<ArrowRight size={15}/></button></td>)}</tr>
    </tbody>
   </table>
   <p>Прочерк означает, что навык не входит в первые шаги этого направления.</p>
  </Sheet>}
 </>
}
