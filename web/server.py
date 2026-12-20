import codecs, json, os, subprocess, threading, time, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

CMD = ["java", "-Dfile.encoding=UTF-8", "-cp", "app.jar:lib/*", "iscteiul.ista.App"]
MAX_SESSIONS = 10
IDLE_SECONDS = 900
sessions = {}
sess_lock = threading.Lock()
buf_lock = threading.Lock()

PAGE = r"""<!doctype html><html lang="pt"><head><meta charset="utf-8">
<title>Battleship Game</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
body{background:#111;color:#0f0;font-family:monospace;margin:1rem}
#out{white-space:pre-wrap;min-height:60vh}
input{width:70%;background:#000;color:#0f0;border:1px solid #0f0;font-family:monospace;padding:.4rem}
button{padding:.4rem 1rem}
</style></head><body>
<h2>Battleship Game</h2>
<pre id="out"></pre>
<input id="in" autofocus autocomplete="off"> <button id="go">Enviar</button>
<script>
let sid=null, since=0;
const out=document.getElementById('out'), inp=document.getElementById('in');
async function start(){
  const r=await fetch('/start',{method:'POST'}); const j=await r.json();
  if(j.sid){sid=j.sid; poll();} else {out.textContent='Servidor ocupado. Tente mais tarde.';}
}
async function poll(){
  try{
    const r=await fetch('/out?sid='+sid+'&since='+since); const j=await r.json();
    if(j.text){out.textContent+=j.text; window.scrollTo(0,document.body.scrollHeight);}
    since=j.next;
    if(!j.alive && !j.text){out.textContent+='\n[Jogo terminado. Atualize a página para recomeçar.]'; return;}
  }catch(e){}
  setTimeout(poll,500);
}
async function send(){
  const t=inp.value; inp.value=''; out.textContent+='> '+t+'\n';
  await fetch('/send?sid='+sid,{method:'POST',body:t});
}
document.getElementById('go').onclick=send;
inp.addEventListener('keydown',e=>{if(e.key==='Enter')send();});
start();
</script></body></html>"""


class Session:
    def __init__(self):
        self.proc = subprocess.Popen(CMD, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, bufsize=0)
        self.buf = ""
        self.last = time.time()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        dec = codecs.getincrementaldecoder("utf-8")("replace")
        while True:
            chunk = os.read(self.proc.stdout.fileno(), 4096)
            if not chunk:
                break
            text = dec.decode(chunk)
            with buf_lock:
                self.buf += text

    def send(self, text):
        self.last = time.time()
        try:
            self.proc.stdin.write((text + "\n").encode("utf-8"))
            self.proc.stdin.flush()
        except (BrokenPipeError, OSError):
            pass

    def read(self, since):
        self.last = time.time()
        with buf_lock:
            return self.buf[since:], len(self.buf)


def reap():
    now = time.time()
    with sess_lock:
        for sid, s in list(sessions.items()):
            if s.proc.poll() is not None or now - s.last > IDLE_SECONDS:
                s.proc.kill()
                del sessions[sid]


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj).encode(), "application/json")

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path == "/":
            self._send(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
        elif u.path == "/out":
            s = sessions.get(q.get("sid", [""])[0])
            if not s:
                return self._json({"error": "sessao"}, 404)
            text, nxt = s.read(int(q.get("since", ["0"])[0]))
            self._json({"text": text, "next": nxt, "alive": s.proc.poll() is None})
        else:
            self._send(404, b"not found", "text/plain")

    def do_POST(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path == "/start":
            reap()
            with sess_lock:
                if len(sessions) >= MAX_SESSIONS:
                    return self._json({"error": "cheio"}, 503)
                sid = uuid.uuid4().hex
                sessions[sid] = Session()
            self._json({"sid": sid})
        elif u.path == "/send":
            s = sessions.get(q.get("sid", [""])[0])
            if not s:
                return self._json({"error": "sessao"}, 404)
            n = int(self.headers.get("Content-Length", "0"))
            s.send(self.rfile.read(n).decode("utf-8", "replace").strip())
            self._json({"ok": True})
        else:
            self._send(404, b"not found", "text/plain")

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8080"))
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()