// The offline shell lives in the installed worker itself. No response data is stored.
const offline = `<!doctype html>
<html lang="ru"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#f4f5f2"><title>Пульс · Нет связи</title>
<style>
body{margin:0;background:#f4f5f2;color:#141d1b;font:17px/1.5 system-ui,sans-serif}
main{max-width:29rem;margin:auto;padding:clamp(2rem,18vh,12rem) 1.5rem 2rem}
header{display:flex;align-items:center;gap:.45rem;font-size:1.55rem;font-weight:720;letter-spacing:-.04em}
h1{font-size:clamp(1.8rem,5vw,2.4rem);line-height:1.1;letter-spacing:-.04em;margin:2.4rem 0 1rem}
p{color:#485b52;margin:0 0 1.65rem;max-width:39ch}
a{display:inline-block;background:#087745;color:white;padding:.85rem 1.25rem;border-radius:1rem;text-decoration:none;font-weight:600}
a:focus-visible{outline:3px solid #196acb;outline-offset:4px}
</style></head>
<body><main>
<header><svg viewBox="0 0 42 42" width="38" height="38" fill="none" stroke="#087745" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
<path d="M4 23A17 17 0 1 0 29 6M22 4A17 17 0 0 0 6 14" stroke-width="4.3"/>
<path d="M5 23H13L17 14L22 28L27 17L38 8" stroke-width="3.6"/></svg>Пульс</header>
<h1>Нет связи с сервером</h1>
<p>Для диалога и карты нужна сеть. Проверь подключение и попробуй ещё раз.</p>
<a href="/">Повторить попытку</a>
</main></body></html>`

self.addEventListener('install', event => event.waitUntil(self.skipWaiting()))
self.addEventListener('activate', event => event.waitUntil(self.clients.claim()))
self.addEventListener('fetch', event => {
  const {request} = event
  if (request.method !== 'GET' || request.mode !== 'navigate' || request.destination !== 'document') return
  const url = new URL(request.url)
  if (url.origin !== self.location.origin || url.search || !['/', '/index.html'].includes(url.pathname)) return
  event.respondWith(loadHome(request))
})

async function loadHome(request) {
  try {
    const response = await fetch(request, {cache:'no-store'})
    if (response.status < 500) return response
  } catch {
    // A cold start without a connection still gets a minimal, non-personal shell.
  }
  return new Response(offline, {headers:{
    'Content-Type':'text/html; charset=utf-8',
    'Cache-Control':'no-store',
    'Content-Security-Policy':"default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'self'; base-uri 'none'"
  }})
}
