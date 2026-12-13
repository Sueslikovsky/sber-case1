import {demoHeaders} from './demoStudent'
import {useEffect, useRef, useState} from 'react'
import {FileSpreadsheet} from 'lucide-react'

type Scores = {logic:number, numeric:number}
const template = 'data:text/csv;charset=utf-8,' + encodeURIComponent('\uFEFFЛогика;Числа\r\n;\r\n')

export default function ScoresImport({onApply}:{onApply:(value:Scores)=>void}){
  const [scores, setScores] = useState<Scores|null>(null)
  const [status, setStatus] = useState('')
  const [busy, setBusy] = useState(false)
  const current = useRef<AbortController|null>(null)
  useEffect(()=>()=>current.current?.abort(),[])

  async function read(file:File){
    const extension = file.name.split('.').pop()?.toLowerCase()
    setScores(null)
    if(extension!=='csv' && extension!=='xlsx'){
      setStatus('Нужен файл CSV или XLSX.')
      return
    }
    if(file.size>256*1024 || !file.size){
      setStatus('Выбери непустой файл до 256 КБ.')
      return
    }
    const controller = new AbortController()
    current.current?.abort()
    current.current=controller
    setBusy(true)
    setStatus('')
    try{
      const res = await fetch('/api/v1/scores/import?format='+extension,{
        method:'POST', headers:{...demoHeaders(),'Content-Type':'application/octet-stream'}, body:file,
        signal:AbortSignal.any([controller.signal,AbortSignal.timeout(15000)])
      })
      const data = await res.json()
      if(!res.ok){
        setStatus(typeof data.detail==='string' ? data.detail : 'Проверь формат файла и баллы.')
        return
      }
      setScores(data)
      setStatus('Логика '+data.logic+' из 10 · Числа '+data.numeric+' из 12')
    }catch{
      if(!controller.signal.aborted)setStatus('Не удалось прочитать файл. Проверь подключение и повтори попытку.')
    }finally{
      if(!controller.signal.aborted)setBusy(false)
    }
  }

  return <details className="mResume">
    <summary><FileSpreadsheet size={17}/>Добавить результаты тестов</summary>
    <p>Понадобятся только твои итоговые баллы в CSV или XLSX до 256 КБ. Оставь два столбца и одну строку данных без имени, заданий и формул.</p>
    <p><a className="link" href={template} download="pulse-scores.csv">Скачать шаблон CSV</a></p>
    <p>Впиши баллы во вторую строку. Логика от 0 до 10, числа от 0 до 12. Файл разбирается на сервере без сохранения и передачи модели.</p>
    <label className="mPicker">{busy?'Проверяем…':'Выбрать файл'}
      <input type="file" aria-label="Результаты тестов" accept=".xlsx,.csv" disabled={busy}
        onChange={event=>{const file=event.target.files?.[0];event.target.value='';if(file)void read(file)}}/>
    </label>
    <p role="status">{status}</p>
    {scores && <button className="link" type="button" onClick={()=>{
      onApply(scores)
      setScores(null)
      setStatus('Результаты учтены в профиле.')
    }}>Учесть баллы</button>}
  </details>
}
