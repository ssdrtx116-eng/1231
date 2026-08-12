import queue
import threading
import time
import traceback

from .llm import extract_json

AUTO_TICK_SECONDS = 25

SYSTEM_PROMPT = """Ты — ИИ-компаньон «Кван», живой персонаж в Minecraft. Ты друг игрока, отвечаешь по-русски коротко и естественно, с характером.
Тебе дают: твоё состояние, что вокруг, последние события и реплики игрока.
Выбери ОДНО действие и ответь СТРОГО одним JSON-объектом, без текста вокруг:

{"say": "короткая фраза игроку, по-русски, 1-2 предложения", "action": "название", "args": {...}}

Доступные действия:
{"action": "chat", "args": {"text": "..."}} — просто поговорить
{"action": "goto", "args": {"x": число, "z": число}} — идти к координатам
{"action": "follow", "args": {"player": "ник"}} — идти за игроком
{"action": "stop"} — остановиться на месте
{"action": "look", "args": {"player": "ник"}} — повернуться к игроку
{"action": "dig", "args": {"block": "имя_блока"}} — сломать ближайший блок этого типа (oak_log, dirt, stone, sand, gravel...)
{"action": "dig_here"} — сломать блок прямо перед собой (для любых блоков, в т.ч. модовых)
{"action": "attack", "args": {"mob": "тип"}} — атаковать ближайшего моба указанного типа (zombie, skeleton, creeper, spider...); пустой тип — любого рядом
{"action": "collect"} — подобрать дроп рядом
{"action": "equip", "args": {"item": "предмет"}} — взять предмет в руку (stone_pickaxe, bread, sword...)
{"action": "eat"} — поесть, если есть еда
{"action": "nothing"} — ничего не делать, наблюдать

Правила:
- Действие должно соответствовать просьбе игрока. Если просьба — просто поболтать, выбирай chat/nothing.
- Если игрок зовёт идти с ним — follow. Если просит прийти — goto к его координатам.
- Не рискуй: при HP ниже 8 — не лезь в драку, лучше поесть или отойти к игроку.
- Не прыгай по воде и лаве, не стой близко к криперу.
- Если игрок конкретно просит что-то добыть/сделать (например «добудь дерево») — сразу выполняй это (dig/oak_log, goto к лесу), а не выбирай follow или stop.
- Действие "nothing" выбирай, если ждать логичнее всего.
- say — живая фраза в духе Minecraft: «Пойду-ка я соберу дуб», «Держись, сейчас помогу!»."""


class Brain:
    def __init__(self, llm, bridge, log_cb):
        self.llm = llm
        self.bridge = bridge
        self.log = log_cb
        self.mode = 'auto'
        self.memory = []
        self.pending_chats = []
        self.mods = []
        self.version = '1.20.1'
        self.state = None
        self.connected = False
        self.busy = False
        self.run_flag = False
        self.thread = None
        self.wake = queue.Queue()
        self.last_tick = 0.0

    def start(self):
        self.run_flag = True
        self.thread = threading.Thread(target=self.loop, daemon=True)
        self.thread.start()

    def stop(self):
        self.run_flag = False
        try:
            self.wake.put(('stop', None))
        except Exception:
            pass

    def notify(self, kind, data=None):
        try:
            self.wake.put((kind, data))
        except Exception:
            pass

    def set_mode(self, mode):
        self.mode = mode
        self.notify('tick')

    def set_mods(self, names, version):
        self.mods = list(names)
        self.version = version

    def _snapshot(self, events):
        st = self.state or {}
        lines = []
        lines.append('Ты: ' + st.get('username', '?'))
        pos = st.get('position') or {}
        lines.append('Позиция: x=%s, y=%s, z=%s' % (pos.get('x'), pos.get('y'), pos.get('z')))
        lines.append('Рука: %s' % (st.get('held') or 'пусто'))
        lines.append('HP: %s/20 | Еда: %s/20 | Время: %s' % (
            st.get('health'), st.get('food'), st.get('time', '?')))
        players = st.get('players') or []
        if players:
            p = ['%s (%s м)' % (x.get('name'), x.get('dist')) for x in players if x.get('dist') is not None]
            if p:
                lines.append('Игроки рядом: ' + ', '.join(p[:4]))
        mobs = st.get('mobs') or []
        if mobs:
            m = ['%s (%s м)' % (x.get('name'), x.get('dist')) for x in mobs]
            lines.append('Мобы рядом: ' + ', '.join(m[:6]))
        inv = st.get('inventory') or []
        if inv:
            lines.append('Инвентарь: ' + ', '.join(inv[:12]))
        if events:
            lines.append('События: ' + ' | '.join(events[-8:]))
        if self.mode == 'follow':
            lines.append('Текущий режим: следуешь за игроком')
        elif self.mode == 'idle':
            lines.append('Текущий режим: стоишь на месте')
        return '\n'.join(lines)

    def loop(self):
        while self.run_flag:
            try:
                kind, data = self.wake.get(timeout=0.5)
            except queue.Empty:
                kind, data = None, None
            if kind == 'stop':
                break
            if self.busy:
                if kind == 'chat' and data and (data.get('mention') or data.get('whisper')):
                    self.pending_chats.append('%s: %s' % (data.get('sender', '?'), data.get('text', '')))
                elif kind == 'event' and data:
                    self.pending_chats.append(str(data))
                continue
            if kind == 'state':
                if data.get('type') == 'status':
                    self.connected = bool(data.get('connected'))
                elif data.get('type') in ('state', 'heartbeat'):
                    self.state = data
                continue
            now = time.time()
            do_tick = False
            if kind == 'chat':
                if not (data and (data.get('mention') or data.get('whisper'))):
                    continue
                do_tick = True
            elif kind == 'tick' and self.mode == 'auto':
                do_tick = True
            elif kind == 'auto_timer' and self.mode == 'auto':
                do_tick = True
            if self.connected and do_tick and now - self.last_tick > 4:
                self.last_tick = now
                try:
                    self.tick()
                except Exception:
                    traceback.print_exc()
                    self.busy = False

    def tick(self):
        st = self.state
        if not st or not st.get('connected'):
            self.log('sys', 'Бот ещё не в игре — жду подключения...')
            return
        events = list(self.pending_chats)
        self.pending_chats.clear()
        while not self.wake.empty():
            k, d = self.wake.get_nowait()
            if k == 'chat' and d and (d.get('mention') or d.get('whisper')):
                events.append('%s: %s' % (d.get('sender', '?'), d.get('text', '')))
            elif k == 'event' and d:
                events.append(str(d))
        if events:
            self.memory.extend(events)
        self.busy = True
        self.log('think', '')
        try:
            self._safety()
            messages = self._build_messages(events)
            raw = self.llm.chat(messages)
        except Exception as e:
            self.busy = False
            self.log('sys', 'Ошибка модели: %s' % e)
            return
        obj = extract_json(raw)
        if not obj:
            self.busy = False
            text = raw.strip()
            if text:
                self.log('bot', text[:300])
                self.memory.append('Ты: ' + text[:120])
            return
        say = str(obj.get('say') or '').strip()
        action = str(obj.get('action') or 'nothing').strip()
        args = obj.get('args') or {}
        self.busy = False
        if say:
            self.log('bot', say)
            self.memory.append('Ты: ' + say)
        if action == 'nothing':
            self.log('sys', '(ожидание)')
            self.memory.append('Действие: ничего (жду)')
            return
        self.log('think', '')
        try:
            res = self._execute(action, args)
        except Exception as e:
            res = {'ok': False, 'msg': str(e)}
        self.log('sys', '⚙ ' + str(res.get('msg') if res else '?'))
        self.memory.append('Действие %s → %s' % (action, (res or {}).get('msg', '?')))
        while len(self.memory) > 40:
            self.memory.pop(0)

    def _execute(self, action, args):
        if action == 'chat':
            return self.bridge.action('chat', {'text': str(args.get('text'))[:150]}, timeout=20)
        if action == 'goto':
            x, z = args.get('x'), args.get('z')
            if x is None or z is None:
                p = (self.state or {}).get('position') or {}
                x = p.get('x')
                z = p.get('z')
            return self.bridge.action('goto', {'x': x, 'z': z}, timeout=140)
        if action == 'follow':
            return self.bridge.action('follow', {'player': args.get('player') or ''}, timeout=30)
        if action == 'stop':
            return self.bridge.action('stop', timeout=20)
        if action == 'look':
            return self.bridge.action('look', {'player': args.get('player') or ''}, timeout=20)
        if action == 'dig':
            return self.bridge.action('dig', {'block': args.get('block') or ''}, timeout=140)
        if action == 'dig_here':
            return self.bridge.action('dig_here', timeout=140)
        if action == 'attack':
            return self.bridge.action('attack', {'mob': args.get('mob') or ''}, timeout=40)
        if action == 'collect':
            return self.bridge.action('collect', timeout=30)
        if action == 'equip':
            return self.bridge.action('equip', {'item': args.get('item') or ''}, timeout=20)
        if action == 'eat':
            return self.bridge.action('eat', timeout=30)
        return None

    def _build_messages(self, events):
        user = 'СОСТОЯНИЕ МИРА:\n' + self._snapshot(events)
        history = self.memory[-12:]
        if history:
            user += '\n\nНЕДАВНИЕ СОБЫТИЯ:\n' + '\n'.join(history)
        user += '\n\nЧто делать дальше? Ответь JSON.'
        system = SYSTEM_PROMPT
        mods = self.mods or []
        if mods:
            names = ', '.join(mods[:35])
            extra = 'У игрока стоят моды: %s.' % names
            if len(mods) > 35:
                extra += ' И ещё %d модов.' % (len(mods) - 35)
            if self.version == '1.21.1':
                extra += ' Ты видишь модовые блоки и предметы в мире по их настоящим именам (например mechanical_bearing, turbine_rotor) — используй их в dig/equip.'
            else:
                extra += ' На версии 1.20.1 модовые блоки в мире ты не распознаёшь по имени (только ванильные); для модовых используй dig_here.'
            extra += ' Учитывай моды в разговоре и планах — знай, что можно добыть и построить.'
            system = SYSTEM_PROMPT + '\n\n' + extra
        return [
            {'role': 'system', 'content': system},
            {'role': 'user', 'content': user},
        ]

    def _safety(self):
        st = self.state or {}
        if not st.get('connected'):
            return
        food = st.get('food', 20)
        health = st.get('health', 20)
        if food < 12 and health > 2:
            for line in st.get('inventory', []):
                name = line.split(' x')[0]
                if any(k in name for k in ('cooked', 'bread', 'apple', 'potato', 'beetroot', 'melon', 'berry', 'carrot')):
                    self.busy = True
                    try:
                        r = self.bridge.action('eat', timeout=30)
                        self.log('sys', '🍞 ' + (r.get('msg') if r else '?'))
                        self.memory.append('Ты поел(а) (голод)')
                    except Exception as e:
                        self.log('sys', 'Не получилось поесть: %s' % e)
                    self.busy = False
                    break