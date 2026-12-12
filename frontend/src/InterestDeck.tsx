import {useEffect, useRef, useState} from 'react'
import type {PointerEvent} from 'react'
import {ArrowLeft, ArrowRight, ChartNoAxesCombined, Check, CodeXml, Coins, Component, CalendarDays, GalleryHorizontalEnd, MessagesSquare, ScanSearch, Shapes, Sparkles, Undo2, X} from 'lucide-react'
import './InterestDeck.css'

const cards=[
 {icon:ChartNoAxesCombined,title:'Найти причину спада',story:'На встречу записалось меньше людей, чем обычно. Сравнить таблицы и найти закономерность.',value:'анализировать данные и строить графики'},
 {icon:Shapes,title:'Переделать неудобный экран',story:'Студенты долго ищут расписание. Нарисовать новый экран и показать его группе.',value:'проектировать интерфейсы и собирать прототипы'},
 {icon:MessagesSquare,title:'Узнать, чего ждут студенты',story:'Перед запуском нового курса поговорить с будущими участниками и собрать их запросы.',value:'проводить интервью и выяснять потребности людей'},
 {icon:CodeXml,title:'Избавиться от рутины',story:'Каждую пятницу приходится вручную собирать отчёт. Написать программу для этой задачи.',value:'писать код и автоматизировать рутину'},
 {icon:Coins,title:'Распределить бюджет',story:'На студенческий фестиваль выделили деньги. Рассчитать расходы и найти, на чём можно сэкономить.',value:'планировать бюджет и разбираться в финансах'},
 {icon:ScanSearch,title:'Поймать ошибку',story:'В приложении иногда пропадает запись на курс. Проверить разные сценарии и выяснить, когда это происходит.',value:'тестировать приложения и находить ошибки'},
 {icon:CalendarDays,title:'Собрать команду',story:'До запуска проекта всего две недели. Согласовать задачи и договориться, кто за что отвечает.',value:'координировать команду и управлять проектами'},
 {icon:Component,title:'Собрать прототип робота',story:'Помочь выставочному роботу замечать препятствия. Подобрать датчики и проверить, как они работают.',value:'собирать роботов и работать с датчиками'},
 {icon:Sparkles,title:'Придумать стиль фестиваля',story:'Создать узнаваемый образ мероприятия для афиши, значков и публикаций в соцсетях.',value:'рисовать иллюстрации и создавать графический дизайн'},
 {icon:GalleryHorizontalEnd,title:'Сделать прогноз',story:'Предсказать, сколько мест понадобится в аудитории, и сравнить прогноз с реальной посещаемостью.',value:'обучать модели машинного обучения для прогнозов'},
]

type Props={onApply:(value:string)=>void}

export default function InterestDeck({onApply}:Props){
 const [open,show]=useState(false)
 const [answers,select]=useState<boolean[]>([])
 const [text,edit]=useState('')
 const modal=useRef<HTMLDialogElement>(null)
 const drag=useRef<{id:number,x:number,y:number}|undefined>(undefined)
 const [offset,move]=useState(0)
 const index=answers.length
 const item=cards[index]
 const count=answers.filter(Boolean).length

 useEffect(()=>{
   if(open)modal.current?.showModal()
 },[open])

 function reset(){
   select([]);edit('');move(0);drag.current=undefined
 }
 function next(yes:boolean){
   if(!item)return
   const updated=[...answers,yes]
   select(updated);move(0);drag.current=undefined
   if(updated.length===cards.length){
     const picks=cards.filter((_,i)=>updated[i]).map(c=>c.value)
     edit(picks.length?'Мне интересно '+picks.join(', ')+'.':'')
   }
 }
 function previous(){
   select(a=>a.slice(0,-1));move(0);drag.current=undefined
 }
 function swipe(e:PointerEvent<HTMLDivElement>){
   const start=drag.current
   if(!start||start.id!==e.pointerId)return
   const x=e.clientX-start.x, y=e.clientY-start.y
   drag.current=undefined;move(0)
   if(Math.abs(x)>62&&Math.abs(x)>Math.abs(y)*1.3)next(x>0)
 }
 return <>
  <button type="button" className="idLaunch" data-testid="interest-deck" onClick={()=>show(true)}><GalleryHorizontalEnd size={17}/>Выбрать по карточкам</button>
  {open&&<dialog ref={modal} className="idDialog" aria-labelledby="deck-title"
    onClose={()=>{show(false);move(0);drag.current=undefined}}
    onKeyDown={e=>{
      if(!item||e.repeat||e.altKey||e.ctrlKey||e.metaKey)return
      if(e.key==='ArrowRight'||e.key==='ArrowLeft'){e.preventDefault();next(e.key==='ArrowRight')}
    }}>
    <div className="idBody">
     <div className="idRow"><h2 id="deck-title">{item?'Что хочется попробовать?':'Твои интересы'}</h2>
      <button className="iconBtn" type="button" aria-label="Закрыть карточки" onClick={()=>modal.current?.close()}><X size={20}/></button>
     </div>
     <div className="idProgress" aria-hidden="true">{cards.map((c,i)=><i key={c.title} className={i===index?'active':i<index?answers[i]?'picked':'passed':''}/>)}</div>
     <div className="idRow"><small>{item?'Карточка '+(index+1)+' из '+cards.length:'Все карточки просмотрены'}</small><small>Выбрано · {count}</small></div>
     <div className="idLive" aria-live="polite" aria-atomic="true">
     {item?<div className="idCard" key={item.title}
       style={{transform:'translateX('+offset+'px) rotate('+offset/20+'deg)'}}
       onPointerDown={e=>{
         if(!e.isPrimary||e.button!==0)return
         e.currentTarget.setPointerCapture(e.pointerId)
         drag.current={id:e.pointerId,x:e.clientX,y:e.clientY}
       }}
       onPointerMove={e=>{if(drag.current?.id===e.pointerId)move(Math.max(-62,Math.min(62,e.clientX-drag.current.x)))}}
       onPointerUp={swipe} onPointerCancel={()=>{move(0);drag.current=undefined}}>
       <span className="idArt" aria-hidden="true"><item.icon size={38} strokeWidth={1.7}/></span>
       <h3>{item.title}</h3><p>{item.story}</p>
     </div>:<label className="idPreview">
        {count?'Отредактируй ответ перед переносом в беседу.':'Ты пропустил все карточки. Напиши свой вариант или начни заново.'}
        <textarea value={text} rows={5} maxLength={700} aria-label="Ответ об интересах" placeholder="Мне интересно…" onChange={e=>edit(e.target.value)}/>
     </label>}
     </div>
     {item?<><div className="idButtons">
       <button type="button" onClick={()=>next(false)}><ArrowLeft size={17}/>Пропустить</button>
       <button type="button" onClick={()=>next(true)}>Подходит<ArrowRight size={17}/></button>
     </div><small>Смахни карточку влево или вправо либо нажми стрелку на клавиатуре.</small></>:<>
       <button type="button" className="idApply" disabled={!text.trim()} onClick={()=>{
         const value=text.trim()
         modal.current?.close();onApply(value)
       }}><Check size={18}/>Перенести в ответ</button>
       <small>Текст заменит черновик ответа. Отправишь его самостоятельно.</small>
     </>}
     <div className="idRow">
      <button type="button" className="idText" disabled={!index} onClick={previous}><Undo2 size={16}/>К предыдущей</button>
      {index>0&&<button type="button" className="idText" onClick={reset}>Сначала</button>}
     </div>
    </div>
  </dialog>}
 </>
}
