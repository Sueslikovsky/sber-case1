// Standalone integration, no dependencies and no access to the host's session store.
(() => {
 const server=new URL(document.currentScript.src).origin
 window.PulseAssistant={
   mount(element,{profile={},onChoice=()=>{}}={}){
     if(!(element instanceof HTMLElement))throw new Error('Требуется элемент для помощника')
     const frame=document.createElement('iframe')
     frame.title='Карьерный помощник'
     frame.allow='microphone '+server
     frame.style.cssText='display:block;width:100%;height:100%;min-height:570px;border:0;background:#fff'
     frame.src=server+'/embed?origin='+encodeURIComponent(location.origin)
     const listen=e=>{
       if(e.origin!==server||e.source!==frame.contentWindow||e.data?.version!==1)return
       if(e.data.type==='pulse:ready'){
         const {area,year,project,logic,numeric,minor}=profile
         frame.contentWindow.postMessage({type:'pulse:init',profile:{area,year,project,logic,numeric,...(typeof minor==='boolean'?{minor}:{})}},server)
       }
       if(e.data.type==='pulse:chosen')onChoice({roleId:e.data.roleId,title:e.data.title,materialIds:e.data.materialIds})
     }
     window.addEventListener('message',listen)
     element.append(frame)
     return {destroy(){window.removeEventListener('message',listen);frame.remove()}}
   }
 }
})()
