"""Progreso de las cadenas .sh (solo lee: logs, listas de trabajo, cola de GPU, ComfyUI). Se calcula solo cuando la app pregunta.
Cada cadena = un grupo de procesos de Git Bash (PGID). Porcentaje solo si se conoce el total; si no, None (barra indeterminada)."""
import json, re, subprocess, time, urllib.request
from datetime import datetime, timedelta
from pathlib import Path

PS = r'C:\Program Files\Git\usr\bin\ps.exe'
COLA = Path('C:/Claude/Videos/studio/datos/gpu_cola')
IGNORA = {'panel', 'espera_gpu'}  # el servidor de Studio no es una tarea; espera_gpu es un paso, no una cadena
SIN_VENTANA = 0x08000000
HORA = re.compile(r'^(\d\d):(\d\d):(\d\d)\b')
HECHO = re.compile(r'\b(hecho|LISTO|cuadros|dudosas|OK)\b|^\d\d:\d\d:\d\d voz [\w ]+$')
FALLO = re.compile(r'FALL[OÓ]', re.I)
GPU = re.compile(r'voz_clon|voz_guiada|wan14|wan5|wan_i2v|flux|acabado|faster_whisper|voz_elige|elige_fino|blender|ffmpeg|oye_voces', re.I)
UNIDAD = [(r'wan', 'planos'), (r'voc|voz', 'voces'), (r'expl', 'renders'), (r'mont', 'montajes')]


def _ps():
    try:
        s = subprocess.run([PS, '-l'], capture_output=True, text=True, timeout=6, creationflags=SIN_VENTANA, encoding='utf-8', errors='replace').stdout
    except Exception: return []
    r = []
    for ln in s.splitlines()[1:]:
        c = ln.split()
        if len(c) >= 8 and c[0].isdigit():
            r.append({'pid': int(c[0]), 'ppid': int(c[1]), 'pgid': int(c[2]), 'win': int(c[3]), 'cmd': c[-1]})
    return r


def _fecha(p):
    m = re.search(r'\d{10,}', str(p.get('CreationDate') or ''))
    return int(m.group(0)) / 1000 if m else None


def _leer(f, maxb=2_000_000):
    try:
        b = Path(f).read_bytes()[-maxb:]
        return b.decode('utf-8', errors='replace').splitlines()
    except Exception: return []


def _fechas(lineas, mtime):
    """Pone fecha a las líneas «HH:MM:SS ...» del log (de atrás adelante desde la fecha del archivo)."""
    r, dia, prev = [None] * len(lineas), datetime.fromtimestamp(mtime).date(), None
    for i in range(len(lineas) - 1, -1, -1):
        m = HORA.match(lineas[i])
        if not m: continue
        h = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
        if prev is not None and h > prev + 60: dia -= timedelta(days=1)
        prev = h; r[i] = datetime.combine(dia, datetime.min.time()) + timedelta(seconds=h)
    return r


def _vars(txt):
    return {m.group(1): m.group(2).strip('\'"') for m in re.finditer(r'(?:^|[;\s])([A-Z]\w*)=("[^"]*"|\'[^\']*\'|[^\s;]+)', txt, re.M)}


def _expande(s, v):
    for _ in range(3): s = re.sub(r'\$\{?(\w+)\}?', lambda m: v.get(m.group(1), m.group(0)), s)
    return s


def _lista(txt, d):
    """Elementos de trabajo de la cadena: fichero de `done < lista` o el primer `for x in ${VAR:-a b c}` / `for x in a b c;`."""
    v = _vars(txt)
    m = re.search(r'done\s*<\s*("?)(\S+)\1', txt)
    if m:
        f = Path(_expande(m.group(2), v).replace('/c/', 'C:/', 1))
        if not f.is_absolute(): f = d / f
        try:
            return [ln.split()[:2] for ln in f.read_text(encoding='utf-8', errors='replace').splitlines() if ln.strip() and not ln.startswith('#')]
        except Exception: return None
    for m in re.finditer(r'for\s+\w+\s+in\s+(?:\$\{\w+:-([^}]+)\}|([^;\n$`(]+);)', txt):
        cuerpo = (m.group(1) or m.group(2)).strip()
        items = re.findall(r'"([^"]+)"|(\S+)', cuerpo)
        items = [a or b for a, b in items]
        if len(items) >= 2 and not all(re.fullmatch(r'[\d,]+', x) for x in items):
            return [[x.split()[0].split(':')[-1]] for x in items]
    return None


def _cadena(txt, d, log):
    """Porcentaje de la cadena entera: elementos con línea de «hecho» (más que de fallo) en el log / total. Y fin estimado."""
    items = _lista(txt, d) if txt else None
    lin = _leer(log) if log else []
    if not items or not lin: return None
    try: fe = _fechas(lin, Path(log).stat().st_mtime)
    except Exception: fe = [None] * len(lin)
    inicio = max([i for i, x in enumerate(lin) if re.search(r'\bINICIO\b', x)] or [0])
    pal = [set(re.findall(r'[\wáéíóúñ]+', x.lower())) for x in lin]
    hechos, tiempos = 0, []
    for it in items:
        k = {w.lower() for w in it}
        ok = [i for i, x in enumerate(lin) if HECHO.search(x) and k <= pal[i]]
        mal = [i for i, x in enumerate(lin) if FALLO.search(x) and k <= pal[i]]
        if len(ok) > len(mal):
            hechos += 1
            t = [fe[i] for i in ok if i >= inicio and fe[i]]
            if t: tiempos.append(max(t))
    total = len(items); fin = None
    tiempos.sort()
    if len(tiempos) >= 3 and hechos < total:
        ult = tiempos[-6:]; ritmo = (ult[-1] - ult[0]) / (len(ult) - 1)
        f = ult[-1] + ritmo * (total - hechos)
        if f > datetime.now(): fin = f
    return hechos, total, fin


def _cola():
    try: ts = sorted(COLA.glob('*.ticket'), key=lambda f: f.name)
    except Exception: return []
    r = []
    for f in ts:
        try: r.append(int(f.read_text().split()[0]))
        except Exception: pass
    return r


def _comfy_paso():
    """Paso del muestreador del trabajo en curso en ComfyUI (puertos 8188/8189), de su registro interno."""
    for p in (8189, 8188):
        try:
            q = json.load(urllib.request.urlopen(f'http://127.0.0.1:{p}/queue', timeout=1.5))
            if not q.get('queue_running'): continue
            e = json.load(urllib.request.urlopen(f'http://127.0.0.1:{p}/internal/logs/raw', timeout=1.5)).get('entries', [])
        except Exception: continue
        for x in reversed(e):
            m = x.get('m', '')
            if 'got prompt' in m: return None
            t = re.findall(r'(\d+)/(\d+) \[', m)
            if t:
                a, b = map(int, t[-1])
                if b > 1: return a, b, 'interpolando' if 'interpolation' in m else 'muestreo'
    return None


def _voz(cl, cwd_bases):
    """voz_clon_solo.py <carpeta> <ref> <semillas> [frases]: archivos cand/NN_sS.wav hechos / pedidos."""
    a = re.findall(r'"[^"]*"|\S+', cl)
    try: i = next(k for k, x in enumerate(a) if x.endswith('voz_clon_solo.py'))
    except StopIteration: return None
    arg = [x.strip('"') for x in a[i + 1:]]
    if len(arg) < 3: return None
    for b in cwd_bases:
        d = Path(arg[0]) if Path(arg[0]).is_absolute() else b / arg[0]
        if (d / 'frases.txt').exists(): break
    else: return None
    try: n = len([x for x in (d / 'frases.txt').read_text(encoding='utf-8').splitlines() if x.strip()])
    except Exception: return None
    fr = [int(x) for x in arg[3].split(',')] if len(arg) > 3 else list(range(1, n + 1))
    sem = [int(x) for x in arg[2].split(',') if x.isdigit()]
    pares = [(f, s) for f in fr for s in sem]
    hechos = sum((d / 'cand' / f'{f:02d}_s{s}.wav').exists() for f, s in pares)
    return hechos, len(pares)


def _dur(s):
    s = int(s)
    return f'{s // 86400} d {s % 86400 // 3600} h' if s >= 86400 else f'{s // 3600} h {s % 3600 // 60} min' if s >= 3600 else f'{s // 60} min'


def trabajos(lst, script_de, etiq, proyecto):
    """lst = procesos de Windows (con CreationDate). Devuelve una fila por cadena: estado, porcentaje, etiqueta, tiempos."""
    ms = _ps()
    if not ms: return []
    win = {p['ProcessId']: p for p in lst}
    hijos = {}
    for p in lst: hijos.setdefault(p.get('ParentProcessId'), []).append(p['ProcessId'])
    vivos = {m['pid'] for m in ms}
    cola = [o for o in _cola() if o in vivos]
    grupos = {}
    for m in ms: grupos.setdefault(m['pgid'], []).append(m)
    ahora, res, vistos = time.time(), [], set()
    comfy = None
    for g, mm in grupos.items():
        cls = [(m, (win.get(m['win']) or {}).get('CommandLine') or '') for m in mm]
        suelta = any('snapshot-bash' in c for _, c in cls)
        envol = next((c for _, c in cls if re.search(r'studio_\w+\.sh', c)), None)
        d = log = nom = None
        if envol:
            f = re.search(r'([A-Za-z]:\\[^"]*studio_\w+\.sh)', envol)
            t = _leer(f.group(1)) if f else []
            m2 = next((re.search(r"cd '([^']+)' && bash '([^']+)' >> '([^']+)'", x) for x in t if "&& bash '" in x), None)
            if m2:
                d = Path(re.sub(r'^/([a-z])/', lambda x: x.group(1).upper() + ':/', m2.group(1)))
                nom = Path(m2.group(2)).stem; log = d / m2.group(3)
        sh = [(m, c) for m, c in cls if not suelta and script_de(c) and script_de(c)[0] not in IGNORA and not script_de(c)[0].startswith('studio_')]
        if not nom and not sh:
            # tarea suelta (lanzada a mano o por Claude) que espera la GPU o la está usando
            esp = [m for m, c in cls if 'espera_gpu' in c and m['ppid'] in cola]
            if not esp: continue
            dueno = esp[0]['ppid']; nom = 'tarea suelta'; d = None; log = None
            try: d = Path('C:/Claude/Videos/pipeline/proyectos') / next(f.read_text().split()[2] for f in COLA.glob(f'*_{dueno}.ticket'))
            except Exception: pass
        if not nom:
            m0, c0 = min(sh, key=lambda x: x[0]['pid'])
            nom, d = script_de(c0)
            if d:
                cand = sorted(d.glob(nom + '*.log'), key=lambda f: f.stat().st_mtime, reverse=True)
                log = cand[0] if cand else None
        if not nom or nom in IGNORA or (nom != 'tarea suelta' and (nom, str(d)) in vistos): continue
        vistos.add((nom, str(d)))
        # procesos nativos (python, blender…) colgando de cualquier proceso del grupo
        nat, pila = [], [m['win'] for m in mm]
        while pila:
            for h in hijos.get(pila.pop(), []):
                p = win.get(h)
                if p and (p.get('Name') or '').lower() not in ('bash.exe', 'sh.exe', 'conhost.exe', 'sleep.exe'):
                    nat.append(p)
                pila.append(h)
        inicio = min([x for x in (_fecha(win.get(m['win']) or {}) for m in mm) if x] or [ahora])
        txt = ''
        if d:
            try: txt = (d / (nom + '.sh')).read_text(encoding='utf-8', errors='replace')
            except Exception: pass
        cad = _cadena(txt, d, log) if d else None
        unidad = next((u for rx, u in UNIDAD if re.search(rx, nom, re.I)), '')
        fila = {'nombre': nom, 'proyecto': (proyecto(str(d)) or d.name) if d else '', 'estado': 'corre', 'pct': None, 'etiqueta': '',
                'desde_s': int(ahora - inicio), 'paso_s': None, 'fin': '', 'puesto': None}
        partes = []
        if cad: partes.append(f'{cad[0]}/{cad[1]} {unidad}'.strip())
        gpu = [p for p in nat if GPU.search((p.get('CommandLine') or '') + ' ' + (p.get('Name') or ''))]
        espera = [m for m, c in cls if 'espera_gpu' in c]
        paso_pct = None
        if gpu:
            p = min(gpu, key=lambda x: _fecha(x) or ahora); cl = p.get('CommandLine') or ''
            py = re.search(r'([\w\-]+)\.py\b', cl)
            et = next((e for rx, e in etiq if re.search(rx, cl + ' ' + (p.get('Name') or ''), re.I)), '') or (py.group(1) if py else p.get('Name') or '')
            et = re.sub(r' \(.*\)', '', et)
            if re.search(r'wan14|wan5|wan_i2v', cl): et = 'Wan'
            elif 'acabado' in cl: et = 'SeedVR2/FILM' if ' sube ' not in cl else 'SeedVR2'
            fila['paso_s'] = int(ahora - (_fecha(p) or ahora))
            if 'voz_clon_solo' in cl:
                v = _voz(cl, [Path('C:/Claude/Videos/pipeline'), Path('C:/Claude/Videos/pipeline/proyectos'), d or Path('.')])
                if v: et += f' {v[0]}/{v[1]} tomas'; paso_pct = 100 * v[0] / max(v[1], 1)
            elif re.search(r'wan|acabado|flux', cl):
                if comfy is None: comfy = _comfy_paso() or False
                if comfy: et += f' {comfy[2]} {comfy[0]}/{comfy[1]}'; paso_pct = 100 * comfy[0] / comfy[1]
            partes.insert(0, et)
        elif espera:
            fila['estado'] = 'espera'
            e0 = espera[0]
            fila['paso_s'] = int(ahora - (_fecha(win.get(e0['win']) or {}) or ahora))
            if e0['ppid'] in cola:
                fila['puesto'] = cola.index(e0['ppid']) + 1
                partes.insert(0, f'en cola de GPU, {fila["puesto"]}.º')
            else: partes.insert(0, 'esperando la GPU')
        elif not nat:
            fila['estado'] = 'espera'; partes.insert(0, 'en pausa (espera otro paso)')
        else:
            partes.insert(0, re.sub(r' \(.*\)', '', next((e for p in nat for rx, e in etiq if re.search(rx, (p.get('CommandLine') or '') + ' ' + (p.get('Name') or ''), re.I)), '') or 'trabajando'))
        if cad:
            # la parte del elemento en curso suma su fracción al total (si se sabe)
            frac = (paso_pct or 0) / 100 if fila['estado'] == 'corre' and cad[0] < cad[1] else 0
            fila['pct'] = round(100 * (cad[0] + frac) / cad[1], 1)
            if cad[2]: fila['fin'] = cad[2].strftime('%H:%M') if cad[2].date() == datetime.now().date() else cad[2].strftime('%d/%m %H:%M')
        elif paso_pct is not None:
            fila['pct'] = round(paso_pct, 1)
        if not cad and log:
            ul = [x for x in _leer(log)[-30:] if x.strip()]
            if ul: fila['ultima'] = ul[-1][:120]
        fila['etiqueta'] = ' · '.join(partes)
        res.append(fila)
    res.sort(key=lambda f: (f['estado'] != 'corre', f['puesto'] or 99, -f['desde_s']))
    return res
