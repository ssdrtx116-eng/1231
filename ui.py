import os
import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import scrolledtext, ttk

from .config import VERSIONS, settings
from .port_finder import find_lan_port

C = {
    "bg": "#0b0e14", "sidebar": "#11151f", "activity": "#0d1017", "editor": "#141a27",
    "input_bg": "#1a2133", "input_border": "#2d3652", "fg": "#dbe2f2", "fg_dim": "#8a94b2",
    "fg_bright": "#ffffff", "accent": "#6c8cff", "accent2": "#9db8ff", "border": "#1e2436",
    "hover": "#232c47", "select": "#3d5fc9",
    "tool": "#3dd6b5", "user": "#5fc6ff", "system": "#e0a878", "bot": "#ff9ecb",
    "online": "#3dd68c", "offline": "#f4876b", "danger": "#f4876b",
}

AUTO_TICK_MS = 25000


def _btn(parent, text, cmd, accent=False, danger=False, **kw):
    base = C["accent"] if accent else (C["danger"] if danger else C["hover"])
    hover = C["accent2"] if accent else (C["offline"] if danger else C["select"])
    fg = "#ffffff" if (accent or danger) else C["fg"]
    b = tk.Button(parent, text=text, command=cmd, bg=base, fg=fg, relief="flat",
                  padx=8, pady=4, cursor="hand2", font=("Segoe UI", 9), bd=0,
                  activebackground=hover, activeforeground="#ffffff", **kw)
    b.bind("<Enter>", lambda e, w=b: w.configure(bg=hover))
    b.bind("<Leave>", lambda e, w=b: w.configure(bg=base))
    return b


class App:
    def __init__(self, root, bridge, llm, brain):
        self.root = root
        self.bridge = bridge
        self.llm = llm
        self.brain = brain
        self.root.title("Кван · Minecraft")
        self.root.geometry("1280x780")
        self.root.configure(bg=C["bg"])
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.ui_queue = queue.Queue()
        self.connected = False
        self.latest_state = None
        self.auto_timer_id = None
        self._build_ui()
        self.root.after(100, self._poll_queue)
        self.root.after(600, self._initial_mods)
        self._schedule_auto()

    def close(self):
        try:
            if getattr(self, 'brain', None):
                self.brain.stop()
        except Exception:
            pass
        try:
            self.bridge.stop()
        except Exception:
            pass
        try:
            settings.save()
        except Exception:
            pass
        self.root.destroy()

    def _schedule_auto(self):
        self.auto_timer_id = self.root.after(AUTO_TICK_MS, self._auto_tick)
        self._auto_tick()

    def _auto_tick(self):
        if self.auto_timer_id:
            try:
                self.root.after_cancel(self.auto_timer_id)
            except Exception:
                pass
        if getattr(self, 'brain', None):
            self.brain.notify('auto_timer')
        self.auto_timer_id = self.root.after(AUTO_TICK_MS, self._auto_tick)

    def _build_ui(self):
        top = tk.Frame(self.root, bg=C["activity"], height=34)
        top.pack(fill=tk.X)
        top.pack_propagate(False)
        tk.Frame(top, bg=C["accent"], width=3).pack(side=tk.LEFT, fill=tk.Y)
        tk.Label(top, text="◈", bg=C["activity"], fg=C["accent"],
                 font=("Segoe UI", 12, "bold")).pack(side=tk.LEFT, padx=(10, 2))
        tk.Label(top, text="  Кван", bg=C["activity"], fg=C["fg_bright"],
                 font=("Segoe UI", 11, "bold")).pack(side=tk.LEFT)
        tk.Label(top, text="· Minecraft", bg=C["activity"], fg=C["fg_dim"],
                 font=("Segoe UI", 8)).pack(side=tk.LEFT, pady=(4, 0))

        self.model_box = ttk.Combobox(top, state="readonly", width=34, font=("Segoe UI", 9))
        self.model_box.pack(side=tk.LEFT, padx=(12, 6), pady=5)
        self._refresh_models()
        self.model_box.bind("<<ComboboxSelected>>", self._on_model_change)

        self.ver_box = ttk.Combobox(top, state="readonly", width=8, values=VERSIONS,
                                    font=("Segoe UI", 9))
        self.ver_box.set(settings.version if settings.version in VERSIONS else VERSIONS[0])
        self.ver_box.pack(side=tk.LEFT, padx=6, pady=5)

        self.name_var = tk.StringVar(value=settings.bot_name)
        tk.Label(top, text="Ник бота:", bg=C["activity"], fg=C["fg_dim"],
                 font=("Segoe UI", 8)).pack(side=tk.LEFT, padx=(6, 0))
        tk.Entry(top, textvariable=self.name_var, width=10, bg=C["input_bg"], fg=C["fg"],
                 insertbackground=C["fg"], relief="flat", font=("Segoe UI", 9)).pack(
            side=tk.LEFT, padx=3, pady=5)

        self.player_var = tk.StringVar(value=settings.player_name)
        tk.Label(top, text="Твой ник:", bg=C["activity"], fg=C["fg_dim"],
                 font=("Segoe UI", 8)).pack(side=tk.LEFT, padx=(6, 0))
        tk.Entry(top, textvariable=self.player_var, width=10, bg=C["input_bg"], fg=C["fg"],
                 insertbackground=C["fg"], relief="flat", font=("Segoe UI", 9)).pack(
            side=tk.LEFT, padx=3, pady=5)

        _btn(top, "🛰 Порт", self._find_port).pack(side=tk.LEFT, padx=6, pady=3)
        self.port_label = tk.Label(top, text=("порт " + str(settings.port)) if settings.port else "порт —",
                                   bg=C["activity"], fg=C["fg_dim"], font=("Consolas", 9))
        self.port_label.pack(side=tk.LEFT, padx=(0, 4))
        tk.Entry(top, textvariable=tk.StringVar(), width=6, bg=C["input_bg"], fg=C["fg"],
                 insertbackground=C["fg"], relief="flat", font=("Segoe UI", 9)).pack_forget()
        self.port_entry = tk.Entry(top, width=6, bg=C["input_bg"], fg=C["fg"],
                                   insertbackground=C["fg"], relief="flat", font=("Consolas", 9))
        self.port_entry.insert(0, str(settings.port or ''))
        self.port_entry.pack(side=tk.LEFT, padx=(0, 6), pady=5)

        self.btn_connect = _btn(top, "▶ Подключить", self._connect, accent=True)
        self.btn_connect.pack(side=tk.LEFT, padx=6, pady=3)
        self.btn_disconnect = _btn(top, "⏹", self._disconnect, danger=True)
        self.btn_disconnect.pack(side=tk.LEFT, padx=(0, 8), pady=3)

        self.dot = tk.Label(top, text="●", bg=C["activity"], fg=C["fg_dim"],
                            font=("Segoe UI", 10))
        self.dot.pack(side=tk.LEFT, padx=(10, 2))
        self.state_label = tk.Label(top, text="модель: …", bg=C["activity"], fg=C["fg_dim"],
                                    font=("Segoe UI", 9))
        self.state_label.pack(side=tk.LEFT)

        body = tk.Frame(self.root, bg=C["bg"])
        body.pack(fill=tk.BOTH, expand=True)
        paned = tk.PanedWindow(body, orient=tk.HORIZONTAL, sashwidth=1, bg=C["border"])
        paned.pack(fill=tk.BOTH, expand=True)

        side = tk.Frame(paned, bg=C["sidebar"], width=300)
        paned.add(side, minsize=240, stretch="never")

        tk.Label(side, text="ЖИВОЙ СТАТУС", bg=C["sidebar"], fg=C["fg_dim"],
                 font=("Segoe UI", 8, "bold")).pack(anchor="w", padx=12, pady=(10, 2))
        self.pos_label = tk.Label(side, text="Позиция: —", bg=C["sidebar"], fg=C["fg"],
                                  font=("Consolas", 9), anchor="w")
        self.pos_label.pack(fill=tk.X, padx=12)
        self.held_label = tk.Label(side, text="В руке: —", bg=C["sidebar"], fg=C["fg"],
                                   font=("Consolas", 9), anchor="w")
        self.held_label.pack(fill=tk.X, padx=12)
        self.time_label = tk.Label(side, text="Время: —", bg=C["sidebar"], fg=C["fg"],
                                   font=("Consolas", 9), anchor="w")
        self.time_label.pack(fill=tk.X, padx=12, pady=(0, 6))

        row = tk.Frame(side, bg=C["sidebar"])
        row.pack(fill=tk.X, padx=12)
        tk.Label(row, text="❤", bg=C["sidebar"], fg=C["danger"], font=("Segoe UI", 10)).pack(side=tk.LEFT)
        self.hp_bar = ttk.Progressbar(row, maximum=20, value=20, length=110)
        self.hp_bar.pack(side=tk.LEFT, padx=6)
        tk.Label(row, text="🍗", bg=C["sidebar"], fg=C["fg"], font=("Segoe UI", 10)).pack(side=tk.LEFT)
        self.food_bar = ttk.Progressbar(row, maximum=20, value=20, length=110)
        self.food_bar.pack(side=tk.LEFT, padx=6)

        tk.Label(side, text="РЯДОМ", bg=C["sidebar"], fg=C["fg_dim"],
                 font=("Segoe UI", 8, "bold")).pack(anchor="w", padx=12, pady=(10, 2))
        self.near_box = tk.Listbox(side, height=6, font=("Segoe UI", 9), bg=C["input_bg"],
                                   fg=C["fg"], selectbackground=C["select"], activestyle="none", bd=0)
        self.near_box.pack(fill=tk.X, padx=12)

        tk.Label(side, text="ИНВЕНТАРЬ", bg=C["sidebar"], fg=C["fg_dim"],
                 font=("Segoe UI", 8, "bold")).pack(anchor="w", padx=12, pady=(10, 2))
        self.inv_box = tk.Listbox(side, height=8, font=("Segoe UI", 9), bg=C["input_bg"],
                                  fg=C["fg"], selectbackground=C["select"], activestyle="none", bd=0)
        self.inv_box.pack(fill=tk.X, padx=12)

        tk.Label(side, text="БЫСТРЫЕ КОМАНДЫ", bg=C["sidebar"], fg=C["fg_dim"],
                 font=("Segoe UI", 8, "bold")).pack(anchor="w", padx=12, pady=(10, 2))
        for label, cmd in (
            ("🚶 Идти ко мне", self._goto_me),
            ("🐾 Следуй за мной", self._follow_me),
            ("⏹ Стоп", self._stop_bot),
            ("🍞 Есть", self._eat_bot),
            ("⚔ Атаковать мобов", self._attack_bot),
            ("🎒 Показать статус", self._status_bot),
        ):
            _btn(side, label, cmd).pack(fill=tk.X, padx=12, pady=2)

        tk.Label(side, text="МОДЫ (папка с .jar модами)", bg=C["sidebar"], fg=C["fg_dim"],
                 font=("Segoe UI", 8, "bold")).pack(anchor="w", padx=12, pady=(10, 2))
        mods_row = tk.Frame(side, bg=C["sidebar"])
        mods_row.pack(fill=tk.X, padx=12)
        self.mods_path_var = tk.StringVar(value=settings.mods_path or '')
        tk.Entry(mods_row, textvariable=self.mods_path_var, bg=C["input_bg"], fg=C["fg"],
                 insertbackground=C["fg"], relief="flat", font=("Segoe UI", 8)).pack(
            side=tk.LEFT, fill=tk.X, expand=True)
        _btn(mods_row, "🖿", self._browse_mods).pack(side=tk.LEFT, padx=(3, 0))
        _btn(mods_row, "↻", self._scan_mods).pack(side=tk.LEFT, padx=(3, 0))
        self.mods_count = tk.Label(side, text="модов: —", bg=C["sidebar"], fg=C["fg_dim"],
                                   font=("Segoe UI", 8), anchor="w")
        self.mods_count.pack(fill=tk.X, padx=12, pady=(2, 0))
        self.mods_box = tk.Listbox(side, height=5, font=("Segoe UI", 8), bg=C["input_bg"],
                                   fg=C["fg"], selectbackground=C["select"], activestyle="none", bd=0)
        self.mods_box.pack(fill=tk.X, padx=12, pady=(2, 4))

        chat_panel = tk.Frame(paned, bg=C["editor"])
        paned.add(chat_panel, minsize=420)

        mode_bar = tk.Frame(chat_panel, bg=C["editor"])
        mode_bar.pack(fill=tk.X, padx=10, pady=8)
        tk.Label(mode_bar, text="Режим:", bg=C["editor"], fg=C["fg_dim"],
                 font=("Segoe UI", 8)).pack(side=tk.LEFT, padx=(0, 6))
        self.mode_var = tk.StringVar(value="auto")
        self._mode_btns = {}
        for m, label in (("auto", "⚡ Сам по себе"), ("follow", "🐾 За мной"), ("idle", "💤 Стоит")):
            b = _btn(mode_bar, label, lambda mm=m: self._set_mode(mm))
            b.pack(side=tk.LEFT, padx=2)
            self._mode_btns[m] = b
        tk.Label(mode_bar, text="  команды боту в игре: «Кван, …» в чате или /msg КванБот …",
                 bg=C["editor"], fg=C["fg_dim"], font=("Segoe UI", 8)).pack(side=tk.LEFT, padx=8)
        self._set_mode("auto")

        self.chat = scrolledtext.ScrolledText(chat_panel, wrap=tk.WORD,
                                              font=("Consolas", 10), bg=C["editor"], fg=C["fg"],
                                              relief="flat", padx=10, pady=8)
        self.chat.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)
        self.chat.config(state=tk.DISABLED)
        for tag, kw in (
            ("user", {"foreground": C["user"]}),
            ("bot", {"foreground": C["bot"]}),
            ("sys", {"foreground": C["system"]}),
            ("dim", {"foreground": C["fg_dim"]}),
            ("think", {"foreground": C["accent2"], "font": ("Consolas", 9, "italic")}),
        ):
            self.chat.tag_configure(tag, **kw)

        inp_outer = tk.Frame(chat_panel, bg=C["editor"])
        inp_outer.pack(fill=tk.X, padx=10, pady=(0, 10))
        border = tk.Frame(inp_outer, bg=C["input_border"], padx=1, pady=1)
        border.pack(fill=tk.X)
        inner = tk.Frame(border, bg=C["input_bg"])
        inner.pack(fill=tk.X)
        self.input = tk.Text(inner, height=2, font=("Consolas", 10), bg=C["input_bg"], fg=C["fg"],
                             insertbackground=C["fg"], relief="flat", padx=8, pady=6, wrap=tk.WORD)
        self.input.pack(fill=tk.X)
        self.input.bind("<Return>", self._on_enter)
        self.input.bind("<Shift-Return>", lambda e: None)
        foot = tk.Frame(inner, bg=C["input_bg"])
        foot.pack(fill=tk.X, padx=8, pady=4)
        _btn(foot, "Отправить", self._send_input, accent=True).pack(side=tk.LEFT)
        tk.Label(foot, text=">команда — прямая команда боту (goto x z, dig oak_log, follow ник...)",
                 bg=C["input_bg"], fg=C["fg_dim"], font=("Segoe UI", 8)).pack(side=tk.LEFT, padx=10)

        self.statusbar = tk.Label(self.root, text="Не подключено", bg=C["activity"], fg=C["fg_dim"],
                                  font=("Segoe UI", 9), anchor="w", padx=12)
        self.statusbar.pack(fill=tk.X, side=tk.BOTTOM)

    def _refresh_models(self):
        from .config import find_models
        models = find_models()
        self._models = models
        names = [m.replace('\\', '/').split('/')[-1] for m in models]
        self.model_box["values"] = names
        if settings.model_path and settings.model_path.replace('\\', '/') in models:
            cur = settings.model_path.replace('\\', '/')
            self.model_box.set(names[models.index(cur)])
        elif names:
            self.model_box.set(names[0])

    def _on_model_change(self, _e=None):
        idx = self.model_box.current()
        if not (0 <= idx < len(self._models)):
            return
        path = self._models[idx]
        settings.model_path = path
        settings.save()
        if getattr(self, 'brain', None) and self.brain.busy:
            self.log('sys', 'Бот сейчас думает — модель сменится после его ответа. Применится при следующем запуске.')
            return

        def load():
            if not getattr(self, 'llm', None):
                return
            try:
                self.llm.switch_model(path)
                self.log('sys', 'Модель загружена: ' + path.replace('\\', '/').split('/')[-1])
            except Exception as e:
                self.log('sys', 'Не удалось загрузить модель: %s' % e)

        self.log('sys', 'Загружаю модель... (может занять пару минут)')
        threading.Thread(target=load, daemon=True).start()

    def _set_mode(self, mode):
        self.mode_var.set(mode)
        if getattr(self, 'brain', None):
            self.brain.set_mode(mode)
        if mode == 'follow':
            self._follow_me(silent=True)
        elif mode == 'idle':
            self._stop_bot()
        for m, b in self._mode_btns.items():
            b.configure(bg=C["accent"] if m == mode else C["hover"],
                        fg="#ffffff" if m == mode else C["fg"])
        self.log('sys', 'Режим: ' + ('сам по себе' if mode == 'auto'
                                     else ('следовать за игроком' if mode == 'follow' else 'стоять на месте')))

    def _find_port(self):
        self.statusbar.config(text="Ищу порт LAN-мира...")
        self.port_label.config(text="поиск…")

        def work():
            return find_lan_port()

        threading.Thread(target=lambda: self._port_done(work()), daemon=True).start()

    def _port_done(self, port):
        self.ui_queue.put(('port', port))

    def _connect(self):
        name = self.name_var.get().strip() or 'КванБот'
        settings.bot_name = name
        settings.player_name = self.player_var.get().strip()
        settings.version = self.ver_box.get()
        try:
            port = int(self.port_entry.get().strip())
        except Exception:
            port = settings.port or 25565
        settings.port = port
        settings.save()
        try:
            self.bridge.connect('localhost', port, name, settings.version)
        except Exception as e:
            self.log('sys', 'Не удалось подключить бота: %s' % e)
            return
        self.statusbar.config(text="Подключаюсь...")
        self._enable_conn(False)
        self.log('sys', 'Подключаю бота к localhost:%s (%s)' % (port, settings.version))

    def _disconnect(self):
        self.bridge.disconnect()
        self._enable_conn(True)
        self.log('sys', 'Бот отключен')

    def _enable_conn(self, on):
        try:
            self.btn_connect.configure(state=tk.NORMAL if on else tk.DISABLED)
            self.btn_disconnect.configure(state=tk.DISABLED if on else tk.NORMAL)
        except Exception:
            pass

    def _send_input(self, _e=None):
        text = self.input.get('1.0', 'end').strip()
        self.input.delete('1.0', 'end')
        if not text:
            return
        self.log('user', text)
        if text.startswith('>'):
            self._run_command(text[1:].strip())
            return
        if self.connected:
            try:
                self.bridge.action('chat', {'text': text[:150]}, timeout=20)
            except Exception as e:
                self.log('sys', 'Не отправить в игру: %s' % e)
        if getattr(self, 'brain', None):
            self.brain.notify('chat', {'sender': settings.player_name or 'Игрок', 'text': text})

    def _run_command(self, cmd):
        parts = cmd.split()
        if not parts:
            return
        c = parts[0].lower()
        args = parts[1:]
        try:
            if c == 'goto' and len(args) >= 2:
                r = self.bridge.action('goto', {'x': args[0], 'z': args[1]}, timeout=140)
            elif c == 'dig':
                r = self.bridge.action('dig', {'block': args[0] if args else ''}, timeout=140)
            elif c == 'follow':
                r = self.bridge.action('follow', {'player': args[0] if args else ''}, timeout=30)
            elif c == 'attack':
                r = self.bridge.action('attack', {'mob': args[0] if args else ''}, timeout=40)
            elif c == 'eat':
                r = self.bridge.action('eat', timeout=30)
            elif c == 'collect':
                r = self.bridge.action('collect', timeout=30)
            elif c == 'equip':
                r = self.bridge.action('equip', {'item': args[0] if args else ''}, timeout=20)
            elif c == 'stop':
                r = self.bridge.action('stop', timeout=20)
            elif c == 'status' or c == 'inv':
                self.bridge.ask_state()
                r = {'ok': True, 'msg': 'запросил(а) статус'}
            else:
                r = {'ok': False, 'msg': 'Неизвестная команда: ' + cmd}
        except Exception as e:
            r = {'ok': False, 'msg': str(e)}
        self.log('sys', '⚙ ' + str(r.get('msg') if r else '?'))

    def _goto_me(self):
        st = self.latest_state or {}
        for p in st.get('players', []):
            if p.get('name') and (p.get('name') == self.player_var.get() or not self.player_var.get()):
                pos = p.get('pos')
                if pos:
                    try:
                        r = self.bridge.action('goto', {'x': pos[0], 'z': pos[2]}, timeout=140)
                        self.log('sys', '⚙ ' + str(r.get('msg')))
                        return
                    except Exception as e:
                        self.log('sys', 'Ошибка: %s' % e)
                        return
        self.log('sys', 'Игрок не найден рядом (он должен быть в радиусе видимости).')

    def _follow_me(self, silent=False):
        name = self.player_var.get().strip()
        try:
            r = self.bridge.action('follow', {'player': name or ''}, timeout=30)
            if not silent:
                self.log('sys', '⚙ ' + str(r.get('msg')))
        except Exception as e:
            self.log('sys', 'Ошибка: %s' % e)

    def _stop_bot(self):
        try:
            r = self.bridge.action('stop', timeout=20)
            self.log('sys', '⚙ ' + str(r.get('msg')))
        except Exception as e:
            self.log('sys', 'Ошибка: %s' % e)

    def _eat_bot(self):
        try:
            r = self.bridge.action('eat', timeout=30)
            self.log('sys', '⚙ ' + str(r.get('msg')))
        except Exception as e:
            self.log('sys', 'Ошибка: %s' % e)

    def _attack_bot(self):
        try:
            r = self.bridge.action('attack', {'mob': ''}, timeout=40)
            self.log('sys', '⚙ ' + str(r.get('msg')))
        except Exception as e:
            self.log('sys', 'Ошибка: %s' % e)

    def _status_bot(self):
        self.bridge.ask_state()
        self.log('sys', 'Запрашиваю состояние...')

    def _browse_mods(self):
        from tkinter import filedialog
        folder = filedialog.askdirectory(initialdir=settings.mods_path or str(Path.home()))
        if not folder:
            return
        self.mods_path_var.set(folder)
        settings.mods_path = folder
        settings.save()
        self._scan_mods()

    def _scan_mods(self):
        from .mods import scan_folder
        folder = self.mods_path_var.get().strip()
        if not folder:
            self.log('sys', 'Укажи папку с модами (где лежат .jar).')
            return
        if not os.path.isdir(folder):
            self.log('sys', 'Папки нет: ' + folder)
            return
        settings.mods_path = folder
        settings.save()
        self.mods_count.config(text='сканирую…')

        def work():
            try:
                mods = scan_folder(folder)
            except Exception as e:
                self.ui_queue.put(('mods', str(e)))
                return
            self.ui_queue.put(('mods', mods))

        threading.Thread(target=work, daemon=True).start()

    def _initial_mods(self):
        self._refresh_mods_from_settings()
        if settings.mods_path:
            self.mods_path_var.set(settings.mods_path)
            self._scan_mods()

    def _apply_mods(self, mods):
        if isinstance(mods, str):
            self.mods_count.config(text='ошибка сканирования')
            self.log('sys', 'Ошибка сканирования модов: ' + mods)
            return
        names = [m.get('name') for m in mods if m.get('name')]
        settings.mods = names
        settings.save()
        self.mods_box.delete(0, tk.END)
        for m in mods[:60]:
            v = (' @ ' + m['version']) if m.get('version') else ''
            self.mods_box.insert(tk.END, '• %s%s' % (m.get('name'), v[:26]))
        self.mods_count.config(text='модов: %d' % len(mods))
        if getattr(self, 'brain', None):
            self.brain.set_mods(names, self.ver_box.get())
        self.log('sys', 'Модов распознано: %d' % len(mods))

    def _refresh_mods_from_settings(self):
        if settings.mods and getattr(self, 'brain', None):
            self.brain.set_mods(settings.mods, self.ver_box.get())
        if settings.mods_path:
            self.mods_path_var.set(settings.mods_path)

    def on_bridge_message(self, msg):
        t = msg.get('type')
        if t == 'chat':
            if msg.get('ui'):
                self.log('sys', msg.get('text', '') if msg.get('sender') != 'Бот-JS'
                         else (msg.get('text', '')))
            else:
                self.log('user', '[%s] %s' % (msg.get('sender', '?'), msg.get('text', '')))
            if getattr(self, 'brain', None):
                self.brain.notify('chat', msg)
        elif t == 'status':
            self.connected = bool(msg.get('connected'))
            self._ui_connected(bool(msg.get('connected')))
            if getattr(self, 'brain', None):
                self.brain.notify('state', msg)
        elif t == 'state':
            self.latest_state = msg
            self._ui_state(msg)
            if getattr(self, 'brain', None):
                self.brain.notify('state', msg)
        elif t == 'heartbeat':
            self.latest_state = msg
            self._ui_heartbeat(msg)
            if getattr(self, 'brain', None):
                self.brain.notify('state', msg)
        elif t == 'log':
            self.log('dim', msg.get('msg', ''))
        elif t == 'event':
            n = msg.get('name')
            if n == 'death':
                self.log('sys', '☠ Бот погиб!')
            elif n == 'respawn':
                self.log('sys', 'Бот возродился')
            elif n == 'playerJoin':
                self.log('sys', 'В игру зашёл: ' + str(msg.get('data')))
            elif n == 'playerLeft':
                self.log('sys', 'Вышел из игры: ' + str(msg.get('data')))
            if getattr(self, 'brain', None):
                self.brain.notify('event', msg.get('name'))

    def _ui_connected(self, on):
        def do():
            self.dot.configure(fg=C["online"] if on else C["offline"])
            self.state_label.configure(text='в игре' if on else 'не в игре')
            self._enable_conn(not on)
            self.statusbar.config(text='Подключен к LAN-миру' if on else 'Отключен')
            if on:
                self.statusbar.config(text='Подключен к LAN-миру: ' + str(settings.port))
        self.root.after(0, do)

    def _ui_state(self, msg):
        def do():
            pos = msg.get('position') or {}
            self.pos_label.config(text='Позиция: %s %s %s' % (pos.get('x'), pos.get('y'), pos.get('z')))
            self.held_label.config(text='В руке: ' + (msg.get('held') or '—'))
            self.time_label.config(text='Время: ' + msg.get('time', '?'))
            self.hp_bar['value'] = msg.get('health', 0)
            self.food_bar['value'] = msg.get('food', 0)
            self.inv_box.delete(0, tk.END)
            for line in msg.get('inventory', []):
                self.inv_box.insert(tk.END, line)
            self.near_box.delete(0, tk.END)
            for p in msg.get('players', []):
                d = p.get('dist')
                self.near_box.insert(tk.END, '👤 %s (%s м)' % (p.get('name'), d if d is not None else '?'))
            for m in msg.get('mobs', []):
                self.near_box.insert(tk.END, '👾 %s (%s м)' % (m.get('name'), m.get('dist')))
        self.root.after(0, do)

    def _ui_heartbeat(self, msg):
        def do():
            pos = msg.get('pos') or []
            if pos:
                self.pos_label.config(text='Позиция: %s %s %s' % (pos[0], pos[1], pos[2]))
            self.held_label.config(text='В руке: ' + (msg.get('held') or '—'))
            self.hp_bar['value'] = msg.get('health', 0)
            self.food_bar['value'] = msg.get('food', 0)
        self.root.after(0, do)

    def _poll_queue(self):
        try:
            while True:
                kind, data = self.ui_queue.get_nowait()
                if kind == 'port':
                    if data:
                        self.port_entry.delete(0, tk.END)
                        self.port_entry.insert(0, str(data))
                        self.port_label.config(text='найден!')
                        self.statusbar.config(text='Порт LAN-мира: ' + str(data))
                        self.log('sys', 'Найден порт LAN-сервера: ' + str(data))
                    else:
                        self.port_label.config(text='не найден')
                        self.statusbar.config(text='Порт не найден — проверь, что мир открыт для LAN')
                elif kind == 'mods':
                    self._apply_mods(data)
        except Exception:
            pass
        self.root.after(100, self._poll_queue)

    def _on_enter(self, e):
        state = e.state & 0x0001
        if not state:
            self._send_input()
            return 'break'
        return None

    def log(self, kind, text):
        def do():
            self.chat.config(state=tk.NORMAL)
            tag = kind if kind in ('user', 'bot', 'sys', 'dim', 'think') else 'sys'
            if kind == 'user':
                prefix = 'Вы: '
                tag = 'user'
            elif kind == 'bot':
                prefix = '🤖 Кван: '
                tag = 'bot'
            elif kind == 'think':
                prefix = '⏳ Думает…' if not text else ''
                tag = 'think'
            elif kind == 'dim':
                prefix = ''
                tag = 'dim'
            else:
                prefix = ''
                tag = 'sys'
            self.chat.insert(tk.END, prefix + text + '\n', (tag,))
            self.chat.see(tk.END)
            self.chat.config(state=tk.DISABLED)
        self.root.after(0, do)