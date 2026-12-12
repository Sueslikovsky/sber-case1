import {useEffect,useState} from 'react'
import {ChevronDown,Download,RefreshCw,ArrowRight} from 'lucide-react'
import './Economy.css'

type Row={id:string,label:string,count:number}
type Report={
 start:string,end:string,interests:number,interest_maps:number,interest_conversion:number,
 hourly:{hour:string,tokens:number,calls:number,errors:number}[],tasks:Row[],
 days:number,dialogs:number,maps:number,conversion:number,active:number,abandoned:number,avg_messages:number,avg_seconds:number,
 tokens:number,provider_tokens:number,estimated_tokens:number,cloud_tokens:number,token_limit:number,price_per_1k:number,cost:number|null,
 cost_per_map:number|null,cost_all_per_map:number|null,tokens_per_map:number|null,calls:number,cache_hits:number,limited:number,
 local_replies:number,errors:number,after_map_tokens:number,after_map_calls:number,cache_ttl:number,search_hits:number,searches:number,
 over_budget:number,pending_tokens:number,idle_minutes:number,funnel:Row[],stops:Row[],reasons:Row[],daily:{date:string,dialogs:number,maps:number,tokens:number}[],
 benchmark:{before_calls:number,after_calls:number,before_chars:number,after_chars:number,turns:number}
}
type Outcomes={participants:number,totals:{interview:number,internship:number,offer:number,job:number},subscriptions:number,notifications:number}
type Cohort={group:string,total:number,mature:number,returned:number,acted:number}
const fmt=(n:number|null,places=0)=>n==null||!Number.isFinite(n)?'—':n.toLocaleString('ru-RU',{maximumFractionDigits:places})
const pct=(n:number)=>fmt(n*100,1)+' %'
const money=(n:number|null)=>n==null?'—':(n>0&&n<.01?'< 0,01':fmt(n,2))+' ₽'
const per=(n:number,d:number)=>d?n/d:0
function Bars({rows,total}:{rows:Row[],total:number}){
 return <div className="ecoBars">{rows.map(r=><div key={r.id}>
  <span>{r.label}</span><b>{fmt(r.count)}</b>
  <div className="ecoRail"><i style={{width:Math.min(100,per(r.count,total)*100)+'%'}}/></div>
 </div>)}</div>
}
function Numbers({rows}:{rows:[string,string][]}){
 return <dl className="ecoList">{rows.map(([title,value])=><div key={title}><dt>{title}</dt><dd>{value}</dd></div>)}</dl>
}
function exportDaily(report:Report){
 const rows=report.daily.map(d=>[d.date,d.dialogs,d.maps,d.tokens].join(';'))
 const url=URL.createObjectURL(new Blob(['\ufeffДата;Диалоги;Карты;Токены\r\n'+rows.join('\r\n')],{type:'text/csv;charset=utf-8'}))
 const a=document.createElement('a');a.href=url;a.download='pulse-'+report.start+'-'+report.end+'.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),2000)
}
export default function Economy({token}:{token:string}){
 const [days,period]=useState(30)
 const [custom,pick]=useState(false)
 const [range,choose]=useState('')
 const [from,start]=useState('')
 const [to,end]=useState('')
 const [groups,cohorts]=useState<Cohort[]>()
 const [version,refresh]=useState(0)
 const [data,set]=useState<Report>()
 const [outcomes,stats]=useState<Outcomes>()
 const [error,warn]=useState('')
 const [loading,busy]=useState(true)
 const [audience,scale]=useState(10000)
 const [hour,selectHour]=useState(23)
 const [price,setPrice]=useState<string>()
 const [section,open]=useState<'summary'|'model'|'results'>('summary')
 useEffect(()=>{
   const abort=new AbortController()
   const timer=setTimeout(()=>abort.abort(),18000)
   let live=true
   async function load<T,>(url:string){
     const res=await fetch(url,{headers:{Authorization:'Bearer '+token},cache:'no-store',signal:abort.signal})
     if(!res.ok)throw Error('Не удалось получить сводку. Проверь ключ организатора и повтори запрос.')
     return res.json() as Promise<T>
   }
   warn('');busy(true);set(undefined);stats(undefined)
   Promise.all([load<Report>('/api/v1/hr/economy?'+(range||'days='+days)),load<Outcomes>('/api/v1/cabinet/hr/outcomes').catch(()=>undefined),
     load<{groups:Cohort[]}>('/api/v1/cabinet/hr/pilot').catch(()=>undefined)])
    .then(([r,o,g])=>{if(live){set(r);stats(o);cohorts(g?.groups);start(r.start);end(r.end)}})
    .catch(e=>{if(live)warn(e.name==='Error'?e.message:'Сводка временно недоступна.')})
    .finally(()=>{clearTimeout(timer);if(live)busy(false)})
   return ()=>{live=false;abort.abort();clearTimeout(timer)}
 },[days,range,version,token])
 const unit=Number((price??String(data?.price_per_1k??0)).replace(',','.'))
 const b=data?.benchmark
 const slot=data?.hourly?.[hour]
 const maximum=Math.max(1,...(data?.hourly??[]).map(r=>r.tokens))
 const predicted=data?.dialogs?data.cloud_tokens*audience/data.dialogs:null
 const items=['Сводка','Расход ИИ','Карьера'] as const
 return <section className="economy" data-testid="economy">
  <header><h1>Экономика диалога</h1>
   <div className="ecoActions">
    {section!=='results'&&<select aria-label="Период отчёта" value={custom?0:days} onChange={e=>{
      pick(!+e.target.value)
      if(+e.target.value){choose('');period(+e.target.value)}
    }}>
      {[1,7,30,90].map(d=><option key={d} value={d}>{d===1?'Сегодня':d+' дней'}</option>)}<option value={0}>Свои даты</option></select>}
    <button aria-label="Обновить отчёт" title="Обновить" disabled={loading} onClick={()=>refresh(v=>v+1)}><RefreshCw size={17}/></button>
    {data&&section!=='results'&&<button disabled={!data.daily.length} onClick={()=>exportDaily(data)}><Download size={16}/>CSV</button>}
   </div>
  </header>
  {custom&&section!=='results'&&<form className="ecoActions ecoPeriod" onSubmit={e=>{e.preventDefault()
    choose(new URLSearchParams({start:from,end:to}).toString())
  }}>
    <label>С <input aria-label="Начало периода" type="date" value={from} required onChange={e=>start(e.target.value)}/></label>
    <label>По <input aria-label="Конец периода" type="date" value={to} min={from} required onChange={e=>end(e.target.value)}/></label>
    {from&&to&&(Date.parse(to)-Date.parse(from))/86400000>=365?<small role="alert">Выбери не более 365 дней</small>:
      <button type="submit" disabled={loading}>Показать</button>}
    {data&&<small>В отчёте {data.start.split('-').reverse().join('.')} — {data.end.split('-').reverse().join('.')}</small>}
  </form>}
  <nav aria-label="Аналитика">{(['summary','model','results'] as const).map((id,i)=><button key={id} data-testid={'eco-'+id} aria-pressed={section===id} onClick={()=>open(id)}>{items[i]}</button>)}</nav>
  {loading&&<p role="status">Собираю показатели…</p>}{error&&<p role="alert">{error}</p>}
  {data&&section==='summary'&&<>
    <div className="ecoKpis">
     <article><span>Начали диалог</span><strong data-testid="dialog-count">{fmt(data.dialogs)}</strong></article>
     <article><span>Получили карту</span><strong data-testid="map-count">{fmt(data.maps)}</strong></article>
     <article><span>Конверсия</span><strong>{data.dialogs?pct(data.conversion):'—'}</strong></article>
     <article><span>Все расходы на карту</span><strong>{money(data.cost_all_per_map)}</strong>
       {!data.price_per_1k&&<small>Тариф не задан</small>}</article>
    </div>
    {!data.dialogs&&<p className="ecoNotice">За период пока нет диалогов. Первая беседа появится после начала анкеты.</p>}
    <div className="ecoColumns">
     <article><h2>Путь до первой карты</h2>
      <Bars rows={data.funnel} total={data.dialogs}/>
      <details><summary>Где остановились <ChevronDown size={16}/></summary>
        <Numbers rows={[['Ответили об интересах',fmt(data.interests)],['Из них открыли карту',fmt(data.interest_maps)],['Конверсия после ответа',data.interests?pct(data.interest_conversion):'—']]}/>
        <p>В процессе — {data.active}. Без карты — {data.abandoned}. Порог бездействия — {data.idle_minutes} мин.</p>
        <Bars rows={data.stops} total={data.abandoned}/><h3>Причины</h3>
        <Numbers rows={data.reasons.map(r=>[r.label,fmt(r.count)])}/>
      </details>
     </article>
     <article><h2>Прогноз расходов</h2>
       <div className="ecoScale" role="group" aria-label="Число студентов">{[1000,10000,100000].map(n=><button key={n} aria-pressed={audience===n} onClick={()=>scale(n)}>{fmt(n)}</button>)}</div>
       <label className="ecoPrice">Рубли за 1 000 токенов<input type="text" inputMode="decimal" maxLength={10} placeholder="Тариф" value={price??(data.price_per_1k?String(data.price_per_1k):'')} onChange={e=>{if(/^\d{0,6}(?:[.,]\d{0,5})?$/.test(e.target.value))setPrice(e.target.value)}}/></label>
       <div className="ecoEstimate" aria-live="polite">
         <strong data-testid="eco-forecast">{money(predicted!=null&&unit>0?predicted*unit/1000:null)}</strong>
         <small>{predicted==null?'Понадобятся данные диалогов':!unit?'Введи тариф для расчёта':!predicted?'В выборке нет платных токенов GigaChat':fmt(predicted)+' токенов GigaChat'}</small>
       </div>
       <p>По одному диалогу на студента при текущем среднем расходе до карты. Введённая цена меняет только прогноз.</p>
     </article>
    </div>
    <article className="ecoDetails"><details><summary>Средние значения и методика <ChevronDown size={16}/></summary><Numbers rows={[
      ['Реплик за диалог',data.dialogs?fmt(data.avg_messages,1):'—'],['Длительность диалога',data.dialogs?fmt(data.avg_seconds)+' сек':'—'],
      ['Токенов на карту с учётом всех диалогов',fmt(data.tokens_per_map,1)],['Карта в успешной сессии',money(data.cost_per_map)],['Все расходы до карты',money(data.cost)]]}/>
      <p>Конверсия — доля начатых диалогов, дошедших до первой карты. Повторный выбор не добавляет карту. Общие расходы до карты включают и незавершённые диалоги. Делим их на число полученных карт. В расчёте для успешных сессий учитываем только их расход. При отсутствии карт среднее не определено.</p></details>
    </article>
  </>}
  {data&&section==='model'&&<><div className="ecoColumns">
    <article><h2>Бюджет до первой карты</h2>
    <Numbers rows={[
      ['Лимит на диалог',data.token_limit?fmt(data.token_limit)+' токенов':'Только локально'],['Токенов всего',fmt(data.tokens)],
      ['Подтвердил провайдер',fmt(data.provider_tokens)],['Оценка без данных провайдера',fmt(data.estimated_tokens)],
      ['Токенов GigaChat',fmt(data.cloud_tokens)],['Тариф за 1 000',data.price_per_1k?money(data.price_per_1k):'Не задан'],
      ['В резерве',fmt(data.pending_tokens)],['Сессий сверх лимита',fmt(data.over_budget)],
      ['Ответов при ограничении',fmt(data.limited)],['После карты, отдельно',fmt(data.after_map_tokens)+' токенов']
    ]}/></article>
    <article><h2>Что сэкономили</h2>
      <Numbers rows={[['Запросов к модели',fmt(data.calls)],['Локальных ответов',fmt(data.local_replies)],['Попаданий в кэш модели',fmt(data.cache_hits)],
       ['Повторных поисков из кэша',fmt(data.search_hits)],['Срок кэша',fmt(data.cache_ttl)+' сек'],['Ошибок',fmt(data.errors)]]}/>
      {b&&<section className="ecoExample" data-testid="benchmark"><h3>Контрольный диалог</h3>
       <p>Симуляция из {b.turns} ходов. Слева полная история, справа сжатый запрос и кэш.</p>
       {([['Вызовы',b.before_calls,b.after_calls],['Символы',b.before_chars,b.after_chars]] as const).map(([label,start,end])=>
        <div key={label} className="ecoCompare"><span>{label}</span>{fmt(start)}<ArrowRight size={14}/><b>{fmt(end)}</b></div>)}
       <small>Эти результаты не входят в статистику пользователей.</small>
      </section>}
    </article>
  </div>
  {slot&&<article>
    <h2>Последние 24 часа</h2>
    <p>Все обращения к модели, включая беседу после карты. Время Екатеринбурга.</p>
    <div className="ecoHourGrid">{data.hourly.map((r,i)=><button key={r.hour} type="button" onClick={()=>selectHour(i)}
     aria-label={r.hour.slice(11,16)+' · токенов '+r.tokens} aria-pressed={i===hour} title={r.hour.slice(11,16)+' · '+fmt(r.tokens)}>
     <i style={{height:r.tokens/maximum*100+'%'}}/>
    </button>)}</div>
    <div className="ecoAxis"><span>{data.hourly[0].hour.slice(11,16)}</span><span>{data.hourly.at(-1)?.hour.slice(11,16)}</span></div>
    <p aria-live="polite">{slot.hour.slice(11,16)} · Запросов {fmt(slot.calls)} · Токенов {fmt(slot.tokens)} · Ошибок {fmt(slot.errors)}</p>
    <details><summary>Запросы по задачам <ChevronDown size={16}/></summary><Numbers rows={data.tasks.map(row=>[row.label,fmt(row.count)])}/></details>
  </article>}</>}
  {data&&section==='results'&&(outcomes?<div className="ecoColumns"><article><h2>Что получилось у студентов</h2>
   <p>{fmt(outcomes.participants)} профилей с отметками за всё время. Один человек может отметить несколько этапов.</p>
   <Numbers rows={[['Собеседования',fmt(outcomes.totals.interview)],['Стажировки',fmt(outcomes.totals.internship)],['Офферы',fmt(outcomes.totals.offer)],['Выход на работу',fmt(outcomes.totals.job)]]}/>
  </article><article><h2>Подписки</h2><Numbers rows={[['Подписки',fmt(outcomes.subscriptions)],['Уведомления',fmt(outcomes.notifications)]]}/></article>
   <article className="ecoPilot"><details><summary>Исследование напоминаний <ChevronDown size={16}/></summary>
    <p>Показываем долю вернувшихся и сделавших шаг на 22–30-й день среди тех, у кого прошли все 30 дней. Только добровольное участие.</p>
    {groups?groups.map((g,i)=><div key={g.group}><h3>{g.group} · {['Без подсказки','Материал','Материал и выбор темпа'][i]}</h3>
      <Numbers rows={[['Участники',fmt(g.total)],['Прошло 30 дней',fmt(g.mature)],['Открыли кабинет',g.mature?pct(g.returned/g.mature):'—'],['Сделали шаг',g.mature?pct(g.acted/g.mature):'—']]}/>
      </div>):<p>Нет связи с отчётом по группам</p>}
   </details></article>
  </div>:<p role="alert">Нет связи с кабинетом. Обнови отчёт.</p>)}
 </section>
}
