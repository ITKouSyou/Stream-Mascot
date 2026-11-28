# stt_utils.py
import os
import json
import queue
import threading
import time
import numpy as np
import audio_utils 
import config
from vosk import Model, KaldiRecognizer, SetLogLevel

SetLogLevel(-1)

def _to_16k_int16(chunk_f32, sr):
    """把 float32 单声道数据重采样到 16000Hz 并转 int16（vosk 需要的格式）。"""
    if chunk_f32 is None or len(chunk_f32) == 0:
        return b""
    if sr != 16000:
        n_out = int(round(len(chunk_f32) * 16000 / sr))
        # 使用线性插值，速度极快，不占用大量 CPU，不会卡死主线程
        chunk_f32 = np.interp(
            np.linspace(0, len(chunk_f32) - 1, n_out),
            np.arange(len(chunk_f32)),
            chunk_f32
        ).astype(np.float32)
    chunk_f32 = np.clip(chunk_f32, -1.0, 1.0)
    return (chunk_f32 * 32767.0).astype(np.int16).tobytes()


class SpeechRecognizer:
    def __init__(self, callback):
        self.callback = callback
        self.q = queue.Queue(maxsize=300)
        self.running = True
        self.last_trigger_time = 0

        if not config.CFG["global"]["mic"]["enabled"]:
            self.running = False
            return

        if not os.path.exists("model"):
            print("⚠️ 未找到 Vosk 语音模型！请下载并解压为 'model' 文件夹放在根目录。语音识别已禁用。")
            self.running = False
            return

        try:
            self.model = Model("model")
            self.rec = KaldiRecognizer(self.model, 16000)
        except Exception as e:
            print(f"⚠️ Vosk 模型加载失败: {e}")
            self.running = False
            return

        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _feed(self, mono_f32, sr):
        """audio_utils 的麦克风回调线程会调用这里，只做入队，不做重活。"""
        if not self.running:
            return
        try:
            self.q.put_nowait((mono_f32, sr))
        except queue.Full:
            pass  # 处理不过来时丢弃，不阻塞音频回调

    def _check_and_trigger(self, text):
        now = time.time()
        if text and now - self.last_trigger_time > 2.0:
            self.last_trigger_time = now
            self.callback(text)

    def _run(self):
        try:
            audio_utils.set_stt_sink(self._feed)
            print("[语音识别] 已接入共享麦克风流，可以开始语音识别")

            while self.running:
                item = self.q.get()
                if not self.running:
                    break
                if isinstance(item, str):  # 退出哨兵
                    break
                chunk, sr = item
                if chunk is None or len(chunk) == 0:
                    continue

                data = _to_16k_int16(chunk, sr)
                if not data:
                    continue

                if self.rec.AcceptWaveform(data):
                    result = json.loads(self.rec.Result())
                    text = result.get("text", "").replace(" ", "")
                    self._check_and_trigger(text)
                else:
                    partial = json.loads(self.rec.PartialResult())
                    # 【修复】这里原代码有个小 typo，应该是 partial
                    text = partial.get("partial", "").replace(" ", "") 
                    self._check_and_trigger(text)

        except Exception as e:
            print(f"[语音识别] 运行异常: {e}")
        finally:
            audio_utils.clear_stt_sink()

    def stop(self):
        self.running = False
        try:
            self.q.put_nowait("__EXIT__")
        except queue.Full:
            pass
        if hasattr(self, 'thread') and self.thread and self.thread.is_alive():
            self.thread.join(timeout=1.0)