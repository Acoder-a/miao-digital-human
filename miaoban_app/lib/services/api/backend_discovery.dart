import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:multicast_dns/multicast_dns.dart';

/// 后端在局域网广播的 mDNS 服务类型，APP 据此自动发现地址。
const String kMiaobanServiceType = '_miaoban._tcp.local.';
const int kMiaobanUdpDiscoveryPort = 18888;

/// 通过 UDP 局域网广播快速发现同网段（家用 Wi-Fi / 电脑移动热点 / 手机热点）中的喵伴后端。
Future<String?> _discoverViaUdp({
  Duration timeout = const Duration(milliseconds: 1200),
}) async {
  RawDatagramSocket? socket;
  try {
    socket = await RawDatagramSocket.bind(InternetAddress.anyIPv4, 0);
    socket.broadcastEnabled = true;

    final targets = <InternetAddress>{
      InternetAddress('255.255.255.255'),
      // Windows 移动热点默认网关地址
      InternetAddress('192.168.137.1'),
    };
    try {
      final interfaces = await NetworkInterface.list(
        type: InternetAddressType.IPv4,
      );
      for (final iface in interfaces) {
        for (final addr in iface.addresses) {
          final parts = addr.address.split('.');
          if (parts.length == 4 && parts[0] != '127') {
            targets.add(InternetAddress('${parts[0]}.${parts[1]}.${parts[2]}.255'));
            targets.add(InternetAddress('${parts[0]}.${parts[1]}.${parts[2]}.1'));
          }
        }
      }
    } catch (_) {}

    final completer = Completer<String?>();
    final sub = socket.listen((event) {
      if (event != RawSocketEvent.read || completer.isCompleted) return;
      final dg = socket?.receive();
      if (dg == null) return;
      final text = utf8.decode(dg.data, allowMalformed: true).trim();
      if (text.startsWith('MIAOBAN_OK:')) {
        final port = int.tryParse(text.substring('MIAOBAN_OK:'.length)) ?? 8000;
        final url = 'http://${dg.address.address}:$port';
        if (isPrivateBackendUrl(url)) {
          completer.complete(url);
        }
      }
    });

    final payload = utf8.encode('MIAOBAN_DISCOVER');
    for (final target in targets) {
      try {
        socket.send(payload, target, kMiaobanUdpDiscoveryPort);
      } catch (_) {}
    }

    final result = await completer.future.timeout(timeout, onTimeout: () => null);
    await sub.cancel();
    return result;
  } catch (_) {
    return null;
  } finally {
    socket?.close();
  }
}

/// 在局域网内优先通过 UDP 广播、再通过 mDNS 发现喵伴后端（`_miaoban._tcp.local.`）。
///
/// 返回形如 `http://192.168.x.x:8000` 的地址；找不到服务、权限不足或
/// 路由器禁用组播时返回 null，调用方应回退到内置默认地址。
Future<String?> discoverBackendUrl({
  Duration timeout = const Duration(seconds: 2),
}) async {
  final udpHit = await _discoverViaUdp();
  if (udpHit != null) return udpHit;

  final client = MDnsClient();
  try {
    await client.start();
    await for (final ptr in client.lookup<PtrResourceRecord>(
      ResourceRecordQuery.serverPointer(kMiaobanServiceType),
      timeout: timeout,
    )) {
      await for (final srv in client.lookup<SrvResourceRecord>(
        ResourceRecordQuery.service(ptr.domainName),
        timeout: const Duration(seconds: 2),
      )) {
        await for (final ip in client.lookup<IPAddressResourceRecord>(
          ResourceRecordQuery.addressIPv4(srv.target),
          timeout: const Duration(seconds: 2),
        )) {
          return 'http://${ip.address.address}:${srv.port}';
        }
      }
    }
  } catch (_) {
    // 组播不可用（权限或网络限制）：返回 null，由调用方回退。
  } finally {
    client.stop();
  }
  return null;
}

/// 只允许把局域网自动发现结果指向回环或 RFC1918 IPv4 地址。
/// 公网入口必须由发布构建显式注入，避免 mDNS 意外返回公网主机。
bool isPrivateBackendUrl(String value) {
  final uri = Uri.tryParse(value);
  if (uri == null || uri.scheme != 'http' || uri.host.isEmpty) return false;
  final parts = uri.host.split('.').map(int.tryParse).toList();
  if (parts.length != 4 || parts.any((part) => part == null)) return false;
  final a = parts[0]!;
  final b = parts[1]!;
  return a == 127 ||
      a == 10 ||
      (a == 172 && b >= 16 && b <= 31) ||
      (a == 192 && b == 168);
}
