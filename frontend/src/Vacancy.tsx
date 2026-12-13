import {useEffect,useState} from 'react'
import {ArrowRight,ArrowUpRight,ChevronDown,MessagesSquare,ScanSearch} from 'lucide-react'
import type {Item,Journey,Track} from './api'
import {planRequest,sensitive} from './api'

type Offer=Pick<Item,'id'|'title'|'url'>&{reason?:string}
type Skill=Track['skills'][number]
type Row={skill:string,level:'required'|'optional'|'mentioned',quote:string,status:string,in_plan:boolean,material?:Offer}
type Review={title:string,roles:{id:string,name:string,overlap:string[]}[],requirements:Row[]}
type Props={track:Track,journey:Journey,offers:Offer[],discuss:(item:Offer,kind:'material'|'offer')=>void,focus:(s:Skill)=>void}
const labels={required:'Обязательно',optional:'Желательно',mentioned:'Указано в описании'}

export default function Vacancy({track:t,journey:j,offers,discuss,focus}:Props){
 const [text,write]=useState('')
 const [pick,select]=useState<string>()
 const [result,set]=useState<Review>()
 const [busy,work]=useState(false)
 const [error,warn]=useState('')
 const [expanded,expand]=useState(false)
 const done=j.done[t.id]??[]
 async function review(offer?:string){
   if(busy)return
   if(!offer&&sensitive(text)){warn('Убери контакты и личные данные из текста.');return}
   work(true);warn('');set(undefined)
   try{set(await planRequest<Review>('vacancy',j.plan,t.id,done,offer?{offer}:{text}))}
   catch(e){warn(e instanceof Error&&e.name==='Error'?e.message:'Сервис недоступен. Повтори попытку.')}
   finally{work(false)}
 }
 useEffect(()=>{if(pick)void review(pick)},[pick])
 const back=()=>{set(undefined);select(undefined);warn('')}
 const offer=offers.find(x=>x.id===pick)
 return <section className="jobReview">
   {result||pick?<button className="gText" disabled={busy} onClick={back}>К списку вакансий</button>:<>
     <button className="actionTile" data-testid="vacancy-paste" onClick={()=>{expand(!expanded);warn('')}} aria-expanded={expanded}>
      <ScanSearch size={20}/><span>Разобрать свою вакансию<small>Сравнить требования с картой</small></span><ChevronDown size={17}/>
     </button>
     {expanded&&<form onSubmit={e=>{e.preventDefault();void review()}}>
       <textarea maxLength={4400} rows={5} aria-label="Требования вакансии" value={text} onChange={e=>{write(e.target.value);warn('')}}
         placeholder="Вставь задачи и требования без контактов и ссылок" required/>
       <small>Проверим по словарю навыков на сервере. Текст не сохраняется и не передаётся в GigaChat.</small>
       <button className="gPrimary" disabled={busy||!text.trim()}>Сравнить с картой</button>
     </form>}
     {!expanded&&offers.map(x=><div key={x.id} className="jobListing">
       <button className="actionTile" disabled={busy} onClick={()=>select(x.id)}><span>{x.title}<small>{x.reason}</small></span><ArrowRight size={17}/></button>
       <a target="_blank" rel="noopener noreferrer" href={x.url} title="Открыть у работодателя" aria-label={'Открыть «'+x.title+'»'}><ArrowUpRight size={18}/></a>
     </div>)}
     {!expanded&&!offers.length&&<p>{t.paused?'Подборка на паузе.':'Сейчас нет открытых вакансий по твоему направлению. Можешь проверить свою.'}</p>}
   </>}
   {busy&&<p role="status">Сверяю требования…</p>}
   {error&&<p className="error" role="alert">{error}</p>}
   {result&&<div data-testid="vacancy-review">
     <h3>{result.title}</h3>
     {offer&&<div className="workActions">
       <a className="gText" href={offer.url} target="_blank" rel="noopener noreferrer">К объявлению <ArrowUpRight size={16}/></a>
       <button className="softAction" onClick={()=>discuss(offer,'offer')}><MessagesSquare size={16}/>Обсудить</button>
     </div>}
     {result.requirements.length?<><div className="jobRoles">{result.roles.map(r=><div key={r.id}><strong>{r.name}</strong>
       <small>{r.overlap.join(' · ')||'Прямых совпадений нет'}</small></div>)}</div>
       {result.requirements.map(x=>{
         const skill=t.skills.find(s=>s.name===x.skill)
         const step=t.steps.find(s=>s.skill===x.skill)
         const first=t.steps.find(s=>!done.includes(s.id))
         return <article className="jobRequirement" key={x.skill}>
           <small>{labels[x.level]}</small>
           <strong>{x.skill} · {x.status}</strong>
           <p>«{x.quote}»</p>
           {x.material?<a className="gText" target="_blank" rel="noopener noreferrer" href={x.material.url}>
             {x.material.title} <ArrowUpRight size={15}/></a>:<small>В каталоге пока нет материала</small>}
           {skill&&step&&!done.includes(step.id)&&step!==first&&<button className="softAction" onClick={()=>focus(skill)}>Начать с этого шага</button>}
           {step===first&&step&&<small>Твой следующий шаг</small>}
           {!step&&x.material&&<button className="softAction" onClick={()=>discuss(x.material!,'material')}>Обсудить материал</button>}
         </article>
       })}
       <small>Видны только навыки из каталога. Отсутствие данных об опыте не означает, что навыка нет.</small>
      </>:<p>Знакомых навыков в описании не нашлось. Проверь формулировку или обсуди задачи с наставником.</p>}
   </div>}
 </section>
}
