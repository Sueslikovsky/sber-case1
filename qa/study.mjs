// Runs in a disposable browser context. Synthetic trials never become research data.
import {strict as assert} from 'node:assert'
import {createRequire} from 'node:module'
import {fileURLToPath} from 'node:url'
import {launchBrowser} from './browser.mjs'
import {url} from './checks.mjs'

const isolated=process.argv.includes('--isolated')
const address=new URL('?study=1',url)
const browser=await launchBrowser()
const context=await browser.newContext({locale:'ru-RU',reducedMotion:'reduce',serviceWorkers:'block',viewport:{width:1366,height:768}})
try {
  const page=await context.newPage()
  page.setDefaultTimeout(7500)
  const errors=[]
  page.on('pageerror',err=>errors.push(err.message))
  if(isolated){
    const root=fileURLToPath(new URL('../frontend/',import.meta.url))
    const {build}=createRequire(root+'package.json')('esbuild')
    const bundle=await build({
      bundle:true,write:false,jsx:'automatic',outfile:'study.js',
      stdin:{contents:`
        import {createRoot} from 'react-dom/client'
        import UxStudy from './src/UxStudy'
        import './src/styles.css'
        createRoot(document.getElementById('root')).render(
          <UxStudy renderAssistant={finish=><button data-testid="stub" onClick={()=>finish('Аналитик данных')}>Выбрать направление</button>}/>
        )
      `,loader:'tsx',resolveDir:root}
    })
    const code=ext=>bundle.outputFiles.find(file=>file.path.endsWith(ext)).text
    await page.route('**/*',route=>{
      if(route.request().resourceType()!=='document')return route.abort()
      return route.fulfill({contentType:'text/html',body:`<!doctype html><meta charset="utf-8"><style>${code('.css')}</style><div id="root"></div><script>${code('.js')}</script>`})
    })
  }else{
    const health=await context.request.get(new URL('/api/health',address).href)
    assert(['local','qwen'].includes((await health.json()).mode),'Run offline, without external services.')
  }
  const by=id=>page.getByTestId(id)
  const click=async id=>by(id).first().click()
  const exact=name=>page.getByRole('button',{name,exact:true})
  const checkWidth=async()=>assert(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1))
  await page.goto(address.href)
  await click('ux-report')
  assert(await by('ux-export').isDisabled())
  await exact('К началу').first().click()
  assert(await by('ux-ready').isDisabled())
  for(let n=0;n<6;n++){
    const form=[0,3,4].includes(n)
    if(n===4)await page.setViewportSize({width:360,height:800})
    if(n%2===0){
      await by('ux-consent').check()
      await click('ux-ready')
    }
    await click('ux-start')
    await checkWidth()
    if(n===4){
      await exact('Без выбора').click()
    }else if(n===5){
      await exact('Сбой').click()
    }else{
      if(form){
        for(let i=0;i<4;i++){
          await by('ux-variant').nth(i).check()
          await click('ux-next')
        }
        assert.equal(await by('ux-choose').count(),3)
        await click('ux-choose')
      }else if(isolated){
        await click('stub')
      }else{
        for(let i=0;i<12;i++){
          await page.locator('[data-testid="review"],[data-testid="example"]').first().waitFor()
          if(await by('review').isVisible())break
          const [res] = await Promise.all([page.waitForResponse(r=>r.url().endsWith('/api/interview')&&r.request().method()==='POST'),click('example')])
          assert.equal(res.status(),200)
          await page.locator('main.gMain[aria-busy="false"]').waitFor({timeout:45000})
        }
        await click('match-5')
    await click('confirm')
        await by('results').waitFor()
        assert((await by('choose').count())>=2)
        await click('choose')
      }
      await page.locator('input[name=ux-reason]').fill('Только автоматическая проверка')
      await page.locator('input[name=ux-action]').fill('Проверить выгрузку')
      await page.locator('input[name=ux-solo]').check()
      await exact('4').click()
    }
    await page.locator('textarea[name=ux-note]').fill('=QA; "кавычки"')
    await checkWidth()
    await click('ux-save')
  }
  await page.reload()
  await click('ux-report')
  await checkWidth()
  assert.match(await by('ux-summary').innerText(),/Полных пар — 2/)
  const exclude=page.getByLabel('Причина исключения У1')
  await exclude.fill('QA')
  assert.match(await by('ux-summary').innerText(),/Сейчас их 1/)
  await exclude.fill('')
  assert.match(await by('ux-summary').innerText(),/Полных пар — 2/)
  // Inspect bytes before the OS download so that no mock table is left on disk.
  await page.evaluate(()=>{
    const make=URL.createObjectURL.bind(URL)
    URL.createObjectURL=file=>{window.qaCsv=file.text();return make(file)}
    HTMLAnchorElement.prototype.click=function(){window.qaName=this.download}
  })
  await click('ux-export')
  const content=await page.evaluate(()=>window.qaCsv)
  assert.equal(await page.evaluate(()=>window.qaName),'pulse-study.csv')
  assert.equal(content.split('\r\n').length,7)
  assert(content.includes("'=QA; \"\"кавычки\"\""))
  assert(content.includes('Без выбора')&&content.includes('Технический сбой'))
  await exact('Удалить замеры').click()
  await exact('Да, удалить').click()
  await click('ux-report')
  assert(await by('ux-export').isDisabled())
  assert.deepEqual(errors,[])
  console.log('PASS study',isolated?'isolated':'integrated','AB/BA/AB, feedback, incomplete pairs, CSV and reset. Synthetic sessions discarded.')
}finally{
  await context.close()
  await browser.close()
}
