import {useEffect,useState} from 'react'
import {ArrowLeft,ArrowRight,Check,ChevronDown,History,LogOut,RotateCcw,ShieldCheck,Type} from 'lucide-react'
import {Access,Logo,Sheet,useAccess} from './GalleryUI'
import Sculpture from './Sculpture'
import {useAction} from './Cabinet'
import './Method.css'

type Rule={first:string,note:string,archived:boolean}
type Policy={instruction:string,version:number,paths:Record<string,Rule>,when:string,author:string}
type Position={id:string,title:string,skills:string[],jobs:number,courses:number,events:number,gaps:string[]}
type Data={current:Policy,history:Policy[],roles:Position[]}
type Snap={steps:string[],note:string,archived:boolean}
type CheckResult={issues:{where:string,why:string,fragment:string}[],examples:{label:string,before:Snap,after:Snap}[]}
const tabs=['Правила','Покрытие каталога','История'] as const
const labels=(s:Snap)=>s.archived?'В архиве':s.steps.join(' → ')
const base:Policy={instruction:'',version:0,paths:{},when:'',author:'Базовый каталог'}
const version=(p:Policy)=>p.version?'Версия '+p.version:'Исходные настройки'

async function api<T>(key:string,path='',body?:unknown):Promise<T>{
 const res=await fetch('/api/v1/method'+path,{method:body?'POST':'GET',headers:{Authorization:'Bearer '+key,'Content-Type':'application/json'},
   body:body?JSON.stringify(body):undefined,signal:AbortSignal.timeout(14000),cache:'no-store',redirect:'error'})
 const answer=await res.json().catch(()=>({}))
 if(!res.ok)throw Error(answer.detail||'Не удалось выполнить запрос.')
 return answer
}
export default function Method(){
 const [token,store]=useState('')
 const [settings,show]=useState(false)
 const {access,toggle}=useAccess()
 const [data,set]=useState<Data>()
 const [section,go]=useState<typeof tabs[number]>('Правила')
 const [draft,edit]=useState(base)
 const [role,pick]=useState('3')
 const [report,check]=useState<CheckResult>()
 const {run,info,warn,busy,feedback}=useAction()
 const [missing,filter]=useState('jobs' as 'jobs'|'courses'|'events'|'gaps'|'all')
 useEffect(()=>{document.title='Пульс · Методика подбора'},[])
 function load(){
   run(async()=>{const r=await api<Data>(token.trim());set(r);edit(r.current);check(undefined)})
 }
 function change(next:Policy){
   edit(next);check(undefined);warn('');info('')
 }
 function choose(id:string){pick(id);go('Правила');check(undefined);info('');warn('')}
 function exit(){store('');set(undefined);go('Правила');change(base);pick('3')}
 const path=draft.paths[role]??{first:'',note:'',archived:false}
 const update=(patch:Partial<Rule>)=>change({...draft,paths:{...draft.paths,[role]:{...path,...patch}}})
 const current=data?.roles.find(r=>r.id===role)
 const payload={instruction:draft.instruction,version:draft.version,paths:draft.paths,role}
 function publish(){
   run(async()=>{
    const r=await api<Policy>(token.trim(),'/publish',payload)
    if(data)set({...data,current:r,history:[r,...data.history].slice(0,20)})
    change(r);info('Опубликована версия '+r.version+'. Она применяется к новым картам.')
   })
 }
 const filtered=data?.roles.filter(r=>missing==='all'||(missing==='gaps'?r.gaps.length>0:r[missing]===0))??[]
 return <main className="cbScope cbHR method" aria-busy={busy}>
  {settings&&<Sheet title="Доступность" close={()=>show(false)}><Access access={access} toggle={toggle}/></Sheet>}
  <header className="hrTop">
   <a className="hrLogo" href="/" aria-label="На главную Пульса"><Logo/></a>
   {data&&<div className="cbTabs" role="group" aria-label="Разделы методиста">{tabs.map(t=><button key={t} type="button" aria-pressed={section===t} disabled={busy} onClick={()=>go(t)}>{t}</button>)}</div>}
   <div className="cbLine">
    <button className="hrStar" aria-label="Доступность" title="Доступность" onClick={()=>show(true)}><Type size={20}/></button>
    {data?<button className="cbLink" disabled={busy} onClick={exit}><LogOut size={16}/>Выйти</button>:<a className="cbLink" href="/hr"><ArrowLeft size={16}/>Для HR</a>}
   </div>
  </header>
  {!data?<div className="hrGate">
   <div className="hrArt"><Sculpture role="Системный аналитик" progress={.94} still={access.still||access.contrast}/></div>
   <form className="cbGroup" onSubmit={e=>{e.preventDefault();load()}}>
    <small>Кабинет методиста</small><h1>Методика подбора</h1>
    <p>Проверьте правила на учебных профилях перед публикацией.</p>
    <label>Ключ методиста<input type="password" autoComplete="off" disabled={busy} value={token} placeholder="Введите отдельный ключ" onChange={e=>store(e.target.value)}/></label>
    {feedback}<button className="cbAction" disabled={busy||!token.trim()}>Войти<ArrowRight size={17}/></button>
   </form>
  </div>:<section className="methodPage">
    <div className="methodHead"><h1>{section==='Правила'?'Методика подбора':section}</h1>
     <small>{version(data.current)} · {data.roles.length} направлений</small></div>
    {feedback}
    {section==='Правила'&&<div className="methodColumns">
      <fieldset className="methodBlock" disabled={busy}>
        <h2>Правила для ассистента</h2>
        <label>Рекомендации к ответам ИИ<textarea value={draft.instruction} rows={3} maxLength={460} placeholder="Приводи один пример из студенческого проекта" onChange={e=>change({...draft,instruction:e.target.value})}/></label>
        <small>Общая подсказка для модели. Факты каталога и результаты практики имеют приоритет.</small>
        <label>Профессия<select data-testid="method-role" value={role} onChange={e=>choose(e.target.value)}>
          {data.roles.map(r=><option key={r.id} value={r.id}>{r.title}{draft.paths[r.id]?.archived?' · архив':''}</option>)}
        </select></label>
        <label>С чего начать<select data-testid="method-first" value={path.first} onChange={e=>update({first:e.target.value})}>
          <option value="">По ответам студента</option>{current?.skills.map(s=><option key={s}>{s}</option>)}
        </select></label>
        <label>Совет на карте<textarea data-testid="method-note" rows={2} value={path.note} maxLength={240} placeholder="Например, сохрани доработанную диаграмму для портфолио" onChange={e=>update({note:e.target.value})}/></label>
        <label className="cbConsent"><input type="checkbox" checked={path.archived} onChange={e=>update({archived:e.target.checked})}/>Убрать профессию из новых рекомендаций</label>
        <div className="workActions">
          <button type="button" className="cbAction" data-testid="method-check" onClick={()=>run(async()=>check(await api<CheckResult>(token.trim(),'/check',payload)))}><ShieldCheck size={18}/>Проверить изменения</button>
          <button className="cbLink" onClick={()=>change(data.current)}>Сбросить правки</button>
        </div>
      </fieldset>
      <section className="methodBlock" aria-live="polite">
       <h2>{current?.title}</h2>
       {data.current.instruction&&<details className="cbFold"><summary>Действующая инструкция<ChevronDown size={16}/></summary><p>{data.current.instruction}</p></details>}
       {!report?<><p>Проверка покажет порядок шагов до и после изменения для трёх учебных профилей.</p>
          <small>Проверяем справочник и типовые противоречия по правилам. Реальные ответы студентов не используются.</small></>:
        report.issues.length?<><h3>Требуется правка</h3>{report.issues.map((x,i)=><div className="methodIssue" key={i}><strong>{x.where} · «{x.fragment}»</strong><p>{x.why}</p></div>)}</>:
        <><h3><Check/>Противоречий по правилам не найдено</h3>
         {report.examples.map(x=><section className="cbBlock" key={x.label}><strong>{x.label}</strong><small>Сейчас · {labels(x.before)}</small><p>После · {labels(x.after)}</p>
           {x.after.note!==x.before.note&&<small>Совет · {x.after.note||'убран'}</small>}
         </section>)}
         <small>Моделируем порядок шагов без обращения к ИИ. Существующие карты сохранят свою версию.</small>
         <button className="cbAction" disabled={busy} data-testid="method-publish" onClick={publish}>Опубликовать версию {draft.version+1}</button></>}
       {busy&&<small role="status">Проверяю…</small>}
      </section>
    </div>}
    {section==='История'&&<section className="methodBlock">
      <h2><History size={22}/>Последние версии</h2>
      {[...data.history,base].map(p=><article className="cbBlock" key={p.version}>
       <div className="cbLine"><strong>{version(p)}</strong><small>{p.author}{p.when?' · '+new Date(p.when).toLocaleString('ru-RU'):''}</small></div>
       {p.instruction&&<p>{p.instruction}</p>}
       {!!Object.keys(p.paths).length&&<details className="cbFold"><summary>Настроено профессий · {Object.keys(p.paths).length}<ChevronDown size={16}/></summary>
        {Object.entries(p.paths).map(([id,path])=><p key={id}>{data.roles.find(r=>r.id===id)?.title} · {path.archived?'Архив':path.first||'По профилю'} {path.note}</p>)}
       </details>}
       {p.version<data.current.version&&<button className="cbLink" onClick={()=>{go('Правила');change({...p,version:data.current.version});info('Версия загружена в черновик. Проверьте её перед публикацией.')}}><RotateCcw size={15}/>Вернуть в черновик</button>}
      </article>)}
    </section>}
    {section==='Покрытие каталога'&&<section className="methodBlock">
      <div className="cbLine"><label>Показать направления<select value={missing} onChange={e=>filter(e.target.value as typeof missing)}>
       <option value="jobs">Без вакансий и стажировок</option><option value="courses">Без курсов</option><option value="events">Без событий</option>
       <option value="gaps">Без материала по навыку</option><option value="all">Все направления</option>
      </select></label><strong>{filtered.length} из {data.roles.length}</strong></div>
      <small>Учитываем действующие записи с совпадением по роли или навыку. Общие объявления без привязки сюда не входят.</small>
      {filtered.map(r=><button className="coverageRow" key={r.id} onClick={()=>choose(r.id)}>
       <span>{r.title}<small>{r.gaps.join(' · ')||r.skills.join(' · ')}</small></span><small>Вакансии {r.jobs} · Курсы {r.courses} · События {r.events}</small><ArrowRight size={18}/></button>)}
    </section>}
  </section>}
 </main>
}
