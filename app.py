from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import os, json, threading, uuid, time, webbrowser, sys
import workflow as w
port=int(os.getenv('RFQ_PORT','8765'))
addr=f'127.0.0.1:{port}'
notice=''
def scan():
    global notice
    folder=w.ROOT/'inbox'
    for p in ('inbox','archive','errors'): (w.ROOT/p).mkdir(exist_ok=True,parents=True)
    for f in sorted(folder.glob('*.eml')):
        if f.is_symlink() or not f.is_file(): continue
        try:
            if time.time()-f.stat().st_mtime<1: continue
            with f.open('rb') as fp: note=w.ingest(fp.read(512001))
            target='archive'
        except Exception:
            note='无法读取，请查看 errors 文件夹'
            target='errors'
        f.rename(w.ROOT/target/(uuid.uuid4().hex+'.eml'))
        notice=note
def watch():
    global notice
    while True:
        try: scan()
        except Exception: notice='目录访问异常，请检查写入权限'
        time.sleep(1)
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def out(self,b,mime='application/json',file=None,code=200):
        self.send_response(code)
        self.send_header('Content-Type',mime)
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('X-Frame-Options','DENY')
        if file:self.send_header('Content-Disposition','attachment; filename="'+file+'"')
        self.send_header('Content-Length',str(len(b)))
        self.end_headers()
        self.wfile.write(b)
    def do_GET(self):
        if self.headers.get('Host')!=addr:return self.send_error(403)
        if self.path=='/':return self.out((w.BASE/'index.html').read_bytes(),'text/html; charset=utf-8')
        if self.path=='/list':return self.out(json.dumps(dict(rows=w.rows(),notice=notice,ai=os.getenv('RFQ_AI')=='1')).encode())
        if self.path=='/export':return self.out(w.report(),'text/csv; charset=utf-8','rfq.csv')
        self.send_error(404)
    def do_POST(self):
        if self.headers.get('Host')!=addr or self.headers.get('Origin')!='http://'+addr or self.headers.get('X-Desk')!='1':return self.send_error(403)
        try:
            n=int(self.headers.get('Content-Length','0'))
            if n<1 or n>512000:raise ValueError()
            raw=self.rfile.read(n)
            if self.path=='/demo':
                x=json.loads(raw)
                if not w.re.fullmatch('[0-9a-f]{16}',x['run']) or x['step'] not in [1,2,3]:raise ValueError()
                b=(w.BASE/'samples'/('0%d.eml'%x['step'])).read_bytes().replace(b'<b20-',b'<'+x['run'].encode()+b'-b20-')
                msg=w.ingest(b,True)
            elif self.path=='/upload':msg=w.ingest(raw)
            elif self.path=='/release':
                i=int(raw)
                return self.out(w.release(i),'message/rfc822',f'reply-{i}.eml')
            else:return self.send_error(404)
            self.out(msg.encode(),'text/plain; charset=utf-8')
        except Exception:
            self.out('操作已停止，请核对邮件、最新版本及价表。'.encode(),'text/plain; charset=utf-8',code=400)
if __name__=='__main__':
    os.umask(0o077)
    server=ThreadingHTTPServer(('127.0.0.1',port),Handler)
    threading.Thread(target=watch,daemon=True).start()
    print('http://'+addr,' | ',w.ROOT/'inbox',flush=True)
    if '--no-browser' not in sys.argv:webbrowser.open('http://'+addr)
    server.serve_forever()
