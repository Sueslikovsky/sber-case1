import {demoStudent,demoReady} from './demoStudent'
import {createRoot} from 'react-dom/client'
import '@fontsource-variable/onest'
import App from './App'
import './styles.css'
import './career.css'
import UxStudy from './UxStudy'
import Embedded from './Embedded'
import {HRPanel} from './Cabinet'
import './Mentor.css'
import './gallery.css'
import './road.css'
import './monument.css'
import './clarity.css'
import './onboarding-fixes.css'
import './Insight.css'
import {lazy,Suspense} from 'react'

const MiniApp=lazy(()=>import('./MiniApp'))
const Method=lazy(()=>import('./Method'))

const params=new URLSearchParams(location.search)
const content=demoStudent&&!demoReady()?<main className="demoExpired"><h1>Нужна новая тестовая анкета</h1>
  <p>Войди с тестовым ключом и нажми «Добавить тестового студента».</p>
  <a href="/hr">К кабинету работодателя</a></main>:/^\/(?:hr|admin)\/?$/.test(location.pathname)?<HRPanel/>:/^\/tg\/?$/.test(location.pathname)?<MiniApp/>:location.pathname==='/embed'?<Embedded/>:
  /^\/method\/?$/.test(location.pathname)?<Method/>:params.get('study')==='1'?<UxStudy renderAssistant={onChoice=><App embedded onChoice={onChoice}/>}/>:
  <App embedded={params.get('assistant')==='1'}/>
createRoot(document.getElementById('root')!).render(<Suspense fallback={<p role="status">Загружаем…</p>}>{content}</Suspense>)
