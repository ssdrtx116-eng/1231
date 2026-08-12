import json
import threading

from llama_cpp import Llama


def extract_json(text):
    i = text.find('{')
    if i < 0:
        return None
    depth = 0
    in_str = False
    esc = False
    for j in range(i, len(text)):
        c = text[j]
        if in_str:
            if esc:
                esc = False
            elif c == '\\':
                esc = True
            elif c == '"':
                in_str = False
        else:
            if c == '"':
                in_str = True
            elif c == '{':
                depth += 1
            elif c == '}':
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(text[i:j + 1])
                    except Exception:
                        return None
    return None


class LLM:
    def __init__(self, model_path, n_gpu_layers=0, n_ctx=4096, n_threads=8):
        self.path = model_path
        self.n_gpu_layers = n_gpu_layers
        self.n_ctx = n_ctx
        self.n_threads = n_threads
        self.model = None
        self.lock = threading.Lock()

    @property
    def loaded(self):
        return self.model is not None

    def ensure(self):
        if self.model is None:
            if not self.path:
                raise RuntimeError('Модель не выбрана. Положи .gguf в models/ или запусти download_model.bat')
            self.model = Llama(
                model_path=self.path,
                n_ctx=self.n_ctx,
                n_gpu_layers=self.n_gpu_layers,
                n_threads=self.n_threads,
                n_batch=512,
                use_mmap=True,
                flash_attn=True,
                verbose=False,
            )
        return self.model

    def chat(self, messages, max_tokens=240, temperature=0.7):
        with self.lock:
            m = self.ensure()
            r = m.create_chat_completion(
                messages=messages,
                max_tokens=max_tokens,
                temperature=temperature,
                top_p=0.9,
                top_k=40,
                repeat_penalty=1.15,
                stop=['<|im_end|>', '<|im_start|>'],
            )
        return r['choices'][0]['message']['content']

    def switch_model(self, path):
        with self.lock:
            if path == self.path and self.model is not None:
                return
            old = self.model
            self.model = None
            if old is not None:
                import gc
                del old
                gc.collect()
            self.path = path
            self.ensure()