import {useEffect,useRef,useState} from 'react'
import {Check,ChevronDown} from 'lucide-react'

const name=(n:string)=>n==='Выпускник'?'Учёба завершена':n.endsWith('класс')?n:n?n+' курс':'Выбери курс'
export default function Course({value,onChange,school=false}:{value:string,onChange:(s:string)=>void,school?:boolean}){
 const years=school?['5 класс','6 класс','7 класс','8 класс','9 класс','10 класс','11 класс']:['1','2','3','4','5','6']
 const ref=useRef<HTMLButtonElement>(null)
 const [open,toggle]=useState(false)
 const [up,setUp]=useState(false)
 const [index,focus]=useState(0)
 function show(){
    const b=ref.current!.getBoundingClientRect()
    setUp(innerHeight-b.bottom<300&&b.top>innerHeight-b.bottom)
    focus(Math.max(0,years.indexOf(value)))
    toggle(true)
 }
 function pick(n:number){onChange(years[n]);toggle(false);ref.current?.focus()}
 useEffect(()=>{
   if(open)document.getElementById('course-'+index)?.scrollIntoView({block:'nearest'})
 },[index,open])
 return <div className="field course" onBlur={e=>{if(!e.currentTarget.contains(e.relatedTarget))toggle(false)}}>
    <span id="course-label">{school?'Класс':'Курс'}</span>
    <button ref={ref} id="course" role="combobox" className={value?'':'placeholder'} aria-labelledby="course-label" aria-expanded={open}
     aria-controls="course-options" aria-activedescendant={open?'course-'+index:undefined} type="button" aria-required="true"
     onClick={()=>open?toggle(false):show()} onKeyDown={e=>{
       if(e.key==='Escape'||e.key==='Tab'){toggle(false);return}
       if(e.key==='ArrowDown'||e.key==='ArrowUp'){e.preventDefault();if(!open)show();else focus(i=>(i+(e.key==='ArrowDown'?1:years.length-1))%years.length)}
       if(open&&[' ','Enter','Home','End'].includes(e.key)){e.preventDefault();if(e.key==='Home')focus(0);else if(e.key==='End')focus(years.length-1);else pick(index)}
       if(!school&&/^[1-6]$/.test(e.key))pick(Number(e.key)-1)
     }}>
     {school&&!value?'Выбери класс':name(value)}<ChevronDown size={18}/>
    </button>
    {open&&<div role="listbox" id="course-options" aria-labelledby="course-label" className={'courses'+(up?' above':'')}>
      {years.map((n,i)=><div id={'course-'+i} key={n} role="option" aria-selected={value===n} className={index===i?'hot':''}
       onMouseDown={e=>e.preventDefault()} onMouseEnter={()=>focus(i)} onClick={()=>pick(i)}>
        {name(n)}{n===value&&<Check size={17}/>}
      </div>)}
    </div>}
 </div>
}
