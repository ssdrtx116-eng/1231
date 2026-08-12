import json
import os
import subprocess
import threading


class BotBridge:
    def __init__(self, on_message):
        self.on_message = on_message
        self.proc = None
        self._id = 0
        self._pending = {}
        self._plock = threading.Lock()
        self._wlock = threading.Lock()

    @property
    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def start(self):
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        bot_dir = os.path.join(base, 'bot')
        if not os.path.isfile(os.path.join(bot_dir, 'bot.js')):
            self.on_message({'type': 'chat', 'sender': 'Система',
                             'text': 'Не найден bot/bot.js', 'ui': True})
            return
        try:
            self.proc = subprocess.Popen(
                ['node', 'bot.js'],
                cwd=bot_dir,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding='utf-8',
                errors='replace',
                bufsize=1,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
            )
        except FileNotFoundError:
            self.proc = None
            self.on_message({'type': 'chat', 'sender': 'Система',
                             'text': 'Node.js не найден. Установи Node.js (nodejs.org) и запусти setup.bat',
                             'ui': True})
            return
        threading.Thread(target=self._read_out, daemon=True).start()
        threading.Thread(target=self._read_err, daemon=True).start()

    def _read_out(self):
        for line in self.proc.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except Exception:
                continue
            mid = msg.get('id')
            if msg.get('type') == 'action_result' and mid in self._pending:
                with self._plock:
                    p = self._pending.pop(mid)
                p['result'] = msg
                p['ev'].set()
            self.on_message(msg)

    def _read_err(self):
        for line in self.proc.stderr:
            line = line.strip()
            if not line:
                continue
            if 'Mineflayer detected' in line or line.startswith('['):
                continue
            self.on_message({'type': 'chat', 'sender': 'Бот-JS', 'text': line, 'ui': True})

    def _write(self, msg):
        if not self.running:
            raise RuntimeError('Бот-процесс не запущен')
        payload = json.dumps(msg, ensure_ascii=False)
        with self._wlock:
            self.proc.stdin.write(payload + '\n')
            self.proc.stdin.flush()

    def connect(self, host, port, username, version):
        self._write({'type': 'connect', 'host': host, 'port': port,
                     'username': username, 'version': version})

    def disconnect(self):
        if self.running:
            try:
                self._write({'type': 'disconnect'})
            except Exception:
                pass

    def ask_state(self):
        try:
            self._write({'type': 'state'})
        except Exception:
            pass

    def action(self, name, args=None, timeout=180):
        with self._plock:
            self._id += 1
            mid = self._id
            p = {'ev': threading.Event(), 'result': None}
            self._pending[mid] = p
        self._write({'type': 'action', 'id': mid, 'action': name, 'args': args or {}})
        if p['ev'].wait(timeout):
            return p['result']
        with self._plock:
            self._pending.pop(mid, None)
        return {'ok': False, 'msg': 'Бот не ответил (таймаут)'}

    def stop(self):
        try:
            self.disconnect()
        except Exception:
            pass
        if self.proc is not None:
            try:
                self.proc.terminate()
            except Exception:
                pass