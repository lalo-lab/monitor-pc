"""Monitor PC: responde SOLO cuando la app lo pide. No envía nada por su cuenta ni mide en segundo plano.
python servidor.py            -> escucha en el puerto 8765 (red local) y muestra la clave para la app
Clave en %USERPROFILE%\\.monitorpc\\clave.txt. Solo acepta IPs de la red local y peticiones con la clave."""
import ctypes, ipaddress, json, os, re, secrets, shutil, subprocess, time, urllib.request
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import progreso

PUERTO = 8765
VERSION = '1.1'
CFG = Path.home() / '.monitorpc'; CFG.mkdir(exist_ok=True)
F_CLAVE = CFG / 'clave.txt'
if not F_CLAVE.exists(): F_CLAVE.write_text(secrets.token_hex(4).upper())
CLAVE = F_CLAVE.read_text().strip()
PROY = Path.home() / '.claude' / 'projects'
SIN_VENTANA = 0x08000000


def corre(cmd, t=8):
    try: return subprocess.run(cmd, capture_output=True, text=True, timeout=t, creationflags=SIN_VENTANA, encoding='utf-8', errors='replace').stdout
    except Exception: return ''


# ---------- CPU y RAM (API de Windows, sin instalar nada) ----------
class FT(ctypes.Structure): _fields_ = [('lo', wintypes.DWORD), ('hi', wintypes.DWORD)]
class MEM(ctypes.Structure):
    _fields_ = [('len', wintypes.DWORD), ('load', wintypes.DWORD), ('total', ctypes.c_ulonglong), ('libre', ctypes.c_ulonglong),
                ('pt', ctypes.c_ulonglong), ('pl', ctypes.c_ulonglong), ('vt', ctypes.c_ulonglong), ('vl', ctypes.c_ulonglong), ('ex', ctypes.c_ulonglong)]


def tiempos():
    i, k, u = FT(), FT(), FT(); ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(i), ctypes.byref(k), ctypes.byref(u))
    v = lambda f: (f.hi << 32) | f.lo
    return v(i), v(k) + v(u)


ULT = {'cpu': tiempos(), 'proc': {}, 't': time.time()}


def cpu():
    a, b = ULT['cpu'], tiempos(); ULT['cpu'] = b
    ocio, tot = b[0] - a[0], b[1] - a[1]
    return round(100 * (1 - ocio / tot), 1) if tot > 0 else 0.0


def ram():
    m = MEM(); m.len = ctypes.sizeof(MEM); ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return {'usada_gb': round((m.total - m.libre) / 2**30, 1), 'total_gb': round(m.total / 2**30, 1), 'pct': m.load}


def gpu():
    s = corre(['nvidia-smi', '--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw,fan.speed',
               '--format=csv,noheader,nounits'])
    try:
        n, u, mu, mt, te, p, f = [x.strip() for x in s.splitlines()[0].split(',')]
        num = lambda x: float(x) if re.match(r'^[\d.]+$', x) else None
        return {'nombre': n, 'pct': num(u), 'vram_gb': round(num(mu) / 1024, 1), 'vram_total_gb': round(num(mt) / 1024, 1),
                'temp': num(te), 'vatios': num(p), 'ventilador': num(f)}
    except Exception: return None


def discos():
    r = []
    for d in 'CDEF':
        try: u = shutil.disk_usage(f'{d}:\\'); r.append({'unidad': d, 'libre_gb': round(u.free / 2**30), 'total_gb': round(u.total / 2**30)})
        except Exception: pass
    return r


# ---------- procesos y a qué proyecto pertenecen ----------
ETIQ = [(r'comfyui.*main\.py', 'ComfyUI (imágenes/video IA)'), (r'voz_clon', 'Voz clonada (VoxCPM)'), (r'voz_elige|elige_fino|oye_voces|faster_whisper|verifica\.py', 'Whisper (revisa voz)'),
        (r'blender', 'Blender'), (r'llama-server', 'LLM local'), (r'ffmpeg', 'ffmpeg (montaje)'), (r'wan_i2v', 'Wan (animación)'),
        (r'flux\.py', 'Flux (imágenes)'), (r'video\d*\.py', 'Montaje de video'), (r'claude\.exe', 'Claude')]


def proyecto(cl):
    if not cl: return ''
    m = re.search(r'proyectos[\\/]+([\w\-]+)', cl, re.I)
    if m: return m.group(1)
    m = re.search(r'C:[\\/]+Claude[\\/]+([\w\-]+)', cl, re.I)
    return m.group(1) if m else ''


SH = {'t': 0, 'idx': {}}


def indice_sh():
    """Dónde está cada script .sh de C:\\Claude (se lanzan con ruta relativa). Se rehace cada 5 min, solo al pedirlo."""
    if time.time() - SH['t'] > 300:
        idx = {}
        for f in Path('C:/Claude').rglob('*.sh'):
            if re.search(r'herramientas|venv|node_modules|_revision|\\.git', str(f), re.I): continue
            try: idx.setdefault(f.stem, []).append((f.stat().st_mtime, f.parent))
            except Exception: pass
        SH['idx'] = {k: [d for _, d in sorted(v, reverse=True)] for k, v in idx.items()}; SH['t'] = time.time()
    return SH['idx']


def script_de(cl):
    m = re.search(r'([\w\-]+)\.sh\b', cl or '')
    if not m or 'snapshot-bash' in cl: return None
    nom = m.group(1); m2 = re.search(r'([A-Za-z]:[\\/][^ "]*|/[a-z]/[^ "]*)[\\/]' + re.escape(nom) + r'\.sh', cl)
    if m2: d = Path(re.sub(r'^/([a-z])/', lambda x: x.group(1).upper() + ':/', m2.group(1)))
    else:
        cand = indice_sh().get(nom, []); d = cand[0] if cand else None
    return nom, d


def procesos():
    s = corre(['powershell', '-NoProfile', '-c', 'Get-CimInstance Win32_Process | Select ProcessId,ParentProcessId,Name,CommandLine,WorkingSetSize,KernelModeTime,UserModeTime,CreationDate | ConvertTo-Json -Compress'], 15)
    try: lst = json.loads(s)
    except Exception: return [], []
    ahora, ncpu = time.time(), os.cpu_count() or 1
    dt = max(ahora - ULT['t'], 0.5); prev = ULT['proc']; nuevo = {}; res = []
    padre = {p['ProcessId']: p.get('ParentProcessId') for p in lst}
    porpid = {p['ProcessId']: p for p in lst}
    scr = {}
    for p in lst:
        if (p.get('Name') or '').lower() in ('bash.exe', 'sh.exe'):
            x = script_de(p.get('CommandLine')); 
            if x: scr[p['ProcessId']] = x

    def cadena(pid):
        for _ in range(12):
            if pid in scr: return pid
            pid = padre.get(pid)
            if not pid or pid not in porpid: return None
        return None
    for p in lst:
        pid = p['ProcessId']
        if pid in (0, 4): continue
        t = ((p.get('KernelModeTime') or 0) + (p.get('UserModeTime') or 0)) / 1e7
        nuevo[pid] = t
        pc = max(0.0, (t - prev[pid]) / dt / ncpu * 100) if pid in prev else 0.0
        cl = p.get('CommandLine') or ''
        et = next((e for rx, e in ETIQ if re.search(rx, cl + ' ' + (p.get('Name') or ''), re.I)), '')
        c = cadena(pid); proy = proyecto(cl)
        if c and not proy: proy = proyecto(str(scr[c][1])) or (scr[c][1].name if scr[c][1] else '')
        res.append({'pid': pid, 'nombre': p.get('Name') or '', 'cpu': round(pc, 1), 'ram_mb': round((p.get('WorkingSetSize') or 0) / 2**20),
                    'tarea': et, 'proyecto': proy, 'cl': cl, 'cadena': c})
    ULT['proc'], ULT['t'], ULT['lista'] = nuevo, ahora, lst
    return res, scr


def cadenas(procs, scr):
    """Cadenas .sh en marcha: proyecto, paso actual (proceso hijo) y última línea de su log."""
    r, vistos = [], set()
    for pid, (nom, d) in scr.items():
        if (nom, str(d)) in vistos: continue
        vistos.add((nom, str(d)))
        linea = ''
        if d and d.is_dir():
            logs = sorted(d.glob(nom + '*.log'), key=lambda f: f.stat().st_mtime, reverse=True)
            if not logs: logs = sorted(d.glob('*.log'), key=lambda f: f.stat().st_mtime, reverse=True)
            if logs:
                try: linea = ([x for x in logs[0].read_text(encoding='utf-8', errors='replace').splitlines() if x.strip()] or [''])[-1][:160]
                except Exception: pass
        pasos = sorted({p['tarea'] for p in procs if p['cadena'] in scr and scr[p['cadena']][0] == nom and p['tarea']})
        r.append({'script': nom + '.sh', 'proyecto': (proyecto(str(d)) or d.name) if d else '', 'paso': ', '.join(pasos), 'ultima_linea': linea})
    return r


def comfy(procs):
    try:
        q = json.load(urllib.request.urlopen('http://127.0.0.1:8188/queue', timeout=1.5))
    except Exception: return None
    pref = ''
    for it in q.get('queue_running', []):
        for n in it[2].values():
            if n.get('class_type') in ('SaveImage', 'SaveVideo'): pref = n['inputs'].get('filename_prefix', '')
    proy = next((p['proyecto'] for p in procs if pref and pref in p['cl']), '')
    return {'en_curso': len(q.get('queue_running', [])), 'en_cola': len(q.get('queue_pending', [])), 'trabajo': pref, 'proyecto': proy}


def sesiones():
    """Conversaciones de Claude con actividad en los últimos 30 min (por la fecha de su archivo)."""
    r, ahora = [], time.time()
    if not PROY.exists(): return r
    for f in PROY.glob('*/*.jsonl'):
        try: m = f.stat().st_mtime
        except Exception: continue
        if ahora - m > 1800: continue
        tit = ''
        t = f.with_suffix('') / 'custom-title.json'
        if t.exists():
            try: tit = json.loads(t.read_text(encoding='utf-8')).get('customTitle', '')
            except Exception: pass
        carpeta = f.parent.name.split('-')[-1] if f.parent.name.startswith('C--Claude') else f.parent.name[:24]
        r.append({'titulo': tit or '(sin título)', 'carpeta': carpeta, 'hace_s': int(ahora - m)})
    return sorted(r, key=lambda x: x['hace_s'])


def trabajos_seguro():
    try: return progreso.trabajos(ULT.get('lista', []), script_de, ETIQ, proyecto)
    except Exception: return []


def estado():
    procs, scr = procesos()
    top = sorted(procs, key=lambda p: (p['cpu'], p['ram_mb']), reverse=True)[:8]
    tareas = {}
    for p in procs:
        if p['tarea'] and p['tarea'] != 'Claude':
            k = (p['tarea'], p['proyecto']); a = tareas.setdefault(k, {'tarea': k[0], 'proyecto': k[1], 'cpu': 0, 'ram_mb': 0})
            a['cpu'] = round(a['cpu'] + p['cpu'], 1); a['ram_mb'] += p['ram_mb']
    top = [{k: v for k, v in p.items() if k not in ('cl', 'cadena')} for p in top]
    return {'version': VERSION, 'hora': time.strftime('%H:%M:%S'), 'cpu': cpu(), 'ram': ram(), 'gpu': gpu(), 'discos': discos(),
            'sesiones': sesiones(), 'cadenas': cadenas(procs, scr), 'comfyui': comfy(procs), 'tareas': list(tareas.values()), 'top': top,
            'trabajos': trabajos_seguro()}


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        try: local = ipaddress.ip_address(self.client_address[0]).is_private
        except ValueError: local = False
        if not local or self.headers.get('X-Clave', '') != CLAVE:
            self.send_response(403); self.end_headers(); return
        if self.path.startswith('/estado'): b = json.dumps(estado(), ensure_ascii=False).encode()
        elif self.path.startswith('/ping'): b = b'{"ok":true}'
        else: self.send_response(404); self.end_headers(); return
        self.send_response(200); self.send_header('Content-Type', 'application/json; charset=utf-8'); self.send_header('Content-Length', str(len(b)))
        self.end_headers(); self.wfile.write(b)

    def log_message(self, *a): pass


if __name__ == '__main__':
    import socket
    try: s0 = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s0.connect(('192.168.0.1', 9)); ip = s0.getsockname()[0]; s0.close()
    except Exception: ip = '?'
    print(f'Monitor PC listo. En la app pon  Dirección: {ip}   Clave: {CLAVE}')
    print('Solo responde cuando la app pregunta. Cierra esta ventana para apagarlo.')
    ThreadingHTTPServer(('0.0.0.0', PUERTO), H).serve_forever()
