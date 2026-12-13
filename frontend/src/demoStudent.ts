// This tab receives a short-lived student pass, never the employer key.
const storage='pulse.demo.access'
export const demoStudent=location.pathname==='/'&&new URLSearchParams(location.search).get('hr-demo')==='1'
export function demoReady(){
  try{
    const access=sessionStorage.getItem(storage)??''
    return /^\d{10}\.[a-f0-9]{64}$/.test(access)&&Number(access.split('.')[0])*1000>Date.now()
  }catch{return false}
}
export function demoHeaders():Record<string,string>{
  if(!demoStudent)return {}
  const access=sessionStorage.getItem(storage)
  if(!access)throw Error('Открой тестовую анкету из кабинета работодателя.')
  return {'X-Pulse-Demo-Student':access}
}
export async function openDemoStudent(token:string){
  const tab=window.open('about:blank','_blank')
  if(!tab)throw Error('Разреши открытие вкладок для Пульса и повтори попытку.')
  try{
    tab.opener=null
    // A window opened from HR otherwise inherits the original tab’s sessionStorage.
    tab.sessionStorage.clear()
    const r=await fetch('/api/v1/cabinet/hr/demo-student',{method:'POST',
      headers:{Authorization:'Bearer '+token},cache:'no-store',redirect:'error',signal:AbortSignal.timeout(10000)})
    if(!r.ok)throw Error('Не удалось создать тестовую анкету. Проверь тестовый ключ.')
    const {access}=await r.json()
    if(!access||tab.closed)throw Error('Открой тестовую анкету ещё раз.')
    tab.sessionStorage.setItem(storage,access)
    tab.location.replace('/?hr-demo=1')
  }catch(e){tab.close();throw e}
}
