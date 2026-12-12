import {useEffect,useState} from 'react'
import {ArrowRight,LogOut} from 'lucide-react'
import {request,useAction} from './Cabinet'
import {SubscriptionList} from './CareerLife'
import {Logo} from './GalleryUI'

export default function MiniApp(){
 const [draft,input]=useState('')
 const [profile,set]=useState<{key:string,minor:boolean}>()
 const {busy,run,feedback}=useAction()
 useEffect(()=>{document.title='Пульс · Мои подписки'},[])
 return <main className="miniPulse">
   <div><Logo/>{profile&&<button className="softAction" onClick={()=>set(undefined)}><LogOut size={15}/>Выйти</button>}</div>
   <section>
    <h1>Мои подписки</h1>
    {profile?<SubscriptionList token={profile.key} restricted={profile.minor}/>:<form onSubmit={e=>{e.preventDefault()
      if(!draft.trim())return
      void run(async()=>{
       const me=await request<{minor:boolean,locked?:boolean}>('/me',draft.trim())
       if(me.locked)throw Error('Для входа сначала подтверди согласие в кабинете на сайте.')
       set({key:draft.trim(),minor:me.minor});input('')
      })
    }}>
      <label className="field">Ключ кабинета<input type="password" aria-label="Ключ кабинета" autoComplete="off" maxLength={140} placeholder="Вставь ключ с сайта" disabled={busy} value={draft} onChange={e=>input(e.target.value)}/></label>
      {feedback}
      <button className="gPrimary" disabled={!draft.trim()||busy}>Войти <ArrowRight size={17}/></button>
      <a href="/">Создать кабинет на сайте</a>
      <small>Ключ используется только в этом окне. Не отправляй его в чат.</small>
    </form>}
   </section>
 </main>
}
