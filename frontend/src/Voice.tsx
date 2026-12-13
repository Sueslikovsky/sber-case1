import {useEffect, useRef, useState} from 'react'
import {Mic, Square} from 'lucide-react'
import './Voice.css'

type Props = {onText: (value: string) => void; onActive:(value:boolean)=>void; disabled: boolean}
type Phase = 'idle' | 'permission' | 'recording' | 'decoding' | 'offer'
type BrowserSpeech = {
  lang: string
  onresult: (event: {results: ArrayLike<ArrayLike<{transcript: string}>>}) => void
  onerror: (event: {error: string}) => void
  onend: () => void
  start: () => void
  stop: () => void
  abort: () => void
}
type SpeechWindow = Window & {
  SpeechRecognition?: new () => BrowserSpeech
  webkitSpeechRecognition?: new () => BrowserSpeech
}

const route = '/api/v1/voice'
const maxSeconds = 30
const rate = 16000
const speechWindow = window as SpeechWindow
const BrowserEngine = speechWindow.SpeechRecognition ?? speechWindow.webkitSpeechRecognition
let warmed = false

// The browser decodes its own recording and resamples to mono PCM16.
async function pcm16(blob: Blob) {
  const audio = await new OfflineAudioContext(1, 1, rate).decodeAudioData(await blob.arrayBuffer())
  const samples = audio.getChannelData(0).subarray(0, rate * maxSeconds)
  if (audio.numberOfChannels > 1) {
    const right = audio.getChannelData(1)
    for (let i=0; i<samples.length; ++i) samples[i]=(samples[i]+right[i])/2
  }
  const pcm = new DataView(new ArrayBuffer(samples.length * 2))
  for (let i = 0; i < samples.length; i++) {
    pcm.setInt16(i * 2, Math.round(Math.max(-1, Math.min(1, samples[i])) * 32767), true)
  }
  return pcm.buffer
}

export default function Voice({onText, onActive, disabled}: Props) {
  const [phase, setPhase] = useState<Phase>('idle')
  const [message, setMessage] = useState('')
  const [elapsed, setElapsed] = useState(0)
  const [external, setExternal] = useState(false)
  const [model, setModel] = useState('')
  const callback = useRef(onText)
  callback.current = onText
  const stop = useRef<() => void>(() => {})
  const cancel = useRef<() => void>(() => {})
  const current = useRef<AbortController | null>(null)
  const recording = phase === 'recording'
  const local = ['127.0.0.1', 'localhost', '[::1]'].includes(location.hostname)

  useEffect(() => {
    if (!local || warmed) return
    // Warm the model once per page. Consume the response before the next navigation.
    warmed = true
    fetch(route + '/status', {redirect:'error', signal:AbortSignal.timeout(12000)})
      .then(r=>r.json()).catch(()=>{ warmed=false })
  }, [local])

  useEffect(() => {
    const leave = () => {
      cancel.current()
      setPhase('idle')
      setMessage('')
    }
    if (disabled) leave()
    window.addEventListener('pagehide', leave)
    return () => {
      window.removeEventListener('pagehide', leave)
      cancel.current()
    }
  }, [disabled])

  async function start(browser = false) {
    if (disabled || current.current) return
    const controller = new AbortController()
    const {signal} = controller
    current.current = controller
    onActive(true)
    let stream: MediaStream | undefined
    let speech: BrowserSpeech | undefined
    let timer = 0
    let limit = 0
    let active = true
    function release() {
      clearInterval(timer)
      clearTimeout(limit)
      stream?.getTracks().forEach(track => track.stop())
    }
    function dispose() {
      if (!active) return
      active = false
      controller.abort()
      release()
      speech?.abort()
      current.current = null
      onActive(false)
    }
    cancel.current = dispose
    function finish(message: string, offer = false) {
      if (!active) return
      dispose()
      setMessage(message)
      setPhase(offer && BrowserEngine ? 'offer' : 'idle')
    }
    function done(text: string) {
      if (!active) return
      if (!text.trim()) return finish('Не удалось расслышать. Попробуй ещё раз или напиши ответ.')
      callback.current(text.trim())
      finish('Текст в черновике. Проверь его перед отправкой.')
    }
    function fail(error: unknown) {
      const code = error instanceof DOMException ? error.name : error
      if (code === 'NotAllowedError' || code === 'not-allowed') {
        finish('Нет доступа к микрофону. Разреши его в настройках сайта или напиши ответ.')
      } else if (code === 'NotFoundError' || code === 'audio-capture') {
        finish('Микрофон не найден. Подключи его или напиши ответ.')
      } else {
        finish('Не удалось распознать речь. Попробуй ещё раз или напиши ответ.')
      }
    }
    function listen(end: () => void) {
      setPhase('recording')
      setElapsed(0)
      const started = Date.now()
      timer = window.setInterval(() => setElapsed(Math.floor((Date.now() - started) / 1000)), 500)
      stop.current = () => {
        if (!active) return
        clearInterval(timer)
        clearTimeout(limit)
        setPhase('decoding')
        limit = window.setTimeout(() => finish('Нет ответа. Попробуй ещё раз.'), 45000)
        end()
      }
      limit = window.setTimeout(stop.current, maxSeconds * 1000)
    }
    setMessage('')
    setExternal(browser)
    setPhase('permission')
    try {
      if (browser && BrowserEngine) {
        speech = new BrowserEngine()
        speech.lang = 'ru-RU'
        speech.onresult = e => done(e.results[0]?.[0]?.transcript ?? '')
        speech.onerror = e => fail(e.error)
        speech.onend = () => finish('Не удалось расслышать. Попробуй ещё раз.')
        speech.start()
        listen(() => speech?.stop())
        return
      }
      if (!local || !navigator.mediaDevices?.getUserMedia || !window.MediaRecorder || !window.OfflineAudioContext) {
        return finish('Локальная диктовка недоступна на этом устройстве.', true)
      }
      const status = await fetch(route + '/status', {signal: AbortSignal.any([signal, AbortSignal.timeout(12000)]), redirect:'error'})
        .then(r => r.ok ? r.json() : null).catch(() => null)
      if (!active) return
      if (!status?.available) return finish('Локальная диктовка недоступна.', true)
      setModel(status.engine === 'gigaam-v4' ? 'GigaAM' : 'Vosk')
      stream = await navigator.mediaDevices.getUserMedia({audio: {
        channelCount: 1, noiseSuppression: true, echoCancellation: true, autoGainControl: true
      }, video: false})
      if (!active) return release()
      const recorder = new MediaRecorder(stream)
      const chunks: Blob[] = []
      recorder.ondataavailable = event => { if (active && event.data.size) chunks.push(event.data) }
      recorder.onerror = fail
      recorder.onstop = async () => {
        if (!active) return
        release()
        setPhase('decoding')
        try {
          const body = await pcm16(new Blob(chunks, {type: recorder.mimeType}))
          if (body.byteLength < rate / 2) return finish('Запись слишком короткая. Попробуй ещё раз.')
          const response = await fetch(route + '/transcribe', {
            method: 'POST', headers: {'Content-Type': 'application/octet-stream'}, body,
            redirect: 'error', signal: AbortSignal.any([signal, AbortSignal.timeout(45000)])
          })
          if (!response.ok) return finish('Не удалось распознать запись. Попробуй ещё раз.')
          const result = await response.json()
          if (active) done(result.text)
        } catch (error) { fail(error) }
      }
      recorder.start()
      listen(() => { if (recorder.state === 'recording') recorder.stop() })
    } catch (error) { fail(error) }
  }

  const hint = phase === 'permission' ? 'Проверяем доступ к диктовке…'
    : recording ? (external ? 'Браузер слушает' : 'Слушаю · ' + model)
    : phase === 'decoding' ? 'Распознаю речь…' : message
  const label = recording ? 'Остановить запись' : 'Продиктовать ответ'
  return <>
    <button className="voiceButton" type="button" aria-label={label} title={label} data-testid="voice"
      disabled={disabled || phase === 'decoding' || phase === 'permission'}
      aria-pressed={recording} onClick={() => recording ? stop.current() : start()}>
      {recording ? <Square size={16} fill="currentColor"/> : <Mic size={19}/>}
      <span>{recording ? 'Стоп' : 'Голосом'}</span>
    </button>
    {hint && <div className="voiceNotice" data-testid="voice-notice">
      <span><span role="status">{hint}</span>{recording && ' · ' + elapsed + ' / 30 с'}</span>
      {phase === 'offer' && <>
        <span>Браузер может передать запись своему поставщику для распознавания речи.</span>
        <button type="button" aria-label="Разрешить диктовку через браузер" disabled={disabled} onClick={() => start(true)}>Диктовать в браузере</button>
      </>}
      {phase !== 'idle' && <button type="button" onClick={() => {
        cancel.current()
        setMessage('')
        setPhase('idle')
      }}>Отмена</button>}
    </div>}
  </>
}
