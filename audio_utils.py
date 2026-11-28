import queue
import numpy as np
import time
import threading
import config
import warnings
from config import CFG

# 【新增】屏蔽底层降噪库的除零警告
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

# ============================================================
# 【修复1】全项目只开一个麦克风流。
# 语音识别 (stt_utils) 不再自己开流，改为订阅这里的同一路音频数据，
# 避免两个线程同时打开同一个 WDM-KS 独占麦克风导致 "Failed to create capture pin"。
# ============================================================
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
    """WDM-KS 是独占模式 host API，多路同时打开会报 capture pin 错误，默认避开。"""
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
                # 【修复】独占模式 (WDM-KS) 设备不进下拉列表，防止选中后打不开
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
    """生成尝试打开输入设备的候选顺序：
       1) 与配置设备同名的共享模式设备(MME/WASAPI)
       2) 配置的设备本身
       3) 系统默认设备
    """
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

    # 同名共享模式设备优先（很多 WDM-KS 独占设备存在同名的 MME/WASAPI 入口）
    if target_name:
        for i, d in enumerate(devs):
            try:
                if d['max_input_channels'] > 0 and d['name'] == target_name and not _is_wdm_ks(i):
                    candidates.append(i)
            except Exception:
                continue

    if target_id is not None and target_id != -1:
        candidates.append(target_id)
    candidates.append(None)  # 系统默认设备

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
    mono = indata[:, 0].astype(np.float32)  # 只取左声道
    _audio_buffer.extend(mono)
    if len(_audio_buffer) > MAX_BUFFER_SIZE:
        _audio_buffer = _audio_buffer[-MAX_BUFFER_SIZE:]

    volume = np.linalg.norm(indata) / np.sqrt(len(indata))
    volume = min(volume * 20.0, 1.0)
    if volume > current_volume:
        current_volume = current_volume * 0.3 + volume * 0.7
    else:
        current_volume = current_volume * 0.8 + volume * 0.2

    # 转发同一路音频给语音识别（若已注册）
    with _stt_sink_lock:
        sink = _stt_sink
    if sink is not None:
        try:
            sink(mono.copy(), _stream_sr)
        except Exception:
            pass


def _try_open_input(callback):
    """按 设备->采样率->声道 逐级尝试，返回 (stream, sr, ch, dev, name)。全失败抛最后一个异常。"""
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
            # 设备默认采样率放最前面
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

    last_target = None        # 当前流是按哪个配置设备打开的
    _last_err_print = 0.0

    while not stop_event.is_set():
        cfg_mic = config.CFG["global"]["mic"]
        target_id = cfg_mic.get("device_id", -1)

        # 配置的设备切换了 -> 重开流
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


# ============================================================
# 【修复2】唱歌检测移到独立后台线程。
# 主循环里的 update_singing_state() 只负责记录输入状态并保证线程存活，
# librosa / noisereduce 的重计算（一次几十到几百毫秒）不再阻塞主循环，
# 否则 60fps 窗口会因为持续被拖住而被 Windows 判定“未响应”。
# ============================================================
_latest_typing = False
_latest_clicking = False
_analysis_thread = None
_analysis_stop = threading.Event()


def _calc_singing_state(is_typing, is_clicking):
    """原来的重计算逻辑：每约 0.5 秒在后台线程执行一次。"""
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
            # 后台线程计算，这里慢一点没关系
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
        # 节流：至少隔 0.5 秒算一次，避免吃满 CPU
        if time.time() - _last_ts < 0.5:
            _analysis_stop.wait(0.05)
        _last_ts = time.time()


def update_singing_state(is_typing, is_clicking):
    """主循环每帧调用：只记录输入状态 + 确保后台分析线程存活，开销极低。"""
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
    if not MIC_ENABLED: return None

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


def get_is_singing():
    with _state_lock:
        return is_singing