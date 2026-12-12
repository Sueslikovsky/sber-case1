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
import {lazy,Suspense} from 'react'

const MiniApp=lazy(()=>import('./MiniApp'))

const params=new URLSearchParams(location.search)
const content=/^\/(?:hr|admin)\/?$/.test(location.pathname)?<HRPanel/>:/^\/tg\/?$/.test(location.pathname)?<MiniApp/>:location.pathname==='/embed'?<Embedded/>:
  params.get('study')==='1'?<UxStudy renderAssistant={onChoice=><App embedded onChoice={onChoice}/>}/>:
  <App embedded={params.get('assistant')==='1'}/>
createRoot(document.getElementById('root')!).render(<Suspense fallback={<p role="status">Загружаем…</p>}>{content}</Suspense>)
