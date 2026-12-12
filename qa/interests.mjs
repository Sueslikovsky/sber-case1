import {launchBrowser} from './browser.mjs';
import assert from 'node:assert/strict';
import {makeSession,url} from './checks.mjs';
const browser=await launchBrowser();
try{
for (const width of [1440,390]){
const {context,page:p,calls,capture,checkResults}=await makeSession(browser,{width,height:840,name:'interest-'+width});
const id=n=>p.getByTestId(n), btn=n=>p.getByRole('button',{name:n,exact:true});
await p.goto(url.href);
if(width===1440){
  await id('demo').click();
  assert.equal(await id('adult').getAttribute('aria-pressed'),'true');
}else{
  await id('stage-graduate').click();
  assert.equal(await p.getByRole('combobox').count(),0);
  await id('adult').click();
}
await id('next').click();
const example=id('example').first();
await example.waitFor();
assert.equal(calls.length,1);
assert.equal(calls[0].education.year,width===1440?'3':'Выпускник');
const answer=(await example.innerText()).trim();
await example.click();
await id('interest-deck').waitFor();
assert.equal(calls.length,2,'A quick answer must be submitted once');
assert.equal(calls[1].answers[0].text,answer);
await id('interest-deck').click();
const card=p.locator('.idCard');
await card.waitFor();
const box=await card.boundingBox();
await p.mouse.move(box.x+85,box.y+55);
await p.mouse.down();
await p.mouse.move(box.x+185,box.y+55,{steps:10});
await p.mouse.up();
await p.getByText('Выбрано · 1',{exact:true}).waitFor();
await p.keyboard.press('ArrowLeft');
await btn('К предыдущей').click();
await btn('Подходит').click();
for(let i=0;i<8;i++)await btn('Пропустить').click();
const edit=p.getByLabel('Ответ об интересах');
const choice=await edit.inputValue();
assert(choice.includes('данные')&&choice.includes('интерфейсы'));
assert((await p.locator('.idBody').evaluate(el=>el.scrollWidth-el.clientWidth))<2);
await edit.fill('Хочу работать с данными');
await btn('Перенести в ответ').click();
assert.equal(await p.getByLabel('Твой ответ',{exact:true}).inputValue(),'Хочу работать с данными');
await id('interest-deck').click();await btn('Сначала').click();
for(let i=0;i<10;i++)await btn('Пропустить').click();
assert(await btn('Перенести в ответ').isDisabled());
await p.keyboard.press('Escape');
await p.locator('.idDialog').waitFor({state:'detached'});
assert.equal(await p.getByLabel('Твой ответ',{exact:true}).inputValue(),'Хочу работать с данными');
assert.equal(calls.length,2,'Closing interest cards should not submit an answer');
await capture('interests-draft');
await id('send').click();
await id('interest-deck').waitFor({state:'detached'});
await p.locator('main[aria-busy="false"]').waitFor();
assert.equal(calls.length,3);
assert.equal(calls[2].answers.find(a=>a.id==='interest').text,'Хочу работать с данными');
assert.equal(calls[2].answers.some(a=>a.id==='experience'),width===1440);
await checkResults({cleanFailure:true});await context.close();
}}finally{await browser.close()}
