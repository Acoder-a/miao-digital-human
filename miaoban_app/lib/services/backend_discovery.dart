import 'package:multicast_dns/multicast_dns.dart';

/// 后端在局域网广播的 mDNS 服务类型，APP 据此自动发现地址。
const String kMiaobanServiceType = '_miaoban._tcp.local.';

/// 在局域网内通过 mDNS 发现喵伴后端（`_miaoban._tcp.local.`）。
///
/// 返回形如 `http://192.168.x.x:8000` 的地址；找不到服务、权限不足或
/// 路由器禁用组播时返回 null，调用方应回退到内置默认地址。
Future<String?> discoverBackendUrl({
  Duration timeout = const Duration(seconds: 3),
}) async {
  final client = MDnsClient();
  try {
    await client.start();
    await for (final ptr in client.lookup<PtrResourceRecord>(
      ResourceRecordQuery.serverPointer(kMiaobanServiceType),
      timeout: timeout,
    )) {
      await for (final srv in client.lookup<SrvResourceRecord>(
        ResourceRecordQuery.service(ptr.domainName),
        timeout: const Duration(seconds: 3),
      )) {
        await for (final ip in client.lookup<IPAddressResourceRecord>(
          ResourceRecordQuery.addressIPv4(srv.target),
          timeout: const Duration(seconds: 3),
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
