import {demoStudent,demoHeaders} from './demoStudent'
import {conversation,updateMeter} from './sessionMetrics'
export type Mode = 'local' | 'gigachat' | 'qwen'
export type Item={id:string,title:string,url:string,kind:string,description:string,skill:string}
export type Scene={daypart?:string,skill?:string,prompt:string,choices:{text:string,feedback:string,correct:boolean}[]}
export type Axis={id:string,label:string,value:number,evidence:string,source:string}
export type ScheduleEvent={id:string,title:string,description:string,label:string,source:string,url:string,start:string,end:string,
  document_required?:boolean,document_label?:string}
export type Track=Role&{methodVersion?:number,mentorNote?:string,attempt?:number[],advice:string,skills:{name:string,status:string,evidence:string,practice?:string,selfReport?:string}[],steps:(Item&{week?:number,due?:string})[],scene:Scene[],
  event?:ScheduleEvent|null,event_reason?:string,hours?:number,paused?:boolean,gaps?:string[],communication?:number,exercise?:string,school?:string,
  school_area?:string,continuation?:Item[],lab?:{score:number,total:number,advice:string}}
export type Plan={signature:string,engine:Mode,tracks:Track[],event:ScheduleEvent|null,version?:number,methodVersion?:number,
  portrait?:{artSeed?:string,signals:string[],grade?:string,minor?:boolean,axes?:Axis[],tests:{logic?:number,numeric?:number}}}
export type Dialogue={engine?:Mode,fallback?:boolean,role:'user'|'assistant',text:string}
export type Journey={plan:Plan,admission?:Record<string,string>,legacyVisual?:string,selected?:string,done:Record<string,string[]>,played:Record<string,number[]>,history?:Record<string,Dialogue[]>,openChat?:boolean}
export type Answer = {id:string, question:string, text:string}
export type Question = {id:string, text:string, examples:string[]}
export type Fact = {id:string,label:string,value:string,source:string}
export type Role = {id:string,title:string,why:string,next:string}
export type Survey = {mode:Mode,question:Question|null,profile:Fact[],roles:Role[],insights?:Fact[]}
export type Profile = {
  stage?:'student'|'school'|'graduate',minor?:boolean,guardian?:boolean,sber?:boolean,
  firstName:string, lastName:string,email:string,
  university:string,area:string,year:string,tests:boolean,project?:string,results?:{logic?:number,numeric?:number}
}

export const empty:Profile = { firstName:'',lastName:'',email:'',university:'',area:'',year:'',tests:false }
export const sample:Profile = {...empty,firstName:'Анна',lastName:'Смирнова',email:'anna@example.org',university:'Уральский федеральный университет',area:'Бизнес-информатика',year:'3',tests:true,project:'Сводные таблицы в Excel для студенческого проекта'}
// Учитываем готовый проект после выбора интересов. Переход «Назад» идёт только по реальным вопросам.
export function withProject(p:Profile,answers:Answer[]){
  if(!p.project||!answers.some(a=>a.id==='interest')||answers.some(a=>a.id==='experience'))return answers
  const project={id:'experience',question:'Какой опыт из профиля стоит учесть?',text:p.project}
  const i=answers.findIndex(a=>a.id==='behavior'||a.id==='values')
  return i<0?[...answers,project]:[...answers.slice(0,i),project,...answers.slice(i)]
}
export type Step = 'contact'|'education'|'chat'|'review'|'results'
export type Session = {step:Step,rating?:number,person:Profile,answers:Answer[],survey:Survey|null,draft:string,forward?:Answer[],journey?:Journey,restored?:boolean}
export const initial:Session={step:'contact',person:empty,answers:[],survey:null,draft:''}
const key=demoStudent?'pulse.demo.gallery.v1':'pulse.gallery.v1'
export function restore():Session{
  try {
    const data=JSON.parse(sessionStorage.getItem(key) || 'null')
    if(!data || !Array.isArray(data.answers) || !data.person || !['contact','education','chat','review','results'].includes(data.step))return initial
    if(data.step==='chat'&&!data.survey?.question)return initial
    if(['review','results'].includes(data.step)&&!data.journey?.plan?.signature)return initial
    if(['review','results'].includes(data.step)&&!data.survey?.profile?.length&&!(data.restored&&data.step==='results'))return initial
    // Older drafts may contain fields removed from registration. Keep only the current profile.
    const {stage,minor,guardian,sber,area,year,tests,project,results}=data.person
    data.person={...empty,stage,minor,guardian,sber,area,year,tests,project,results}
    // Older, ungraded scenes were signed without correct flags and need a fresh plan.
    if(data.journey && data.journey.plan.tracks.some((t:Track)=>t.scene.some(m=>m.choices.some(c=>typeof c.correct!=='boolean')))){
      return initial
    }
    if(data.journey&&!data.journey.plan.portrait?.artSeed&&!data.journey.legacyVisual){
      // Give unsigned visual settings to old drafts without changing their signed plan.
      const bytes=crypto.getRandomValues(new Uint8Array(12))
      data.journey.legacyVisual=Array.from(bytes,n=>n.toString(16).padStart(2,'0')).join('')
    }
    return data
  } catch {return initial}
}
// Keep private free text out of browser drafts. Signed plans must remain byte-for-byte unchanged.
export function sensitive(text:string){
  return /@|(?:\d[\s().+-]*){7}|паспорт|снилс|меня зовут|мой телефон|адрес проживания|инвалид|диагноз|здоровь|(?:^|[\s,])овз(?:$|[\s,.])|незряч|слабовидящ|глухой|слабослышащ|заболел|болею|эпилепс|диабет|сдвг|аутизм|на коляске|дцп/i.test(text)
}
export function stash(s:Session){
  try {
    if(s===initial){sessionStorage.removeItem(key);return}
    const safe=(s:string)=>sensitive(s)?'[скрыто]':s
    const redact=(a:Answer)=>({...a,text:safe(a.text)})
    const person={...s.person,area:safe(s.person.area),project:s.person.project&&safe(s.person.project)}
    sessionStorage.setItem(key,JSON.stringify({...s,person,draft:sensitive(s.draft)?'':s.draft,
       answers:s.answers.map(redact),forward:s.forward?.map(redact)}))
  } catch {/* При запрете хранения продолжаем в памяти. */}
}
function payload(p:Profile,answers:Answer[],finish=false){
  // В интервью передаются только учебные данные и ответы. Контакты остаются на устройстве.
  return {
    education:{area:p.area.trim(),year:p.year},...(p.minor===undefined?{}:{minor:p.minor}),
    answers:withProject(p,answers).map(({id,question,text})=>({id,question,text})),
    ...(p.results?{tests:p.results}:p.tests?{tests:{logic:8,numeric:9}}:{}),
    finish
  }
}
async function post(path:string,body:unknown,artSeed?:string){
  const res=await fetch(path,{method:'POST',headers:{...demoHeaders(),'Content-Type':'application/json','X-Pulse-Session':conversation(),
    ...(document.documentElement.hasAttribute('data-simple')?{'X-Pulse-Simple':'1'}:{}),
    ...(artSeed&&/^[0-9a-f]{24}$/.test(artSeed)?{'X-Pulse-Art-Seed':artSeed}:{})},body:JSON.stringify(body),signal:AbortSignal.timeout(35000)})
  updateMeter(res)
  return res
}
export async function makePlan(p:Profile,answers:Answer[],artSeed?:string):Promise<Plan>{
  const res=await post('/api/v1/plan',payload(p,answers,true),artSeed)
  if(!res.ok)throw Error((await res.json().catch(()=>({}))).detail || 'Не удалось собрать карту. Попробуй ещё раз.')
  return res.json()
}
export async function planRequest<T>(action:string,plan:Plan,track_id:string,done:string[],extra:Record<string,unknown>={}):Promise<T>{
  const res=await post('/api/v1/plan/'+action,{plan,track_id,done,...extra})
  if(!res.ok){
    const {detail}=await res.json().catch(()=>({}))
    throw Error(typeof detail==='string'?detail:res.status===422?'Проверь вопрос или обнови подбор.':'Не удалось выполнить запрос. Повтори попытку.')
  }
  return res.json()
}
export type FileKind='map.pdf'|'next.ics'|'map.pptx'|'resume.pdf'
export type CalendarLinks=Partial<Record<'outlook'|'office'|'google',string>>
export class StaleCalendarError extends Error {}
export async function calendarLinks(plan:Plan,track_id:string,done:string[],signal:AbortSignal):Promise<CalendarLinks>{
  const res=await fetch('/api/v1/exports/calendar-links',{
    method:'POST',headers:{...demoHeaders(),'Content-Type':'application/json'},body:JSON.stringify({plan,track_id,done}),signal
  })
  if(res.status===409)throw new StaleCalendarError()
  if(!res.ok)throw Error('Не удалось получить ссылки на календари.')
  return res.json()
}
export async function exportFile(plan:Plan,track_id:string,done:string[],type:FileKind,played?:number[],program_id?:string){
  const res=await post('/api/v1/exports/'+type,{plan,track_id,done,...(type==='resume.pdf'?{played}:{} ),...(program_id&&type.startsWith('map.')?{program_id}:{})})
  if(!res.ok)throw Error(res.status===409?'Карта устарела. Обнови подбор.':'Не удалось скачать файл. Повтори попытку.')
  return res.blob()
}
export async function download(plan:Plan,track_id:string,done:string[],type:FileKind,played?:number[],program_id?:string){
  const url=URL.createObjectURL(await exportFile(plan,track_id,done,type,played,program_id))
  const link=document.createElement('a')
  link.href=url;link.download='pulse-'+type
  document.body.append(link);link.click();link.remove()
  setTimeout(()=>URL.revokeObjectURL(url),60000)
}
export async function interview(p:Profile,answers:Answer[],finish=false):Promise<Survey>{
  const response=await post('/api/interview',payload(p,answers,finish))
  if(!response.ok){
    const detail=(await response.json().catch(()=>({}))).detail
    throw Error(response.status===422&&typeof detail==='string'?detail:'Помощник временно недоступен. Попробуй ещё раз.')
  }
  const r:Survey=await response.json()
  if(!r.question&&!r.profile?.length) throw Error('Нет данных для профиля. Попробуй ещё раз.')
  return r
}
