import sys,subprocess,time
from playwright.sync_api import sync_playwright
city=sys.argv[3] if len(sys.argv)>3 else 'karachi'
w,h=map(int,(sys.argv[2] if len(sys.argv)>2 else '960x540').split('x'))
srv=subprocess.Popen(['python3','-m','http.server','8765','--bind','127.0.0.1'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL);time.sleep(1)
try:
  with sync_playwright() as p:
    b=p.chromium.launch(args=['--use-angle=swiftshader','--enable-unsafe-swiftshader','--ignore-gpu-blocklist'])
    for s in sys.argv[1].split(','):
        pg=b.new_page(viewport={'width':w,'height':h});pg.on('console',lambda m:print(m.type,m.text[:900]));pg.on('pageerror',lambda e:print('ERR',e))
        t=time.time();pg.goto(f'http://127.0.0.1:8765/index.html?city={city}&shot={s}')
        pg.wait_for_function("document.title=='ready'",timeout=280000)
        pg.screenshot(path=f'out_{city}_{s}.png',timeout=200000);print(s,round(time.time()-t,1));pg.close()
finally: srv.terminate()
