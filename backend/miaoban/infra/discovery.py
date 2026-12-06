"""局域网 mDNS 广播，让手机端的喵伴 APP 自动发现后端地址。

后端启动后在局域网广播 ``_miaoban._tcp.local`` 服务，手机 APP 打开
「设备与设置」时无需手动输入 IP 即可自动填入地址。若 zeroconf 未安装或
网络禁用组播，所有异常都会被静默吞掉，不影响主服务。
"""
from __future__ import annotations

import logging
import socket
from contextlib import suppress

logger = logging.getLogger("miaoban.infra.discovery")

SERVICE_TYPE = "_miaoban._tcp.local."
SERVICE_NAME = "Miaoban Backend._miaoban._tcp.local."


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
    """启动 mDNS 广播，返回 Zeroconf 实例（关闭时传给 stop_discovery）。"""
    try:
        from zeroconf import Zeroconf, ServiceInfo
    except Exception as exc:
        logger.warning("zeroconf 未安装，跳过 mDNS 广播：%s", exc)
        return None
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
        return zc
    except Exception as exc:
        logger.warning("mDNS 广播启动失败：%s", exc)
        with suppress(Exception):
            zc.close()
        return None


def stop_discovery(zc) -> None:
    """关闭 mDNS 广播。"""
    if zc is None:
        return
    with suppress(Exception):
        zc.unregister_all_services()
    with suppress(Exception):
        zc.close()
