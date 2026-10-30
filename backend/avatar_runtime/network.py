"""选择手机所在局域网的地址，避开 Tailscale 和虚拟网卡。"""

import ipaddress
import socket

import psutil


def local_ip() -> str:
    interfaces = psutil.net_if_addrs()
    for name, addresses in interfaces.items():
        if not any(label in name.lower() for label in ("wlan", "wi-fi", "wifi", "无线")):
            continue
        for address in addresses:
            if address.family != socket.AF_INET:
                continue
            ip = ipaddress.ip_address(address.address)
            if ip.is_private and not ip.is_link_local and not ip.is_loopback:
                return address.address
    # 台式机使用有线局域网时沿用系统默认路由。
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
        client.connect(("8.8.8.8", 80))
        return client.getsockname()[0]


if __name__ == "__main__":
    print(local_ip())
