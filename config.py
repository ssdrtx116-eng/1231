import json
import os
import subprocess
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
MODELS_DIR = BASE_DIR / 'models'
SETTINGS_FILE = BASE_DIR / 'settings.json'

VERSIONS = ['1.20.1', '1.21.1']

BOT_NAMES = ['КванБот', 'KvantBot', 'Помощник']


def detect_vram_gb():
    try:
        out = subprocess.run(
            ['nvidia-smi', '--query-gpu=memory.total', '--format=csv,noheader,nounits'],
            capture_output=True, text=True, timeout=5,
        )
        mb = float(out.stdout.strip().splitlines()[0])
        return mb / 1024.0
    except Exception:
        return 0.0


def default_gpu_layers():
    vram = detect_vram_gb()
    if vram >= 12:
        return 33
    if vram >= 8:
        return 28
    if vram >= 6:
        return 24
    if vram >= 4:
        return 20
    if vram >= 2:
        return 8
    return 0


def find_models():
    dirs = [MODELS_DIR]
    for p in [BASE_DIR.parent / '1234' / 'models', BASE_DIR.parent / '123' / 'models']:
        if p.is_dir():
            dirs.append(p)
    out = []
    for d in dirs:
        if not d.is_dir():
            continue
        for f in sorted(d.glob('*.gguf')):
            out.append(str(f))
    return out


class Settings:
    def __init__(self):
        self.model_path = None
        self.version = '1.20.1'
        self.bot_name = 'КванБот'
        self.player_name = ''
        self.host = 'localhost'
        self.port = None
        self.mods_path = None
        self.mods = []
        self.n_gpu_layers = default_gpu_layers()
        self.n_threads = 8
        self.n_ctx = 4096
        self.load()

    def load(self):
        try:
            if SETTINGS_FILE.exists():
                d = json.loads(SETTINGS_FILE.read_text(encoding='utf-8'))
                for k, v in d.items():
                    if hasattr(self, k):
                        setattr(self, k, v)
        except Exception:
            pass
        if not (self.model_path and os.path.exists(str(self.model_path))):
            models = find_models()
            if not models:
                self.model_path = None
            else:
                pref = [m for m in models if '7b-instruct' in os.path.basename(m).lower()]
                if not pref:
                    pref = sorted(models, key=lambda m: os.path.getsize(m), reverse=True)
                self.model_path = pref[0]
        if not self.mods_path:
            from .mods import auto_detect_mods_dir
            auto = auto_detect_mods_dir()
            if auto:
                self.mods_path = auto

    def save(self):
        try:
            data = {k: v for k, v in self.__dict__.items()}
            SETTINGS_FILE.write_text(
                json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8'
            )
        except Exception:
            pass


settings = Settings()