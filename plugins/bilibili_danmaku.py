# plugins/bilibili_danmaku.py
import asyncio
import threading
import config
import blivedm
import blivedm.models.web as web_models

# 全局控制变量，用于管理后台事件循环和停止信号
_stop_event = threading.Event()
_loop = None
_async_task = None
_thread = None  # 新增：保存线程引用，用于强制等待其结束

class MyHandler(blivedm.BaseHandler):
    def __init__(self, context):
        super().__init__()
        self.context = context

    def _on_danmaku(self, client, message: web_models.DanmakuMessage):
        text = message.msg
        username = message.uname
        print(f"[B站弹幕] {username}: {text}")

        if "谢谢" in text or "比心" in text:
            self.context["trigger_expression"]("heart")
            self.context["emit_text"](f"感谢 {username} 的弹幕！")
        elif "生气" in text or "靠" in text:
            self.context["trigger_expression"]("angry")
        elif "哭" in text or "呜呜" in text:
            self.context["trigger_expression"]("cry")
        elif "震惊" in text or "卧槽" in text:
            self.context["trigger_expression"]("surprised")


def on_load(context):
    global _loop, _async_task, _thread
    room_id = config.CFG["global"].get("bilibili_room_id", "").strip()
    if not room_id:
        print("[B站插件] 未配置房间号，插件处于休眠状态。")
        return

    # 【核心修复】每次加载前，先彻底清理并等待旧线程退出
    on_unload(context)
    _stop_event.clear()

    def run_thread():
        global _loop, _async_task
        # 在子线程中创建独立的事件循环
        _loop = asyncio.new_event_loop()
        asyncio.set_event_loop(_loop)

        async def client_loop():
            while not _stop_event.is_set():
                client = blivedm.BLiveClient(int(room_id))
                handler = MyHandler(context)
                client.set_handler(handler)
                
                try:
                    client.start()
                    print(f"[B站插件] 正在连接直播间: {room_id}")
                    await client.join()
                except asyncio.CancelledError:
                    # 收到停止信号（如重新加载插件时）
                    break
                except Exception as e:
                    # 捕获网络错误或连接失败（包含断网时的 InitError）
                    print(f"[B站插件] 连接失败/中断: {e}")
                finally:
                    try:
                        # 安全关闭客户端
                        await client.stop_and_close()
                    except Exception:
                        pass
                
                if _stop_event.is_set():
                    break
                    
                print("[B站插件] 连接已断开，将在 10 秒后自动重试...")
                # 分段 sleep，如果在等待时用户右键重新加载，能迅速响应停止信号
                for _ in range(10):
                    if _stop_event.is_set():
                        break
                    await asyncio.sleep(1)

        # 将异步循环包装为 Task 并运行
        _async_task = _loop.create_task(client_loop())
        try:
            _loop.run_until_complete(_async_task)
        except asyncio.CancelledError:
            pass
        finally:
            _loop.close()
            _loop = None

    _thread = threading.Thread(target=run_thread, daemon=True)
    _thread.start()
    print(f"[B站插件] 弹幕监听线程已启动（房间 {room_id}）")


def on_unload(context):
    """由 plugin_manager 调用：在程序重启或右键重载时安全释放旧线程"""
    global _loop, _async_task, _thread
    _stop_event.set()
    
    if _loop and _loop.is_running():
        def _cancel():
            if _async_task and not _async_task.done():
                _async_task.cancel()
        try:
            # 通知事件循环取消任务
            _loop.call_soon_threadsafe(_cancel)
        except RuntimeError:
            pass

    # 【核心修复】强制等待线程真正结束（最多等 2 秒）
    # 防止旧的连接还没断开，新的连接又启动，导致一条弹幕被多次接收
    if _thread and _thread.is_alive():
        _thread.join(timeout=2.0)
    _thread = None