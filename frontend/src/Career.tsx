import {demoStudent} from './demoStudent'
import {lazy,Suspense,useState,useEffect,useRef,type ReactNode} from 'react'
import {ArrowLeft,ArrowRight,ArrowUpRight,Check,ChevronDown,ChevronRight,Download,Play,X,PenLine,CalendarDays,ChartNoAxesColumn,CheckCheck,BookOpen} from 'lucide-react'
import {download,exportFile,planRequest,sensitive} from './api'
import type {Track,Journey,FileKind,Axis,Item,Plan} from './api'
import Mentor,{type MentorHandle} from './Mentor'
import {Clarification,CompareRoles,GapButton,type Estimate} from './Insight'
import Admission from './Admission'
import {recordMap} from './sessionMetrics'
import {MessagesSquare} from 'lucide-react'
const Rehearsal=lazy(()=>import('./Rehearsal'))
const CareerLife=lazy(()=>import('./CareerLife'))
import TelegramLink from './TelegramLink'
import {ConfirmCourse,useProgress} from './Progress'
import CalendarActions from './CalendarActions'
import SkillLab from './SkillLab'
import Voice from './Voice'
import {Sheet,AxisList,Confirm} from './GalleryUI'
import Sculpture from './Sculpture'

type Props={embedded?:boolean,nav:HTMLDivElement|null,journey:Journey,save:(v:Journey)=>void,edit:()=>void,reset:()=>void,onChoice?:(role:string)=>void,notify?:(r:Track)=>void,refresh:()=>void,restored?:boolean,still:boolean,onPlaying:(v:boolean)=>void,settings:ReactNode}
type Adjustment={proposal:{plan:Plan,track_id:string,reason:string},reason:string}
const CalendarView=lazy(()=>import('./CalendarView'))
const noStepsDone:string[]=[]
const score=(track:Track,answers:number[])=>answers.filter((index,i)=>track.scene[i]?.choices[index]?.correct).length
const roleTitle=(r:Track)=>r.school_area||r.title
const engines={qwen:'Qwen3 на устройстве',gigachat:'GigaChat',local:'Подбор по каталогу'}
function afterChange(j:Journey,plan:Plan,selected?:string){
 const next:Journey={plan,admission:j.admission,legacyVisual:j.legacyVisual,done:{},played:{},history:{},selected}
 for(const t of plan.tracks){
  next.done[t.id]=(j.done[t.id]??[]).filter(key=>t.steps.some(step=>step.id===key))
  const previous=j.plan.tracks.find(x=>x.id===t.id)
  if(previous&&JSON.stringify(previous.scene)===JSON.stringify(t.scene)){
   next.played[t.id]=j.played[t.id]??[]
   if(next.history&&j.history?.[t.id])next.history[t.id]=j.history[t.id]
  }
 }
 return next
}
export function Tuning({journey:j,save,track,close,still,initialAxis,inline=false}:{inline?:boolean,journey:Journey,save:(v:Journey)=>void,track:Track,close:()=>void,still:boolean,initialAxis?:Axis}){
 const [axis,pick]=useState(initialAxis)
 const [text,write]=useState('')
 const [busy,work]=useState(false)
 const [dictating,mic]=useState(false)
 const [change,preview]=useState<Adjustment>()
 const mounted=useRef(false)
 useEffect(()=>{mounted.current=true;return ()=>{mounted.current=false}},[])
 const [error,warn]=useState('')
 const before=j.plan.portrait?.axes||[]
 const axes=change?.proposal.plan.portrait?.axes??before
 async function request(mode:'confirm'|'dismiss'|'text'='text'){
  if(busy||dictating||(mode==='text'?!text.trim():!axis))return
  if(mode==='text'&&sensitive(text)){warn('Убери личные сведения. Достаточно интересов или опыта.');return}
  work(true);warn('')
  try{
   const result=await planRequest<Adjustment>('adjust',j.plan,track.id,j.done[track.id]||[],mode==='text'?{correction:text.trim()}:{[mode]:axis!.id})
   if(!mounted.current)return
   if(mode==='confirm'){
     save(afterChange(j,result.proposal.plan,j.selected?result.proposal.track_id:undefined))
     close()
   }else preview(result)
  }catch(e){warn(e instanceof Error&&e.name==='Error'?e.message:'Связь прервалась. Попробуй ещё раз.')}
  finally{work(false)}
 }
 const body=<>
   {change&&<div className="gTuneArt"><Sculpture axes={axes} seed={j.plan.portrait?.artSeed??j.legacyVisual} small still={still}/></div>}
   {change?<div className="gProposal" data-testid="profile-proposal">
     <p role="status">{change.reason||change.proposal.reason}</p>
     {change.proposal.plan.tracks.map((t,i)=><div className="gSuggestion" key={t.id}>
       <small>{i?'Ещё одно направление':'Первое направление'}</small><strong>{roleTitle(t)}</strong>
       <p>{t.steps[0]?.description||t.next}</p>
     </div>)}
     <div className="gEditActions"><Confirm onClick={()=>{
       save(afterChange(j,change.proposal.plan,j.selected?change.proposal.track_id:undefined));close()
     }}>Применить изменения</Confirm><button className="gText" onClick={()=>preview(undefined)}>Исправить</button><button className="gText" onClick={close}>Отмена</button></div>
   </div>:<>
    {inline&&<h2>Уточнить профиль</h2>}
    <div className="gTags" role="group" aria-label="Интересы">{before.map(a=><button type="button" data-testid={'axis-'+a.id} aria-pressed={a.id===axis?.id} key={a.id} disabled={busy||dictating} onClick={()=>{pick(a.id===axis?.id?undefined:a);warn('')}}>{a.label}</button>)}</div>
    {axis&&<div className="gTuneAxis">
      <p>{text.trim()?'Чтобы подтвердить только тему, очисти текст правки.':axis.evidence}</p>
      <div className="gEditActions">
        <button className="gPrimary" disabled={busy||dictating||!!text.trim()} data-testid="confirm-axis" onClick={()=>request('confirm')}><Check size={17}/>Подтвердить</button>
        <button className="gText" disabled={busy||dictating||!!text.trim()} data-testid="dismiss-axis" onClick={()=>request('dismiss')}>Это не про меня</button>
      </div>
    </div>}
    <form className="gEdit" onSubmit={e=>{e.preventDefault();request()}}>
      <label className="field">{inline?'Что не совпало?':'Или уточни своими словами'}<textarea rows={2} disabled={busy} value={text} data-testid="correction" maxLength={700} placeholder="Например, люблю анализировать статистику" onChange={e=>{write(e.target.value);warn('')}}/></label>
      <div className="gEditActions"><button type="submit" className="gPrimary" data-testid="preview-change" disabled={busy||dictating||!text.trim()}>{busy?'Проверяю…':'Показать изменения'}</button>
      <Voice onActive={mic} disabled={busy} onText={x=>write(v=>(v+' '+x).trim().slice(0,700))}/></div>
    </form>
    {error&&<p role="alert">{error}</p>}
   </>}
 </>
 return inline?<div className="gInlineTune">{body}</div>:<Sheet title={change?'Что изменится':'Уточнить профиль'} close={close} wide>{body}</Sheet>
}
function SpokenChoice({plan,track,position,done,commit}:{plan:Plan,track:Track,position:number,done:string[],commit:(idx:number)=>void}){
 const panel=useRef<HTMLDivElement>(null)
 const [active,expand]=useState(false)
 const [text,write]=useState('')
 const [busy,work]=useState(false)
 const [dictating,mic]=useState(false)
 const [result,set]=useState<{choice:number|null,reason:string}>()
 useEffect(()=>{
   if(active&&!busy)panel.current?.scrollIntoView({block:'nearest',behavior:'instant'})
 },[active,result,busy])
 function edit(value:string){write(value.slice(0,700));set(undefined)}
 async function check(){
    if(!text.trim()||dictating||busy)return
    if(sensitive(text)){set({choice:null,reason:'Убери личные сведения из решения.'});return}
    work(true)
    try{
       set(await planRequest<{choice:number|null,reason:string}>('interpret',plan,track.id,done,{position,message:text.trim()}))
    }catch{set({choice:null,reason:'Не получилось сопоставить ответ. Выбери вариант выше.'})}
    finally{work(false)}
 }
 return <div className="gSpoken" ref={panel}>
   <button className="gText" data-testid="own-answer" aria-expanded={active} onClick={()=>expand(!active)}><PenLine size={16}/>Своими словами <ChevronDown size={16}/></button>
   {active&&<form className="gComposer" onSubmit={e=>{e.preventDefault();void check()}}>
     <textarea data-testid="scene-text" aria-label="Твоё решение" rows={2} maxLength={700} placeholder="Опиши решение или назови вариант" disabled={busy} value={text} onChange={e=>edit(e.target.value)}/>
     <Voice onActive={mic} disabled={busy} onText={x=>edit((text+' '+x).trim())}/>
     <button className="gSend" aria-label="Сопоставить с ответами" data-testid="interpret" disabled={busy||dictating||!text.trim()}><ArrowRight size={19}/></button>
   </form>}
   {active&&result&&!busy&&<div role="status" className="gMatch"><p>{result.reason}</p>
    {result.choice!=null&&<button className="gPlay" disabled={dictating} data-testid="commit-answer" type="button" onClick={()=>commit(result.choice!)}>Выбрать вариант «{'АБВГ'[result.choice]}»</button>}</div>}
 </div>
}
export default function Career({embedded,nav,journey:j,save,edit,onChoice,notify,refresh,restored,still,onPlaying,settings}:Props){
 const {plan}=j
 const [narrow,setNarrow]=useState(()=>matchMedia('(max-width:720px)').matches)
 useEffect(()=>{
   const media=matchMedia('(max-width:720px)')
   const resize=()=>setNarrow(media.matches)
   media.addEventListener('change',resize)
   return ()=>media.removeEventListener('change',resize)
 },[])
 const [play,playing]=useState<string>()
 const [practiceRole,setPracticeRole]=useState<string>()
 const [position,setPosition]=useState(0)
 const [panel,panelShow]=useState<'skills'|'event'|'extra'>('event')
 const [dial,show]=useState<'exports'|'tune'|'material'|'portrait'|'calendar'|'life'|'interview'|'clarify'>()
 const [proof,setProof]=useState<{track:Track,skill:Track['skills'][number],focus?:boolean,initial?:Estimate}>()
 const [topicId,setTopicId]=useState<string>()
 function clarify(track:Track,skill:Track['skills'][number],focus=false,initial?:Estimate){
   setProof({track,skill,focus,initial});show('clarify')
 }
 const [selectedItem,selectItem]=useState<Item>()
 const [axis,setAxis]=useState<Axis>()
 const [calendarFile,showCalendar]=useState<Blob>()
 const [last,undo]=useState<Journey>()
 const remindAfter=7*24*3600*1000
 const [checkIn,remind]=useState(false)
 function markReviewed(){
   remind(false)
   try{localStorage.setItem('pulse.review.at',String(Date.now()))}catch{/* preferences are optional */}
 }
 useEffect(()=>{
   function due(){
    try{
     const last=Number(localStorage.getItem('pulse.review.at'))
     if(!last)markReviewed()
     else if(Date.now()-last>=remindAfter)remind(true)
    }catch{/* optional */}
   }
   due()
   window.addEventListener('focus',due)
   return ()=>window.removeEventListener('focus',due)
 },[])
 const [busy,working]=useState('')
 const [err,error]=useState('')
 const heading=useRef<HTMLHeadingElement>(null)
 const mentor=useRef<MentorHandle>(null)
 const feedback=useRef<HTMLDivElement>(null)
 const track=plan.tracks.find(t=>t.id===(play||j.selected))
 const answers=play?j.played[play]??[]:[]
 const showFeedback=!!play&&answers[position]!=null
 const stage=play?'scene':track?'map':'compare'
 const done=track?j.done[track.id]??noStepsDone:noStepsDone
 const progress=useProgress(j,save,!demoStudent&&!embedded&&stage==='map')
 const today=new Date(Date.now()+5*3600_000).toISOString().slice(0,10)
 const overdue=track&&!track.paused?track.steps.filter(s=>s.due&&s.due<today&&!done.includes(s.id)).length:0
 const event=track?.event===undefined?plan.event:track.event
 const axes=plan.portrait?.axes??[]
 const current=track??plan.tracks[0]
 const counted=useRef(false)
 const offered=useRef(false)
 useEffect(()=>{
   if(!restored&&!offered.current&&stage==='compare'&&plan.tracks.length){
     offered.current=true;recordMap(plan,plan.tracks[0].id,'choices')
   }
   if(!restored&&!counted.current&&stage==='map'&&track){
     counted.current=true;recordMap(plan,track.id)
   }
 },[stage,track,plan,restored])
 const close=()=>{show(undefined);showCalendar(undefined);setAxis(undefined);setPracticeRole(undefined)}
 const tune=(axis?:Axis)=>{setAxis(axis);show('tune')}
 const profile=()=>{markReviewed();show('portrait')}
 const overview=()=>{save({...j,selected:undefined});playing(undefined)}
 const openItem=(s:Item)=>{selectItem(s);show('material')}
 const update=(next:Journey)=>{
   if(next.plan.signature!==plan.signature)undo(j)
   else undo(undefined)
   save(next)
   const t=next.plan.tracks.find(x=>x.id===next.selected)
   if(t&&next.plan.signature!==plan.signature)notify?.(t)
 }
 useEffect(()=>{
   window.scrollTo({top:0,behavior:'instant'})
   heading.current?.focus({preventScroll:true});error('')
 },[stage,position,track?.id])
 useEffect(()=>{
   if(showFeedback)feedback.current?.scrollIntoView({block:'nearest',behavior:'instant'})
 },[showFeedback,position,play])
 useEffect(()=>{
   onPlaying(!!play)
   if(!play)return
   const handler=(e:KeyboardEvent)=>{if(e.key==='Escape'&&!busy&&!e.defaultPrevented&&!document.querySelector('dialog[open]'))playing(undefined)}
   window.addEventListener('keydown',handler)
   return ()=>window.removeEventListener('keydown',handler)
 },[play,busy,onPlaying])
 function begin(t:Track){setPosition(Math.min(j.played[t.id]?.length??0,t.scene.length-1));if(j.played[t.id]?.length===t.scene.length)setPosition(0);playing(t.id);undo(undefined)}
 async function commitScene(t:Track,played:number[]){
    if(busy)return
    const draft={...j,played:{...j.played,[t.id]:played}}
    save(draft)
    working('scene');error('')
    try{
       const {proposal}=await planRequest<Adjustment>('adjust',plan,t.id,j.done[t.id]||[],{played})
       const next=afterChange(draft,proposal.plan,j.selected)
       save(next)
       if(next.selected===t.id)notify?.(next.plan.tracks.find(x=>x.id===t.id)??t)
    }catch{error('Ответ сохранён в этой вкладке. Не удалось обновить профиль.')}
    finally{working('')}
 }
 async function choose(t:Track){
   if(onChoice){onChoice(t.title);return}
   if(busy)return
   working('choose');error('')
   try{
    let next={...j,selected:t.id} as Journey
    const played=j.played[t.id]||[]
    if(played.length>(t.attempt?.length??0)){
      const {proposal}=await planRequest<Adjustment>('adjust',plan,t.id,j.done[t.id]||[],{played})
      next=afterChange(j,proposal.plan,t.id)
    }
    save(next);playing(undefined);undo(undefined);panelShow('event');notify?.(next.plan.tracks.find(a=>a.id===t.id)??t)
   }catch(e){error(e instanceof Error?e.message:'Повтори выбор направления.')}
   finally{working('')}
 }
 async function file(type:FileKind|'preview'){
   if(!track||busy)return false
   working(type);error('')
   try{
      if(type==='preview'){showCalendar(await exportFile(plan,track.id,done,'next.ics'));show('calendar')}
      else await download(plan,track.id,done,type,j.played[track.id],j.admission?.[track.id])
      return true
   }
   catch(e){error(e instanceof Error?e.message:'Не удалось скачать файл.');return false}
   finally{working('')}
 }
 const alert=err&&<div role="alert" className="error">{err} <button className="link" onClick={refresh}>Обновить подбор</button></div>
 const status=last&&<div className="gChanged" role="status"><CheckCheck size={18}/>Карта обновлена<button className="gText" onClick={()=>{save(last);undo(undefined);const r=last.plan.tracks.find(x=>x.id===last.selected);if(r)notify?.(r)}}>Отменить</button></div>
 const shared=<>
   {dial==='clarify'&&proof&&<Clarification journey={j} {...proof} close={close} apply={plan=>update(afterChange(j,plan,j.selected))}/>}
   {dial==='interview'&&<Suspense fallback={<Sheet title="Готовлю вопросы…" close={close}>{null}</Sheet>}><Rehearsal journey={j} track={plan.tracks.find(r=>r.id===practiceRole)??current} close={close}/></Suspense>}
   {dial==='life'&&!embedded&&<Sheet title={plan.portrait?.minor||current.school_area?'Подписки':'Результаты и подписки'} close={close}><Suspense fallback={<p>Загружаю…</p>}><CareerLife journey={j} track={current}/></Suspense></Sheet>}
   {dial==='tune'&&<Tuning journey={j} track={current} still={still} initialAxis={axis} save={update} close={close}/>}
   {dial==='portrait'&&<Sheet title="Мой профиль" close={close} wide>
    <div className="monumentProfile">
     <div className="heroArt"><Sculpture axes={axes} seed={plan.portrait?.artSeed??j.legacyVisual} progress={1} still={still}/></div>
     <div className="heroIntro">
      <div className="gOver"><span/>Основное направление</div>
      <h2>{roleTitle(current)}</h2><p>{current.why}</p>
      <div className="gEditActions"><button className="gPrimary" data-testid="tune" onClick={()=>tune()}><PenLine size={18}/>Уточнить профиль</button>
    {!restored&&<button className="gText" onClick={()=>{close();edit()}}>К ответам</button>}</div>
      <small>Карта № {plan.version??1} · {engines[plan.engine]} · {current.methodVersion||plan.methodVersion?'Методика № '+(current.methodVersion??plan.methodVersion):'Базовая методика'}</small>
      {current.mentorNote&&<p>{current.mentorNote}</p>}
     </div>
     <div className="heroTraits"><h2>Твои интересы</h2><AxisList axes={axes} onCorrect={tune}/></div>
    </div>
   </Sheet>}
   {dial==='exports'&&<Sheet title="Экспорт карты" close={close}>
     <p>Оба направления, шаги со ссылками и твой прогресс.</p>
     <div className="gMenu">{([['map.pdf','pdf','Карта для консультанта · PDF'],['map.pptx','map-pptx','Презентация · PPTX'],['resume.pdf','map-resume','Резюме без контактов · PDF']] as const).map(([type,id,label])=>
       <button key={id} disabled={!!busy} data-testid={id} onClick={async()=>{if(await file(type))close()}}><Download/>{type===busy?'Готовим файл…':label}</button>)}</div>
     {track&&!demoStudent&&<TelegramLink plan={plan} trackId={track.id} done={done} canSync={!!progress.state?.matched} linked={progress.state?.telegram}/>}
     {alert}
   </Sheet>}
   {dial==='material'&&selectedItem&&<Sheet title={selectedItem.kind} close={close} wide>
     <h2>{selectedItem.title}</h2><p>{selectedItem.description}</p><div className="tryActions">
     <a className="gOpen" href={selectedItem.url} target="_blank" rel="noopener noreferrer" data-testid="material">Открыть материал <ArrowUpRight size={17}/></a>
     <button type="button" className="softAction" data-testid="step-discuss" onClick={()=>{close();requestAnimationFrame(()=>mentor.current?.discuss(selectedItem,'material'))}}><MessagesSquare size={17}/>Обсудить</button>
     {track?.steps.some(s=>s.id===selectedItem.id)&&<button className="gPrimary" onClick={()=>{toggle(selectedItem);close()}}>{done.includes(selectedItem.id)?'Вернуть в работу':'Отметить выполненным'}<Check size={17}/></button>}</div>
     {track&&progress.state?.course_enabled&&!done.includes(selectedItem.id)&&track.steps.some(s=>s.id===selectedItem.id)&&
      <ConfirmCourse key={selectedItem.id} step={selectedItem} track={track.id} signature={plan.signature} pending={!!progress.state.courses[selectedItem.id]}/>}
   </Sheet>}
   {dial==='calendar'&&calendarFile&&<Sheet title="Предпросмотр календаря" close={close} wide>
     <Suspense fallback={<p>Открываю событие…</p>}><CalendarView file={calendarFile}/></Suspense>
   </Sheet>}
 </>
 function toggle(s:Item){
   if(!track)return
   if(progress.state?.telegram){void progress.toggle(s.id,!done.includes(s.id));return}
   const next=done.includes(s.id)?done.filter(id=>id!==s.id):[...done,s.id]
   update({...j,done:{...j.done,[track.id]:next}})
 }
 if(play&&track?.scene.length){
   const moment=track.scene[position]
   const lastStep=position===track.scene.length-1
   const choice=answers[position]
   const selected=moment.choices[choice]
   const right=moment.choices.find(c=>c.correct)!
   return <section className="gScene" data-testid="scene">
     <div className="gSHead"><button data-testid="leave" className="gBack" disabled={!!busy} onClick={()=>playing(undefined)}><ArrowLeft size={18}/>Выйти <kbd>Esc</kbd></button>
       <div>{track.title}</div>{settings}</div>
     <div className="gSGrid">
       <div className="gSArt"><Sculpture role={track.title} progress={(position+1)/track.scene.length} axes={axes} still={still}/></div>
       <div className="gSituation" key={position}>
         <div className="gOver"><span/>{moment.daypart||['Утро','День','Вечер'][position]} · {moment.skill}</div>
         <div className="gDots" aria-hidden>{track.scene.map((_,i)=><i key={i} className={i<=position?'active':''}/>)}</div>
         <h1 ref={heading} tabIndex={-1}>{moment.prompt}</h1>
         <div className="gDecisions">{moment.choices.map((option,i)=>
           <button key={i} data-testid="option" aria-pressed={choice===i} disabled={!!selected||!!busy}
             className={!selected?'':option.correct?'right':choice===i?'wrong':''}
             onClick={()=>{if(!selected&&answers.length===position)void commitScene(track,[...answers,i])}}>
             <span>{selected&&option.correct?<Check size={18}/>:choice===i?<X size={18}/>:'АБВГ'[i]}</span>
             <div>{selected&&(choice===i||option.correct)&&<small>{choice===i?'Твой ответ':'Верный ответ'}</small>}{option.text}</div>
           </button>)}</div>
         {!selected&&<SpokenChoice plan={plan} track={track} position={position} done={done} commit={i=>{if(answers.length===position)void commitScene(track,[...answers,i])}}/>}
         {selected&&<div ref={feedback} className="gFeedback" role="status">
           <strong data-testid="verdict" className={selected.correct?'':'miss'}>{selected.correct?'Верно':'Неверно'}</strong>
           <p>{selected.feedback}{!selected.correct&&selected.feedback!==right.feedback?' '+right.feedback:''}</p>
           {lastStep&&<div className="gScore" data-testid="score">Верных решений — {score(track,answers)} из {track.scene.length}</div>}
           <div className="gReviewActions">{lastStep?<><button data-testid="choose" disabled={!!busy} className="gPrimary" onClick={()=>choose(track)}>Выбрать направление<ArrowRight size={17}/></button>
             <button className="gText" disabled={!!busy} onClick={overview}>Сравнить с другим</button></>:
             <button data-testid="scene-next" disabled={!!busy} className="gPrimary" onClick={()=>setPosition(position+1)}>Продолжить<ArrowRight size={17}/></button>}</div>
         </div>}
         {err&&<div className="error" role="alert">{err} <button className="gText" disabled={!!busy} onClick={()=>commitScene(track,answers)}>Повторить</button></div>}
       </div>
     </div>
   </section>
 }
 if(track){
   const next=track.steps.find(s=>!done.includes(s.id))
   return <section className="gMap" data-testid="map">
     <Mentor ref={mentor} key={track.id+'-'+plan.signature} nav={nav} onTopic={setTopicId} onEstimate={(s,level)=>clarify(track,s,false,level)} onFocus={skill=>clarify(track,skill,true)} onScene={begin} onPractice={r=>{setPracticeRole(r.id);show('interview')}} onLife={embedded?undefined:()=>show('life')} overview={overview} profile={profile} journey={j} track={track} save={update} download={type=>file(type)} refresh={refresh}/>
     <div className="gMapTop"><div>
       <div className="gOver"><span/>{track.school_area?'План до поступления':'Карта развития'}</div>
       <h1 ref={heading} tabIndex={-1}>{roleTitle(track)}</h1>
       {track.paused&&<p>План на паузе. Открой диалог, чтобы продолжить.</p>}
     </div>
      <div className="mapTools">
       {track.school_area&&<Admission journey={j} track={track} save={save}/>}
       <button data-testid="exports" aria-label="Экспорт карты" title="Экспорт карты" className="gText gExport" onClick={()=>show('exports')} disabled={!!busy}><Download size={17}/><span>Экспорт</span></button>
      </div>
     </div>
     {status}{!dial&&alert}
     {checkIn&&<aside className="gChanged" aria-label="Проверка профиля">Твои интересы изменились?<button className="gText" onClick={profile}>Проверить профиль</button><button className="gText" onClick={markReviewed}>Всё по-прежнему</button></aside>}
     <div className="gColumns">
       <div className="gRoad" id="plan-steps">
         <div className="split"><h2>{done.length===track.steps.length&&done.length?'План выполнен':'Твой план'}</h2><span className="gCount" aria-live="polite">{done.length} из {track.steps.length}</span></div>
         <div className="gMeter"><i style={{transform:'scaleX('+done.length/Math.max(1,track.steps.length)+')'}}/></div>
         {progress.error&&<p className="gTip" role="alert">{progress.error}</p>}
         {progress.state?.telegram&&<small role="status">{progress.busy?'Сохраняю…':'Отметки связаны с Telegram'}</small>}
         {track.mentorNote&&<details className="gMoreSteps"><summary>Совет методиста<ChevronDown size={16}/></summary><p>{track.mentorNote}</p></details>}
         {overdue>0&&<p className="gTip" role="status">Прошёл срок практики. Перенести задания можно в меню «Ещё действия» → «Настроить темп».</p>}
         {track.steps.map((s,i)=>{
          const checked=done.includes(s.id)
          return <article className={'gStep'+(checked?' done':'')+(next===s?' active':'')+(s.id===topicId?' topicStep':'')} key={s.id}>
            <button role="checkbox" aria-label={'Шаг '+(i+1)+' · '+s.title} aria-checked={checked} className="gCheck" onClick={()=>toggle(s)} title={checked?'Вернуть шаг в работу':'Отметить выполненным'}>{checked?<Check size={18}/>:i+1}</button>
            <div className="gTask">
             {checked&&progress.state?.sources[s.id]==='partner'&&<small>Подтвердила учебная платформа</small>}
             {checked&&progress.state?.sources[s.id]==='telegram'&&<small>Отмечено в Telegram</small>}
             <button className="gStepHead" onClick={()=>openItem(s)} data-testid="step-open"><span>{next===s&&<small>Сейчас · {!!s.week&&!checked&&!track.paused&&<>Неделя {s.week} · {s.due&&<>до {s.due.split('-').reverse().join('.')} · </>}</>}{s.kind}</small>}<strong>{s.title}</strong></span><ChevronRight size={18}/></button>
             {next===s&&<div className="gNow">
              <a className="gPrimary" href={s.url} target="_blank" rel="noopener noreferrer" data-testid="next-material">{s.kind==='Видео'?'Смотреть видео':s.kind==='Статья'?'Читать статью':s.kind==='Аудио'?'Слушать':'Открыть материал'} <ArrowUpRight size={17}/></a>
              <button className="softAction" data-testid="step-done" onClick={()=>toggle(s)}><Check size={17}/>Готово</button>
             </div>}
            </div>
          </article>
         })}
         {track.steps.length<3&&<div className="gTip" role="status"><strong>Не все темы есть в каталоге</strong>
           <p>{track.gaps?.join(', ')}. {track.skills.find(x=>x.practice)?.practice??track.next}</p><p>Чтобы уточнить пробелы, пройди проверку в разделе «Навыки».</p></div>}
         {track.steps.length>0&&done.length===track.steps.length&&<p className="gSuccess" role="status">Все доступные шаги выполнены. Можно проверить навыки и сохранить карту.</p>}
         {track.exercise&&<details className="gMoreSteps"><summary>Общение · {track.communication} из 3<ChevronDown size={16}/></summary><p>{track.exercise}</p></details>}
         {!!track.continuation?.length&&<details className="gMoreSteps"><summary>Что дальше <ChevronDown size={16}/></summary>
           {track.continuation.map(s=><button onClick={()=>openItem(s)} key={s.id}><span>{s.title}</span><ChevronRight size={16}/></button>)}</details>}
       </div>
       <aside className="gAside">
         <div className="gTabs" role="group" aria-label="Детали плана">
           {(['event','skills','extra'] as const).map((id,i)=><button key={id} type="button" aria-pressed={panel===id} data-testid={'tab-'+id} onClick={()=>panelShow(id)}>{['Событие','Навыки','Практика'][i]}</button>)}
         </div>
         <section key={panel} className="gAsideBody">
           {panel==='event'&&<div className="calendar">{event?<><div className="gDate"><CalendarDays size={18}/>{event.label}</div>
              <a href={event.url} target="_blank" rel="noopener noreferrer">{event.title} <ArrowUpRight size={17}/></a>
              <details><summary>Об участии <ChevronDown size={16}/></summary><p>{event.description}</p><small>{event.source} · {track.event_reason}</small>
                <button className="softAction" onClick={()=>mentor.current?.discuss(event,'event')}><MessagesSquare size={16}/>Обсудить</button>
              </details>
              <CalendarActions key={JSON.stringify([plan.signature,track.id,done])} plan={plan} trackId={track.id} done={done} busy={busy} file={file} refresh={refresh}/>
           </>:<p>Предстоящих событий пока нет. Новые встречи появятся здесь после публикации.</p>}</div>}
           {panel==='skills'&&<><h2>Что подтянуть</h2>
             {track.skills.map(s=><details key={s.name}><summary><span>{s.name}<small>{s.status}</small></span><ChevronDown size={17}/></summary><p>{s.evidence}</p>
               {['Есть пример','Развить','Проверить'].includes(s.status)&&<button className="softAction" onClick={()=>clarify(track,s)}>Уточнить опыт</button>}
             </details>)}
             <SkillLab key={track.id} journey={j} track={track} save={update}/></>}
           {panel==='extra'&&<div className="mapPractice">
             {!!track.scene.length&&<button className="gPrimary" data-testid="play" onClick={()=>begin(track)}><Play size={16}/>{j.played[track.id]?.length?'К примерке роли':'Примерить роль'}</button>}
             {!!j.played[track.id]?.length&&<p>Верных решений — {score(track,j.played[track.id])} из {track.scene.length}</p>}
             <button className="actionTile" data-testid="practice-interview" onClick={()=>show('interview')}><MessagesSquare size={19}/><span>Собеседование<small>6 вопросов с разбором</small></span><ChevronRight size={18}/></button>
             <details><summary>Задача для портфолио <ChevronDown size={16}/></summary><p>{track.next}</p></details>
           </div>}
         </section>
       </aside>
     </div>
     {shared}
   </section>
 }
 return <section className="gDesk" data-testid="results">
   <div className="gRoutes">
     <h1 ref={heading} tabIndex={-1}>{plan.portrait?.grade?'Куда поступать?':'Твои направления'}</h1>
     <CompareRoles journey={j} choose={choose}/>
     {status}{alert}
   </div>
   <div className="gPortrait">
     <div className="heroArt">{dial!=='portrait'&&<Sculpture progress={1} axes={axes} seed={plan.portrait?.artSeed??j.legacyVisual} still={still}/>}</div>
     <div className="gFoot">
       <button className="gText" onClick={profile} data-testid="portrait"><ChartNoAxesColumn size={18}/>Мой профиль</button>
       {dial!=='portrait'&&<button className="gText" data-testid="tune" onClick={()=>tune()}><PenLine size={16}/>Уточнить профиль</button>}
     </div>
   </div>
   {plan.tracks.map((r,i)=>{
       const complete=j.played[r.id]?.length===r.scene.length
       const commonArea=r.school_area&&plan.tracks.every(t=>t.school_area===r.school_area)
       return <article className="gCard" key={r.id}>
         <div className="gCardLabel">{commonArea?r.school_area:r.school_area?r.title:'Вариант 0'+(i+1)}</div>
         <h2>{commonArea?r.title:roleTitle(r)}</h2>
         {narrow?<details className="gReasons"><summary>Почему подходит<ChevronDown size={16}/></summary><p>{r.why}</p></details>:<p>{r.why}</p>}
          <GapButton track={r} open={s=>clarify(r,s)}/>
         {r.steps.length<3&&<p>Для части навыков в каталоге нет материалов. Предложу практику.</p>}
         <div className="gReviewActions">{!!r.scene.length&&<button className="gPlay" disabled={!!busy} data-testid="play" onClick={()=>begin(r)}>{complete?<BookOpen size={16}/>:<Play size={15}/>}{complete?'Разбор · '+score(r,j.played[r.id])+' из '+r.scene.length:j.played[r.id]?.length?'Продолжить примерку':'Примерить роль'}</button>}
          <button className="gText" data-testid="choose" disabled={!!busy} onClick={()=>choose(r)}>Выбрать направление<ArrowRight size={17}/></button>
         </div>
       </article>
     })}
   {shared}
 </section>
}
