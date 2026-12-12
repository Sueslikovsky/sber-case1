import {useEffect, useRef, useState} from 'react'
import type {ReactNode} from 'react'
import {ArrowLeft, ArrowRight, Check, ClipboardCheck, Download, Printer, RotateCcw, Timer} from 'lucide-react'
import './UxStudy.css'

type Route = 'form'|'assistant'
type Props = {renderAssistant:(onChoice:(role:string)=>void)=>ReactNode}
type Stop = 'choice'|'undecided'|'error'
type Trial = {
  person:number, route:Route, end:Stop, seconds:number, role:string, reason:string,
  action:string, solo:boolean, ease:number, note:string
}
type Study = {attempts: Trial[], changes: string[], exclusions:string[], setting:string}
type Screen = 'welcome'|'ready'|'task'|'feedback'|'report'
const label:Record<Route,string> = {form:'Опросник', assistant:'Помощник'}
const stopLabel:Record<Stop,string> = {choice:'Выбрано',undecided:'Без выбора',error:'Технический сбой'}
const storeKey='pulse.ux.study.v1'
const initial:Study={attempts:[],changes:['','',''],exclusions:['','',''],setting:''}
const ideas=[
  'Упростить подсказки к свободному ответу. Сравнить число просьб о помощи.',
  'Сопоставить типичные задачи двух ролей рядом. Проверить, как участник объясняет различия.',
  'Показать первый шаг прямо под ролью. Проверить, может ли участник назвать его без подсказки.'
]
const number=(n:number)=>'У'+(n+1)
const sequence=(n:number):Route[]=>n%2===0?['form','assistant']:['assistant','form']
const informed=(t:Trial)=>t.end==='choice'&&t.solo&&!!t.reason.trim()&&!!t.action.trim()
const time=(s:number)=>s.toFixed(1).replace('.',',')
const sign=(n:number)=>(n>0?'+':'')+time(n)
const mean=(arr:number[])=>arr.reduce((x,y)=>x+y,0)/arr.length
function readStudy():Study {
  try {
    const data=JSON.parse(sessionStorage.getItem(storeKey)||'null')
    if(Array.isArray(data?.attempts)&&data.attempts.length<=6&&data.changes?.length===3)return {...initial,...data}
  } catch { /* Continue without storage in private mode. */ }
  return initial
}

// Snapshot of titles, daily tasks and sample next steps from backend/catalogue.py.
// A fixed comparator, not a reconstruction of the partner's actual questionnaire.
const roles:[string,string,string][]=[
  ["Клиентский менеджер","помогать клиентам разобраться в услугах и сопровождать заявки","Попробуй ответить на обращение клиента и кратко записать результат в CRM."],
  ["Аналитик SQL и VBA","собирать отчёты и автоматизировать повторяющиеся расчёты","Проверь, получается ли собрать сводную таблицу и повторить расчёт в SQL."],
  ["Аналитик данных","искать закономерности в данных и объяснять выводы команде","Возьми небольшую таблицу, построй график и объясни одно изменение показателя."],
  ["Инженер данных","собирать и проверять данные из нескольких источников","Попробуй объединить две таблицы и проверить результат на пропуски и повторы."],
  ["Специалист Data Science","проверять гипотезы и сравнивать качество прогнозов","Выбери задачу прогноза и объясни, по какой метрике можно сравнить две модели."],
  ["DevOps-инженер","автоматизировать сборку и запуск приложений","Проверь, можешь ли ты описать воспроизводимый запуск учебного приложения."],
  ["Стажёр программы Headstart","согласовывать работу разных команд и вести проект","Составь короткий план проекта и договорись, кто отвечает за каждый этап."],
  ["Стажёр HR","общаться с кандидатами и выяснять, какой у них опыт","Подготовь три вопроса о реальном опыте кандидата для учебного собеседования."],
  ["Разработчик Java","разрабатывать и проверять серверные модули на Java","Попробуй написать небольшой сервис на Java и тест к нему."],
  ["Разработчик JavaScript","создавать интерактивные страницы по макетам","Сверстай форму и проверь её работу на узком экране и с клавиатуры."],
  ["Младший трейдер","наблюдать за финансовыми рынками и готовить обзоры","Сделай обзор одного показателя за месяц и отметь источники данных."],
  ["Аналитик сетевой безопасности","разбирать события информационной безопасности в сетевой инфраструктуре","Проверь, можешь ли ты объяснить, чем журнал событий отличается от отчёта об инциденте."],
  ["Стажёр Pentest","участвовать в оценке защищённости приложений под руководством наставника","Сравни требования к подготовке специалиста по оценке защищённости и аудитора."],
  ["Разработчик Python","создавать серверные сервисы и проверять их тестами","Попробуй написать на Python небольшую функцию обработки данных и тест к ней."],
  ["Тестировщик QA","находить дефекты и показывать команде, как их повторить","Опиши шаги, ожидаемый и фактический результат для ошибки в учебной форме."],
  ["Дизайнер интерфейсов","проверять удобство интерфейсов и улучшать их по отзывам","Собери прототип формы и посмотри, где пользователь останавливается."],
  ["Бизнес-аналитик","выяснять потребности людей и переводить их в требования к продукту","Проведи короткое интервью и сформулируй одно проверяемое требование."],
  ["Графический дизайнер","создавать графику и макеты для разных форматов","Собери два варианта баннера и поясни, как расставлены визуальные акценты."],
  ["Специалист дежурной смены","следить за работой сервисов и передавать сведения о сбоях команде","Попробуй оформить учебное сообщение о сбое сервиса для следующей смены."],
  ["Специалист по защите баз данных","анализировать права доступа к данным","Составь таблицу ответственности для трёх ролей в учебном проекте."],
  ["Специалист по кибербезопасности","участвовать в проверке соблюдения требований безопасности","Сопоставь обязанности аудитора и специалиста по работе с инцидентами."],
  ["Аналитик SOC","отслеживать события и готовить отчёты об инцидентах","Попробуй составить понятную хронологию событий по учебному журналу."],
  ["Стажёр клиентского сервиса","разбирать обращения и сопровождать клиентов на разных этапах","Составь понятное письмо о следующем шаге по заявке клиента."],
  ["Копирайтер","готовить тексты для сайта и социальных сетей","Напиши два варианта анонса одного события для разных аудиторий."],
  ["Кредитный инспектор","сопоставлять документы и финансовые показатели организаций","Составь список данных для анализа учебного примера отчётности."],
  ["Маркетолог","планировать кампании и анализировать отклик аудитории","Опиши аудиторию проекта, идею сообщения и один показатель результата."],
  ["Android-разработчик","создавать и проверять экраны мобильных приложений","Собери на Kotlin экран с двумя состояниями и проверь переход между ними."],
  ["iOS-разработчик","реализовывать пользовательские сценарии в приложениях для iOS","Собери на Swift простой экран из учебного макета."],
  ["Специалист по нагрузочному тестированию","моделировать нагрузку и оценивать стабильность сервисов","Сравни показатели времени ответа в двух учебных отчётах."],
  ["Стажёр юридического направления","сопоставлять условия документов и готовить проекты соглашений","На учебном договоре выдели стороны, обязательства и сроки."],
  ["Стажёр робототехники CPU","создавать программы для микроконтроллеров и датчиков","Попробуй обработать учебные показания датчика в симуляторе."],
  ["Стажёр робототехники GPU","сравнивать алгоритмы обработки изображений","Сопоставь точность и время работы двух алгоритмов на учебных данных."],
  ["Стажёр робототехники","объединять программные и механические части робототехнических систем","Опиши, как датчики и модули обмениваются данными в учебном симуляторе."],
  ["Ручной тестировщик","проверять пользовательские сценарии вручную","Составь чек-лист для трёх разных способов заполнить форму."],
  ["Системный аналитик","связывать потребности бизнеса с техническими спецификациями","Нарисуй схему обработки заявки и обозначь данные на каждом переходе."],
  ["Стажёр направления «Экономика и финансы»","проверять финансовые модели и сравнивать план с фактом","На учебном бюджете сравни расходы с планом и объясни отклонение."]
]
type Item=[string,[string,number[]][]]
const form:Item[]=[
  ['Чем тебе интереснее заниматься?',[
    ['Исследовать данные или финансы',[2,3,4,5,11,25,36]],
    ['Создавать программы и устройства',[6,9,10,14,27,28,31,32,33]],
    ['Проверять качество и безопасность',[12,13,15,19,20,21,22,29,34]],
    ['Работать с людьми и их задачами',[1,7,8,17,23,30,35]],
    ['Придумывать интерфейсы, тексты и рекламу',[16,18,24,26]],
  ]],
  ['Какой навык тебе хочется применить?',[
    ['Расчёты и работа с таблицами',[2,3,11,25,36]],
    ['Программирование и моделирование',[4,5,6,9,14,27,28,31,32,33]],
    ['Обсуждение задач и переговоры',[1,7,8,17,23,26]],
    ['Визуальная подача и работа с текстом',[10,16,18,24]],
    ['Внимательная проверка и поиск несоответствий',[12,13,15,19,20,21,22,29,30,34,35]],
  ]],
  ['Что ты хотел бы сделать для команды?',[
    ['Выявить причину изменений и оценить результат',[2,3,5,11,26,29,36]],
    ['Собрать работающую версию продукта',[9,10,14,16,27,28,31,32,33]],
    ['Выслушать людей и предложить решение',[1,7,8,17,23]],
    ['Проверить риски и качество работы',[12,13,15,20,21,22,25,30,34]],
    ['Настроить обмен данными или поддержку сервиса',[4,6,19,35]],
    ['Подготовить визуальные материалы или публикацию',[18,24]],
  ]],
  ['Какой результат хотелось бы показать после стажировки?',[
    ['Обоснованное решение о деньгах или рисках',[11,21,25,30,36]],
    ['Отчёт, модель или набор данных',[2,3,4,5,32]],
    ['Новый сервис, приложение или устройство',[9,10,14,27,28,31,33]],
    ['Проверенный и надёжный сервис',[6,12,13,15,19,20,22,29,34]],
    ['Решённую задачу клиента или команды',[1,7,8,17,23,35]],
    ['Дизайн, текст или рекламную кампанию',[16,18,24,26]],
  ]]
]
function Quiz({choose}:{choose:(s:string)=>void}){
  const [pos,step]=useState(0)
  const [answers,select]=useState<number[]>([])
  const head=useRef<HTMLHeadingElement>(null)
  useEffect(()=>{head.current?.focus({preventScroll:true});window.scrollTo(0,0)},[pos])
  const suggestions=roles.map(([role,job,first],i)=>({
    role,job,first,score:answers.reduce((score,choice,index)=>score+Number(form[index][1][choice][1].includes(i+1)),0)
  })).sort((a,b)=>b.score-a.score).slice(0,3)
  return <section className={'ux-panel'+(pos===form.length?' ux-results':'')}>
    {pos<form.length?<>
      <div className="ux-eyebrow">Вопрос {pos+1} из {form.length}</div>
      <h1 tabIndex={-1} ref={head}>{form[pos][0]}</h1>
      <form onSubmit={e=>{e.preventDefault();if(answers[pos]!=null)step(pos+1)}}>
        <div className="ux-options" role="radiogroup" aria-label="Выбери один вариант">
          {form[pos][1].map(([value],i)=><label key={value}>
            <input data-testid="ux-variant" type="radio" name="variant" value={i} checked={answers[pos]===i} required onChange={()=>{
              const copy=answers.slice(); copy[pos]=i;select(copy)
            }}/>{value}
          </label>)}
        </div>
        <div className="actions">
          <button type="submit" className="primary" data-testid="ux-next" disabled={answers[pos]==null}>{pos===form.length-1?'Показать направления':'Продолжить'}<ArrowRight/></button>
          {pos>0&&<button type="button" className="back" onClick={()=>step(pos-1)}><ArrowLeft/>Назад</button>}
        </div>
      </form>
    </>:<>
      <div className="ux-eyebrow">Итог опросника</div>
      <h1 tabIndex={-1} ref={head}>Сравни направления</h1>
      <p className="lead">Какая роль тебе ближе? Можно завершить без выбора.</p>
      <div className="ux-roles">
      {suggestions.map(({role,job,first})=><article key={role} className="ux-option">
        <h2>{role}</h2><p>Задача — {job}.</p><p>{first}</p>
        <button className="link" data-testid="ux-choose" onClick={()=>choose(role)}>Выбрать направление<ArrowRight size={18}/></button>
      </article>)}
      </div>
      <button className="back" onClick={()=>step(pos-1)}><ArrowLeft/>Вернуться к ответам</button>
    </>}
  </section>
}

function exportCSV({attempts,exclusions,setting}:Study){
  const rows=[
    ['Участник','Порядок','Этап','Способ','Статус','До остановки, с','До выбора, с','Роль','Причина','Следующий шаг','Самостоятельно','Осознанный выбор по самоотчёту','Удобство от 1 до 5','Отзыв','Экономия в полной паре, с','Причина исключения пары ведущим','Условия теста'],
    ...attempts.map((t,i)=>{
      const pair=attempts.filter(x=>x.person===t.person)
      const delta=pair.length===2&&pair.every(informed)&&!exclusions[t.person].trim()?difference(pair):null
      return [number(t.person),sequence(t.person).map(r=>label[r]).join(' → '),String(i%2+1),label[t.route],stopLabel[t.end],
        time(t.seconds), t.end==='choice'?time(t.seconds):'',t.role,t.reason,t.action,t.end==='choice'?(t.solo?'Да':'Нет'):'',
        informed(t)?'Да':'Нет',String(t.ease||''),t.note,i%2===1&&delta!==null?time(delta):'',exclusions[t.person],setting]
    })
  ]
  const quote=(s:string,n:number)=>{
    const str=s.replace(/[\u0000-\u001f]/g,' ')
    const protectedText=[7,8,9,13,15,16].includes(n)&&/^\s*[=+@-]/.test(str)?"'"+str:str
    return '"'+protectedText.replaceAll('"','""')+'"'
  }
  const csv='\uFEFF'+rows.map(row=>row.map(quote).join(';')).join('\r\n')
  const url=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}))
  const a=document.createElement('a');a.href=url;a.download='pulse-study.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),2000)
}
function difference(pair:Trial[]){
  return pair.find(t=>t.route==='form')!.seconds-pair.find(t=>t.route==='assistant')!.seconds
}

function Clock({started}:{started:number}){
  const [s,tick]=useState(0)
  useEffect(()=>{const id=setInterval(()=>tick(Math.floor((performance.now()-started)/1000)),250);return ()=>clearInterval(id)},[started])
  return <span className="ux-time"><Timer size={17}/>{Math.floor(s/60)}:{String(s%60).padStart(2,'0')}</span>
}

function Feedback({trial,save}:{trial:Trial,save:(t:Trial)=>void}){
  const [t,set]=useState(trial)
  const patch=(obj:Partial<Trial>)=>set(prev=>({...prev,...obj}))
  return <form className="ux-panel ux-feedback" onSubmit={e=>{e.preventDefault();save(t)}}>
    <div className="ux-eyebrow">{label[t.route]} · замер завершён</div>
    <h1>{t.role||stopLabel[t.end]}</h1>
    <p className="lead">Ответь своими словами, без имён и контактов.</p>
    <div className="stack">
      {t.end==='choice'&&<>
        <label className="field">Чем тебе подходит эта работа?
          <input name="ux-reason" autoComplete="off" maxLength={240} placeholder="Если пока не знаешь, оставь пустым" value={t.reason} onChange={e=>patch({reason:e.target.value})}/>
        </label>
        <label className="field">Что ты сделаешь в первую очередь?
          <input name="ux-action" autoComplete="off" maxLength={240} placeholder="Если пока не знаешь, оставь пустым" value={t.action} onChange={e=>patch({action:e.target.value})}/>
        </label>
        <label className="ux-check"><input type="checkbox" name="ux-solo" checked={t.solo} onChange={e=>patch({solo:e.target.checked})}/>Я выбрал направление без помощи ведущего</label>
      </>}
      <fieldset className="ux-scale">
        <legend>Насколько легко было сделать выбор?</legend>
        <div>{[1,2,3,4,5].map(i=><button type="button" aria-pressed={t.ease===i} key={i} onClick={()=>patch({ease:t.ease===i?0:i})}>{i}</button>)}</div>
        <small>1 — очень трудно, 5 — очень легко</small>
      </fieldset>
      <label className="field">Что помогло или помешало?
        <textarea name="ux-note" placeholder="Например, в какой момент хотелось попросить помощи" value={t.note} maxLength={400} rows={2} onChange={e=>patch({note:e.target.value})}/>
      </label>
    </div>
    <div className="actions"><button type="submit" className="primary" data-testid="ux-save">Сохранить результат<Check/></button></div>
  </form>
}

function Report({data,change}:{data:Study,change:(d:Study)=>void}){
  const groups=[0,1,2].map(n=>data.attempts.filter(t=>t.person===n)).filter(group=>group.length>0)
  const paired=groups.filter(g=>g.length===2&&g.every(informed)&&!data.exclusions[g[0].person].trim())
  const diffs=paired.map(difference)
  const averageFor=(route:Route)=>mean(paired.map(g=>g.find(x=>x.route===route)!.seconds))
  return <section className="ux-panel ux-report">
    <div className="ux-report-head">
    <div><div className="ux-eyebrow">Для ведущего</div>
    <h1>Протокол UX-теста</h1></div>
    <div className="ux-tools">
      <button className="primary" data-testid="ux-export" disabled={!data.attempts.length} onClick={()=>exportCSV(data)}><Download/>Таблица CSV</button>
      <button className="link" onClick={()=>window.print()}><Printer size={18}/>Печать / PDF</button>
    </div>
    </div>
    <div className="ux-report-data">
    <div className="ux-comparison"><h2>Сравнение времени</h2>
    {!groups.length?<p className="ux-callout">Пока нет замеров. Проведи тест с двумя или тремя добровольцами из других команд.</p>:<>
      <div className="ux-table"><table>
        <thead><tr>{['Код','Порядок','Опросник, с','Помощник, с','Разность, с'].map(c=><th key={c}>{c}</th>)}</tr></thead>
        <tbody>{groups.map(pair=><tr key={pair[0].person}>
          <td>{number(pair[0].person)}</td>
          <td>{pair[0].route==='form'?'О → П':'П → О'}</td>
          {(['form','assistant'] as Route[]).map(r=>{
            const t=pair.find(x=>x.route===r)
            return <td key={r}>{!t?'—':informed(t)?time(t.seconds):t.end==='choice'?'Без обоснования или с помощью':stopLabel[t.end]}</td>
          })}
          <td>{paired.includes(pair)?sign(difference(pair)):'—'}</td>
        </tr>)}</tbody>
      </table></div>
      <p className="ux-callout" data-testid="ux-summary">{paired.length<2?'Для среднего нужны минимум две полные пары. Сейчас их '+paired.length+'.':
        'Полных пар — '+paired.length+'. В среднем опросник занял '+time(averageFor('form'))+' с, помощник — '+time(averageFor('assistant'))+' с. Разность '+sign(mean(diffs))+' с.'}</p>
    </>}
    <details className="ux-method">
      <summary>Как считаем разницу</summary>
      <p>Каждый участник пробует оба способа. Считаем время от запуска задания до выбора, включая ожидание ответа. Регистрация и отзыв в замер не входят.</p>
      <p>Засчитываем самостоятельный выбор с причиной и первым шагом по самоотчёту. Ведущий проверяет ответы по протоколу.</p>
      <p>Время опросника (О) минус время помощника (П). Плюс означает экономию времени. Выводы относятся только к участникам теста. Первая попытка могла повлиять на вторую.</p>
    </details>
    </div>
    <div className="ux-change ux-setting">
      <strong>Условия теста</strong>
      <textarea aria-label="Условия теста" maxLength={400} rows={2} placeholder="Дата, версия, режим модели, устройство и сеть. Без имён и контактов." value={data.setting} onChange={e=>change({...data,setting:e.target.value})}/>
      <div className="ux-print">{data.setting||'Не указаны.'}</div>
    </div>
    </div>
    {groups.map(pair=><div key={pair[0].person} className="ux-notes">
      <h2>{number(pair[0].person)} · {sequence(pair[0].person).map(r=>label[r]).join(' → ')}</h2>
      <div className="ux-pair">{pair.map(t=><div key={t.route}>
        <strong>{label[t.route]} · {t.role||stopLabel[t.end]} · {time(t.seconds)} с до остановки</strong>
        <p>Удобство — {t.ease?t.ease+' из 5':'без оценки'}. {informed(t)?'Критерий выполнен по самоотчёту.':'Не включено в среднее.'}</p>
        {t.role&&<><p>Причина — {t.reason||'не указана'}. Самостоятельно — {t.solo?'да':'не подтверждено'}.</p><p>Первый шаг — {t.action||'не указан'}.</p></>}
        <p>Отзыв — {t.note||'нет отзыва'}.</p>
      </div>)}</div>
      {pair.length===2&&<div className="ux-change">
        <strong>Исключить пару при необходимости</strong>
        <textarea aria-label={'Причина исключения '+number(pair[0].person)} rows={2} maxLength={300} placeholder="Укажи причину для исключения из среднего. Оставь пустым, чтобы не исключать." value={data.exclusions[pair[0].person]} onChange={e=>{
          const exclusions=data.exclusions.slice();exclusions[pair[0].person]=e.target.value;change({...data,exclusions})
        }}/>
        <div className="ux-print">{data.exclusions[pair[0].person].trim()?'Причина исключения — '+data.exclusions[pair[0].person]:'Исключений ведущим нет.'}</div>
      </div>}
    </div>)}
    <h2>Три улучшения</h2>
    <p>Укажи код участника, наблюдение, правку и способ проверки. Ниже — гипотезы до теста.</p>
    <div className="ux-ideas">{ideas.map((idea,i)=><div className="ux-change" key={i}>
      <strong>{i+1}. Гипотеза</strong> {idea}
      <textarea aria-label={'Наблюдение и решение '+(i+1)} value={data.changes[i]} maxLength={520} rows={2} placeholder="Код участника, наблюдение, изменение, как проверить" onChange={e=>{
        const changes=data.changes.slice();changes[i]=e.target.value;change({...data,changes})
      }}/>
      <div className="ux-print">{data.changes[i]||'Наблюдение пока не зафиксировано.'}</div>
    </div>)}</div>
  </section>
}

export default function UxStudy({renderAssistant}:Props){
  const [data,change]=useState<Study>(readStudy)
  const [screen,setScreen]=useState<Screen>('welcome')
  const [privacy,consent]=useState(false)
  const [trial,feedback]=useState<Trial|null>(null)
  const [memory,warning]=useState(false)
  const [ask,confirm]=useState<'all'|'current'|null>(null)
  const timer=useRef<number|null>(null)
  const idx=data.attempts.length,person=Math.floor(idx/2),second=idx%2===1,done=idx===6
  const route=sequence(person)[idx%2]
  useEffect(()=>{
    try{
      if(data.attempts.length||data.changes.some(Boolean)||data.setting.trim())sessionStorage.setItem(storeKey,JSON.stringify(data))
      else sessionStorage.removeItem(storeKey)
    } catch {warning(true)}
  },[data])
  useEffect(()=>{
    window.scrollTo(0,0)
    if(screen!=='task') document.title='Пульс · Считаем выгоду'
    if(screen!=='task'&&screen!=='feedback') return
    const warn=(e:BeforeUnloadEvent)=>{e.preventDefault();e.returnValue=true}
    window.addEventListener('beforeunload',warn)
    return ()=>window.removeEventListener('beforeunload',warn)
  },[screen])
  function begin(){
    timer.current=performance.now()
    setScreen('task')
  }
  function stop(end:Stop,role=''){
    if(timer.current===null)return
    const seconds=Math.round((performance.now()-timer.current)/100)/10
    timer.current=null
    feedback({person,route,seconds,end,role,reason:'',action:'',solo:false,ease:0,note:''})
    setScreen('feedback')
  }
  function save(t:Trial){
    change({...data,attempts:[...data.attempts,t]})
    feedback(null)
    consent(false)
    setScreen(second?'welcome':'ready')
  }
  function cancel(){
    timer.current=null
    if(ask==='all')change(initial)
    else change({...data,attempts:data.attempts.filter(t=>t.person!==person)})
    feedback(null);consent(false);confirm(null);setScreen('welcome')
  }
  const task=screen==='task',report=screen==='report',home=screen==='welcome'
  const test=<><div className="ux-eyebrow">{number(person)} · попытка {second?2:1} из 2</div>
    <h1>{second?'Теперь второй способ':'Какое направление выбрать?'}</h1>
    <p className="lead">Представь, что ищешь первую стажировку. Найди подходящую роль и нажми «Выбрать направление». Затем объясни свой выбор и назови первый шаг.</p>
    <p>Отвечай в своём темпе, без имён и контактов. Можно закончить без выбора.</p>
    <div className="ux-callout">{label[route]} · Таймер запустится по кнопке ниже.</div>
    <div className="actions"><button type="button" className="primary" data-testid="ux-start" onClick={begin}>Начать замер<ArrowRight/></button></div></>
  return <div className="ux-study">
    <div className="ux-bar">
      <div className="ux-row">
        <div className="ux-indicator">{task?<><strong>{number(person)} · {second?2:1}/2</strong> {label[route]}<Clock started={timer.current!}/></>:<><img src="/mark.svg" width="32" height="32" alt=""/><strong>Пульс</strong><span>UX-тест</span></>}</div>
        {home?<button type="button" className="link" data-testid="ux-report" onClick={()=>setScreen('report')}><ClipboardCheck size={18}/>Протокол</button>
        :report?<button className="link" onClick={()=>{confirm(null);setScreen('welcome')}}><ArrowLeft size={18}/>К началу</button>
        :<div className="ux-tools">
            {task&&<button className="minor" onClick={()=>stop('undecided')}>Без выбора</button>}
            {task&&<button className="minor" onClick={()=>stop('error')}>Сбой</button>}
            <button type="button" className="minor" onClick={()=>confirm('current')}>Выйти из теста</button>
          </div>}
      </div>
    </div>
    {memory&&<div className="ux-warn" role="status">Браузер не сохраняет замеры. Выгрузи протокол до обновления страницы.</div>}
    {ask&&<div className="ux-warn" role="alert">
      {ask==='all'?'Удалить все замеры и записи ведущего?':'Выйти и удалить обе попытки этого участника?'}
      <button className="link" onClick={cancel}>Да, удалить</button>
      <button className="minor" onClick={()=>confirm(null)}>Отмена</button>
    </div>}
    {home&&<section className="ux-panel">
      <div className="ux-eyebrow">Считаем выгоду · {Math.floor(idx/2)} из 3 участников</div>
      <h1>{done?'Все три участника прошли тест':second?'Осталась вторая попытка':'Два способа выбрать профессию'}</h1>
      {done?<><p className="lead">Открой протокол, проверь ответы и выгрузи таблицу замеров. Перед закрытием вкладки сохрани протокол в PDF.</p>
        <button className="primary" onClick={()=>setScreen('report')}>Открыть протокол<ArrowRight/></button></>:<>
        <p className="lead">{second?'Продолжай только с тем же участником. Для нового добровольца сначала удали незавершённую пару.':'Приглашаем двух или трёх добровольцев из других команд. Каждый пройдёт опросник и беседу с помощником. Порядок чередуется.'}</p>
        <p>Участие добровольное. Не указывай имена и контакты. Сервер обрабатывает ответы беседы. Вкладка хранит код участника, время, выбор, причину, первый шаг, оценку и отзыв. Ведущий может выгрузить анонимные результаты.</p>
        <label className="ux-check"><input type="checkbox" data-testid="ux-consent" checked={privacy} onChange={e=>consent(e.target.checked)}/>Я из другой команды и согласен участвовать. Знаю, что могу выйти и удалить свои попытки.</label>
        <div className="actions">
          <button type="button" className="primary" data-testid="ux-ready" disabled={!privacy} onClick={()=>setScreen('ready')}>{second?'Продолжить':'Получить задание'}<ArrowRight/></button>
          {second&&<button className="minor" onClick={()=>confirm('current')}>Удалить незавершённую пару</button>}
        </div></>}
      <p className="ux-muted">Без регистрации · замеры доступны до закрытия вкладки</p>
    </section>}
    {screen==='ready'&&<section className="ux-panel">{test}</section>}
    {task&&(route==='form'?<Quiz choose={role=>stop('choice',role)}/>:renderAssistant(role=>stop('choice',role)))}
    {screen==='feedback'&&trial&&<Feedback trial={trial} save={save}/>}
    {report&&<><Report data={data} change={change}/><div className="ux-bottom">
      <button type="button" className="back" onClick={()=>{confirm(null);setScreen('welcome')}}><ArrowLeft/>К началу</button>
      <button type="button" className="minor" onClick={()=>{confirm('all');window.scrollTo(0,0)}}><RotateCcw/>Удалить замеры</button>
    </div></>}
  </div>
}
