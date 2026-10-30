"""在用户自己的电脑上启动并广播 MuseTalk 推理服务。"""

import socket
import threading

import uvicorn
from zeroconf import ServiceInfo, Zeroconf

from .main import TOKEN, app
from .network import local_ip


def main() -> None:
    if not TOKEN:
        raise SystemExit("数字人本机令牌未设置，请通过 tools/start-local-avatar.ps1 启动")
    address = local_ip()
    info = ServiceInfo(
        "_miaoban-avatar._tcp.local.",
        "Miaoban-Avatar._miaoban-avatar._tcp.local.",
        addresses=[socket.inet_aton(address)],
        port=18080,
        server="miaoban-avatar.local.",
    )
    zeroconf = Zeroconf()
    stop = threading.Event()

    def refresh_address() -> None:
        """网络切换后更新发现记录，手机不用重装 APK。"""
        nonlocal address
        while not stop.wait(15):
            try:
                current = local_ip()
                if current != address:
                    info.addresses = [socket.inet_aton(current)]
                    zeroconf.update_service(info)
                    address = current
                    print(f"数字人局域网地址已更新：http://{address}:18080", flush=True)
            except Exception:
                # 网络临时断开时保留上一次可用地址，下一轮继续发现。
                pass

    try:
        zeroconf.register_service(info)
        threading.Thread(target=refresh_address, daemon=True).start()
        print(f"喵伴数字人服务已广播：http://{address}:18080", flush=True)
        uvicorn.run(app, host="0.0.0.0", port=18080, workers=1)
    finally:
        stop.set()
        zeroconf.unregister_service(info)
        zeroconf.close()


if __name__ == "__main__":
    main()
