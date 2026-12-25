"""局域网 mDNS 广播，让手机端的喵伴 APP 自动发现后端地址。

后端启动后在局域网广播 ``_miaoban._tcp.local`` 服务，手机 APP 打开
「设备与设置」时无需手动输入 IP 即可自动填入地址。若 zeroconf 未安装或
网络禁用组播，所有异常都会被静默吞掉，不影响主服务。
"""
from __future__ import annotations

import logging
import socket
import threading
from contextlib import suppress

logger = logging.getLogger("miaoban.infra.discovery")

SERVICE_TYPE = "_miaoban._tcp.local."
SERVICE_NAME = "Miaoban Backend._miaoban._tcp.local."
UDP_DISCOVERY_PORT = 18888
UDP_DISCOVERY_MAGIC = b"MIAOBAN_DISCOVER"


class _UdpDiscoveryResponder:
    """轻量级 UDP 局域网发现应答器（无第三方依赖，兼容手机热点 / Windows 移动热点 / 家用路由器）。"""

    def __init__(self, http_port: int, udp_port: int = UDP_DISCOVERY_PORT) -> None:
        self.http_port = http_port
        self.udp_port = udp_port
        self._stop = threading.Event()
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> bool:
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.bind(("0.0.0.0", self.udp_port))
            sock.settimeout(0.5)
            self._sock = sock
            self._thread = threading.Thread(
                target=self._serve,
                name="miaoban-udp-discovery",
                daemon=True,
            )
            self._thread.start()
            logger.info("UDP 局域网发现已启动：0.0.0.0:%d -> HTTP :%d", self.udp_port, self.http_port)
            return True
        except Exception as exc:
            logger.warning("UDP 局域网发现启动失败：%s", exc)
            self.stop()
            return False

    def _serve(self) -> None:
        assert self._sock is not None
        reply = f"MIAOBAN_OK:{self.http_port}".encode("ascii")
        while not self._stop.is_set():
            try:
                data, addr = self._sock.recvfrom(256)
            except socket.timeout:
                continue
            except OSError:
                break
            if data.strip().startswith(UDP_DISCOVERY_MAGIC):
                with suppress(OSError):
                    self._sock.sendto(reply, addr)

    def stop(self) -> None:
        self._stop.set()
        if self._sock is not None:
            with suppress(Exception):
                self._sock.close()
            self._sock = None


def _lan_ips() -> list[str]:
    """返回非回环、非链路本地的 IPv4 地址（用于 mDNS 广播）。"""
    ips: list[str] = []
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None):
            ip = info[4][0]
            if ":" in ip:  # 暂时只广播 IPv4
                continue
            if ip.startswith("127.") or ip.startswith("169.254."):
                continue
            ips.append(ip)
    except Exception as exc:  # pragma: no cover - 极端环境下的兜底
        logger.warning("获取本机 IP 失败：%s", exc)
    if not ips:
        ips.append("127.0.0.1")
    return ips


def start_discovery(port: int = 8000):
    """启动 UDP 局域网发现 + mDNS 广播，返回句柄（关闭时传给 stop_discovery）。"""
    udp = _UdpDiscoveryResponder(http_port=port)
    udp.start()

    zc = None
    try:
        from zeroconf import Zeroconf, ServiceInfo
    except Exception as exc:
        logger.warning("zeroconf 未安装，跳过 mDNS 广播：%s", exc)
        return (zc, udp)
    try:
        zc = Zeroconf()
        addresses = [socket.inet_aton(ip) for ip in _lan_ips()]
        info = ServiceInfo(
            SERVICE_TYPE,
            SERVICE_NAME,
            addresses=addresses,
            port=port,
            properties={"path": "/", "app": "miaoban"},
            server="miaoban-backend.local.",
        )
        zc.register_service(info)
        logger.info("mDNS 广播已启动：%s -> %s:%d", SERVICE_TYPE, addresses, port)
    except Exception as exc:
        logger.warning("mDNS 广播启动失败：%s", exc)
        if zc is not None:
            with suppress(Exception):
                zc.close()
            zc = None
    return (zc, udp)


def stop_discovery(handle) -> None:
    """关闭 UDP 局域网发现与 mDNS 广播。"""
    if handle is None:
        return
    if isinstance(handle, tuple):
        zc, udp = handle
        if udp is not None:
            udp.stop()
        if zc is not None:
            with suppress(Exception):
                zc.unregister_all_services()
            with suppress(Exception):
                zc.close()
        return
    with suppress(Exception):
        handle.unregister_all_services()
    with suppress(Exception):
        handle.close()
