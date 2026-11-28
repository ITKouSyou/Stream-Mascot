import queue
import numpy as np
import time
import threading
import config
import warnings
from config import CFG

warnings.filterwarnings("ignore", message="invalid value encountered in divide", category=RuntimeWarning)

try:
    import sounddevice as sd
    HAS_AUDIO = True
except ImportError:
    HAS_AUDIO = False

try:
    import librosa
    import noisereduce as nr
    HAS_LIBROSA = True
except ImportError:
    HAS_LIBROSA = False

# ============================================================
# 【升级】WebRTC VAD 语音活动检测
# ============================================================
try:
    import webrtcvad_wheels as webrtcvad
    HAS_VAD = True
except ImportError:
    try:
        import webrtcvad
        HAS_VAD = True
    except ImportError:
        HAS_VAD = False
        print("[音频系统] 未安装 webrtcvad-wheels，将回退到音量阈值模式。")

VAD_SAMPLE_RATE = 16000
VAD_FRAME_MS = 30
VAD_FRAME_SIZE = int(VAD_SAMPLE_RATE * VAD_FRAME_MS / 1000)  # 480 个采样点

_vad = None
_is_voice_active = False
_vad_buffer = []             # 【新增】用于拼凑 30ms 数据的缓冲区
_vad_last_active_time = 0.0  # 【新增】最后一次检测到人声的时间

def _init_vad():
    global _vad
    if not HAS_VAD:
        return
    try:
        _vad = webrtcvad.Vad(2)  # 模式 2：兼顾人声与过滤键盘敲击声
        print("[音频系统] WebRTC VAD 已启用（模式 2）")
    except Exception as e:
        print(f"[音频系统] VAD 初始化失败: {e}")

def _vad_process(mono_f32, sr):
    global _is_voice_active, _vad_buffer, _vad_last_active_time
    if _vad is None:
        return
    
    # 1. 重采样至 16000Hz (VAD 硬性要求)
    if sr != VAD_SAMPLE_RATE:
        n_out = int(len(mono_f32) * VAD_SAMPLE_RATE / sr)
        if n_out == 0:
            return
        resampled = np.interp(
            np.linspace(0, len(mono_f32) - 1, n_out),
            np.arange(len(mono_f32)),
            mono_f32
        ).astype(np.float32)
    else:
        resampled = mono_f32

    # 2. 累积到缓冲区
    _vad_buffer.extend(resampled)

    # 3. 只要缓冲区够 480 个点，就切一个 30ms 的帧出来判定
    frame_size = VAD_FRAME_SIZE
    while len(_vad_buffer) >= frame_size:
        frame_f32 = np.array(_vad_buffer[:frame_size], dtype=np.float32)
        _vad_buffer = _vad_buffer[frame_size:]  # 保留剩下的数据
        
        int16_data = (np.clip(frame_f32, -1.0, 1.0) * 32767).astype(np.int16).tobytes()
        try:
            if _vad.is_speech(int16_data, VAD_SAMPLE_RATE):
                _vad_last_active_time = time.time()
        except Exception:
            pass

    # 4. 如果最近 300ms 内检测到过人声，则认为当前处于说话状态（平滑处理）
    if time.time() - _vad_last_active_time < 0.3:
        _is_voice_active = True
    else:
        _is_voice_active = False

# ============================================================
# 共享音频流与音量检测
# ============================================================
MIC_ENABLED = CFG["global"]["mic"]["enabled"] and HAS_AUDIO
current_volume = 0.0
is_singing = False

_thread = None
_stop_event = threading.Event()
_stream = None
_stream_sr = 44100
_current_device_name = None
_audio_buffer = []
MAX_BUFFER_SIZE = 22050
_last_data_time = time.time()

_last_calc_time = 0.0
_sing_counter = 0
_last_sing_time = 0.0

_state_lock = threading.Lock()

_stt_sink = None
_stt_sink_lock = threading.Lock()

def set_stt_sink(fn):
    global _stt_sink
    with _stt_sink_lock:
        _stt_sink = fn

def clear_stt_sink():
    global _stt_sink
    with _stt_sink_lock:
        _stt_sink = None

def _is_wdm_ks(idx):
    try:
        d = sd.query_devices(idx)
        api = sd.query_hostapis(d['hostapi'])
        return 'WDM-KS' in api['name']
    except Exception:
        return False

def get_all_input_devices():
    if not HAS_AUDIO: return [(-1, "系统默认设备")]
    try:
        devices = sd.query_devices()
        result = [(-1, "系统默认设备 (跟随 Windows 切换)")]
        seen_names = set()
        ignore_keywords = ["Microsoft 声音映射器", "主声音捕获驱动程序", "Sound Mapper", "Primary Sound Capture", "默认", "Default"]

        for i, d in enumerate(devices):
            if d['max_input_channels'] > 0:
                if _is_wdm_ks(i):
                    continue
                name = d['name']
                if any(kw in name for kw in ignore_keywords):
                    continue
                if name not in seen_names:
                    seen_names.add(name)
                    result.append((i, name))
        return result
    except Exception:
        return [(-1, "系统默认设备")]

def _input_device_candidates(target_id):
    candidates = []
    try:
        devs = sd.query_devices()
    except Exception:
        devs = []

    target_name = None
    if target_id is not None and target_id != -1:
        try:
            target_name = sd.query_devices(target_id)['name']
        except Exception:
            target_name = None

    if target_name:
        for i, d in enumerate(devs):
            try:
                if d['max_input_channels'] > 0 and d['name'] == target_name and not _is_wdm_ks(i):
                    candidates.append(i)
            except Exception:
                continue

    if target_id is not None and target_id != -1:
        candidates.append(target_id)
    candidates.append(None)

    seen, out = set(), []
    for c in candidates:
        key = 'default' if c is None else str(c)
        if key not in seen:
            seen.add(key)
            out.append(c)
    return out

def audio_callback(indata, frames, time_info, status):
    global current_volume, _audio_buffer, _last_data_time
    if status: pass

    _last_data_time = time.time()
    mono = indata[:, 0].astype(np.float32)
    _audio_buffer.extend(mono)
    if len(_audio_buffer) > MAX_BUFFER_SIZE:
        _audio_buffer = _audio_buffer[-MAX_BUFFER_SIZE:]

    volume = np.linalg.norm(indata) / np.sqrt(len(indata))
    volume = min(volume * 20.0, 1.0)
    if volume > current_volume:
        current_volume = current_volume * 0.3 + volume * 0.7
    else:
        current_volume = current_volume * 0.8 + volume * 0.2

    # 【核心】进行 VAD 人声检测
    _vad_process(mono, _stream_sr)

    # 转发同一路音频给语音识别
    with _stt_sink_lock:
        sink = _stt_sink
    if sink is not None:
        try:
            sink(mono.copy(), _stream_sr)
        except Exception:
            pass

def _try_open_input(callback):
    target_id = config.CFG["global"]["mic"].get("device_id", -1)
    dev_candidates = _input_device_candidates(target_id)
    base_srs = [44100, 48000, 16000]
    last_err = None

    for dev in dev_candidates:
        try:
            info = sd.query_devices(dev, 'input')
        except Exception:
            info = None
        srs = list(base_srs)
        if info is not None:
            srs = list(dict.fromkeys([int(info['default_samplerate'])] + srs))
            dev_name = info['name']
        else:
            dev_name = str(dev)
        for sr in srs:
            for ch in (1, 2):
                try:
                    st = sd.InputStream(device=dev, callback=callback, channels=ch,
                                        samplerate=sr, blocksize=1024, dtype='float32')
                    st.start()
                    return st, sr, ch, dev, dev_name
                except Exception as e:
                    last_err = e
    raise last_err if last_err is not None else RuntimeError("无法打开任何输入设备")

def _audio_manager(stop_event):
    global _stream, _last_data_time, _audio_buffer, _current_device_name, current_volume
    global is_singing, _sing_counter, _stream_sr

    last_target = None
    _last_err_print = 0.0

    while not stop_event.is_set():
        cfg_mic = config.CFG["global"]["mic"]
        target_id = cfg_mic.get("device_id", -1)

        if _stream is not None and last_target != target_id:
            try:
                _stream.stop()
                _stream.close()
            except: pass
            _stream = None
            last_target = None
            with _state_lock:
                current_volume = 0.0
                is_singing = False
                _sing_counter = 0
                _audio_buffer = []
            stop_event.wait(0.5)

        if _stream is None:
            now = time.time()
            try:
                _stream, _stream_sr, used_ch, used_dev, used_name = _try_open_input(audio_callback)
                _current_device_name = used_name
                last_target = target_id
                print(f"[音频系统] 麦克风监听已启动，当前设备: {used_name} (采样率 {_stream_sr}Hz, {used_ch}声道)")
                _last_data_time = time.time()
                with _state_lock:
                    _audio_buffer = []
                    for _ in range(int(_stream_sr * 0.1)):
                        _audio_buffer.append(0.0)
                _last_err_print = 0.0
            except Exception as e:
                if now - _last_err_print > 5.0:
                    _last_err_print = now
                    print(f"[音频系统] 麦克风打开失败: {e}，5 秒后自动重试...")
                stop_event.wait(1.0)
            continue

        if time.time() - _last_data_time > 2.0:
            print("[音频系统] 音频流中断，正在尝试重连...")
            try:
                _stream.stop()
                _stream.close()
            except: pass
            _stream = None
            with _state_lock:
                current_volume = 0.0
                _audio_buffer = []
                is_singing = False
                _sing_counter = 0

        stop_event.wait(0.5)

_latest_typing = False
_latest_clicking = False
_analysis_thread = None
_analysis_stop = threading.Event()

def _calc_singing_state(is_typing, is_clicking):
    global is_singing, _last_calc_time, _sing_counter, _audio_buffer, _last_sing_time

    if _stream is None or not HAS_LIBROSA or not MIC_ENABLED:
        with _state_lock:
            _sing_counter = 0
            is_singing = False
        return

    now = time.time()
    if now - _last_calc_time < 0.5: return
    _last_calc_time = now

    if is_typing or is_clicking:
        with _state_lock:
            _sing_counter = max(_sing_counter - 1, 0)
            if _sing_counter < 6: is_singing = False
        return

    sensitivity = config.CFG["global"].get("singing_sensitivity", 50.0)
    use_denoise = config.CFG["global"]["mic"].get("denoise", True)

    with _state_lock:
        buf_copy = list(_audio_buffer)
        vol = current_volume

    if vol > 0.08 and len(buf_copy) > 8000:
        try:
            y = np.array(buf_copy, dtype=np.float32)
            if use_denoise:
                y_denoised = nr.reduce_noise(y=y, sr=44100, stationary=False)
                if np.isnan(y_denoised).any():
                    y_denoised = y
            else:
                y_denoised = y

            pitches, magnitudes = librosa.piptrack(y=y_denoised, sr=44100, fmin=80, fmax=1000)
            f0_seq = []
            for t in range(pitches.shape[1]):
                index = magnitudes[:, t].argmax()
                pitch = pitches[index, t]
                mag = magnitudes[index, t]
                if 80 < pitch < 1000 and mag > 0.1:
                    f0_seq.append(pitch)

            if len(f0_seq) > 15:
                pitch_diffs = np.abs(np.diff(f0_seq))
                stable_ratio = np.sum(pitch_diffs < 5.0) / len(pitch_diffs)
                required_ratio = max(0.16, 1.0 - (sensitivity / 120.0))
                with _state_lock:
                    if stable_ratio > required_ratio:
                        _sing_counter = min(_sing_counter + 2, 12)
                        _last_sing_time = now
                    else:
                        _sing_counter = max(_sing_counter - 2, 0)
        except Exception:
            pass
    else:
        with _state_lock:
            _sing_counter = max(_sing_counter - 2, 0)

    with _state_lock:
        if now - _last_sing_time > 1.5:
            _sing_counter = 0

        is_singing = _sing_counter >= 6

def _analysis_loop():
    _last_ts = 0.0
    while not _analysis_stop.is_set():
        with _state_lock:
            t = _latest_typing
            c = _latest_clicking
        _calc_singing_state(t, c)
        if time.time() - _last_ts < 0.5:
            _analysis_stop.wait(0.05)
        _last_ts = time.time()

def update_singing_state(is_typing, is_clicking):
    global _latest_typing, _latest_clicking, _analysis_thread
    with _state_lock:
        _latest_typing = is_typing
        _latest_clicking = is_clicking
    if _analysis_thread is None or not _analysis_thread.is_alive():
        _analysis_stop.clear()
        _analysis_thread = threading.Thread(target=_analysis_loop, daemon=True)
        _analysis_thread.start()

def start_mic():
    global _thread, _stop_event, is_singing, _sing_counter, current_volume, _audio_buffer
    global _vad_buffer, _vad_last_active_time
    if not MIC_ENABLED: return None

    # 重置 VAD 状态
    _vad_buffer = []
    _vad_last_active_time = 0.0
    _init_vad()

    if _thread is not None and _thread.is_alive():
        _stop_event.set()
        _thread.join(timeout=2.0)

    with _state_lock:
        is_singing = False
        _sing_counter = 0
        current_volume = 0.0
        _audio_buffer = []

    _stop_event = threading.Event()
    _thread = threading.Thread(target=_audio_manager, args=(_stop_event,), daemon=True)
    _thread.start()

    def _warmup():
        try:
            dummy_audio = np.zeros(16000, dtype=np.float32)
            librosa.piptrack(y=dummy_audio, sr=44100, fmin=80, fmax=1000)
            if config.CFG["global"]["mic"].get("denoise", True):
                nr.reduce_noise(y=dummy_audio, sr=44100)
        except: pass
    threading.Thread(target=_warmup, daemon=True).start()

    return _thread

def stop_mic(stream_thread):
    global _thread, _stop_event, _stream, is_singing, _sing_counter, _analysis_thread
    _analysis_stop.set()
    if _analysis_thread is not None:
        _analysis_thread.join(timeout=1.0)
        _analysis_thread = None

    if _thread is not None:
        _stop_event.set()
        _thread.join(timeout=2.0)
        _thread = None

    if _stream:
        try:
            _stream.stop()
            _stream.close()
        except: pass
        _stream = None

    with _state_lock:
        is_singing = False
        _sing_counter = 0
        current_volume = 0.0

def get_volume():
    return current_volume

def get_is_voice_active():
    """供主循环调用：VAD 是否检测到当前有人声"""
    return _is_voice_active

def get_is_singing():
    with _state_lock:
        return is_singing