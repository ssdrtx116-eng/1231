import json
import os
import re
import zipfile


def _jar_text(path, wanted):
    try:
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
            for w in wanted:
                if w in names:
                    return z.read(w).decode('utf-8', 'replace')
    except Exception:
        pass
    return None


def _field(body, key):
    m = re.search(r'(?m)^\s*' + key + r'\s*=\s*"([^"]*)"', body)
    return m.group(1) if m else ''


def parse_mods_toml(text):
    mods = []
    for m in re.finditer(r'\[\[mods\]\]\s*(.*?)(?=\[\[mods\]\]|\Z)', text, re.S):
        body = m.group(1)
        mid = _field(body, 'modId')
        if not mid:
            continue
        mods.append({
            'id': mid,
            'name': _field(body, 'displayName') or mid,
            'version': _field(body, 'version'),
            'desc': _field(body, 'description')[:140],
        })
    return mods


def parse_fabric_json(text):
    try:
        d = json.loads(text)
    except Exception:
        return []
    if not isinstance(d, dict) or not d.get('id'):
        return []
    return [{
        'id': d['id'],
        'name': d.get('name') or d['id'],
        'version': str(d.get('version', '')),
        'desc': (d.get('description') or '')[:140],
    }]


def parse_mcmod_info(text):
    try:
        data = json.loads(text)
    except Exception:
        return []
    if not isinstance(data, list):
        return []
    out = []
    for m in data:
        out.append({
            'id': m.get('modid') or m.get('name') or '?',
            'name': m.get('name') or m.get('modid') or '?',
            'version': m.get('version') or '',
            'desc': (m.get('description') or '')[:140],
        })
    return out


def scan_folder(folder):
    folder = str(folder)
    if not os.path.isdir(folder):
        return []
    out = []
    for fn in sorted(os.listdir(folder)):
        if not fn.lower().endswith('.jar'):
            continue
        p = os.path.join(folder, fn)
        t = _jar_text(p, ['META-INF/neoforge.mods.toml', 'META-INF/mods.toml'])
        if t is not None:
            mods = parse_mods_toml(t)
            if mods:
                out.extend(mods)
                continue
        t = _jar_text(p, ['fabric.mod.json'])
        if t is not None:
            mods = parse_fabric_json(t)
            if mods:
                out.extend(mods)
                continue
        t = _jar_text(p, ['mcmod.info'])
        if t is not None:
            out.extend(parse_mcmod_info(t))
    seen = set()
    res = []
    for m in out:
        mid = m.get('id')
        if mid in seen:
            continue
        seen.add(mid)
        res.append(m)
    return res


def find_candidate_mods_dirs():
    cands = []
    try:
        base = os.path.join(os.environ['APPDATA'], '.minecraft')
    except Exception:
        return cands
    if not os.path.isdir(base):
        return cands
    m = os.path.join(base, 'mods')
    if os.path.isdir(m):
        cands.append(m)
    vdir = os.path.join(base, 'versions')
    if os.path.isdir(vdir):
        for v in sorted(os.listdir(vdir)):
            vp = os.path.join(vdir, v, 'mods')
            if os.path.isdir(vp):
                cands.append(vp)
    return cands


def auto_detect_mods_dir():
    best = None
    best_n = 0
    for d in find_candidate_mods_dirs():
        try:
            n = sum(1 for f in os.listdir(d) if f.lower().endswith('.jar'))
        except Exception:
            n = 0
        if n > best_n:
            best_n = n
            best = d
    return best