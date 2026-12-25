import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math';
import 'dart:typed_data';

import 'package:crypto/crypto.dart';
import 'package:flutter/material.dart';
import 'package:path/path.dart' as p;
import 'package:shared_preferences/shared_preferences.dart';

import '../core/models.dart';
import '../services/media/audio_service.dart';
import '../services/api/backend_config.dart';
import '../services/api/backend_discovery.dart';
import '../services/api/backend_service.dart';
import '../services/media/camera_service.dart';
import '../services/local/database_service.dart';
import '../services/media/device_adapter.dart';
import '../services/media/expression_service.dart';
import '../services/media/media_service.dart';
import '../services/local/notification_service.dart';

typedef BackendServiceFactory = BackendService Function(
  String url, {
  String? sessionToken,
});

class AppController extends ChangeNotifier {
  final BackendServiceFactory _backendFactory;
  final DatabaseService db;
  final MediaService media;
  final ExpressionService expressions;
  final SharedPreferences prefs;
  final NotificationService notifications;
  final camera = CameraService();
  final audio = AudioService();
  late final PhoneDeviceAdapter phone = PhoneDeviceAdapter(
    camera,
    audio,
    expressions,
  );
  late DeviceAdapter device = phone;
  DeviceMode mode = DeviceMode.phone;
  List<MediaEntry> entries = [];
  List<Todo> todos = [];
  int storageBytes = 0;
  String? notice;
  String sessionToken = '';
  String username = '';
  String backendToken = '';
  String backendUser = '';
  String backendPhone = '';
  bool backendReachable = false;
  bool backendLoginRequired = false;
  Future<void>? _backendConnectionAttempt;
  bool get isAuthenticated => sessionToken.isNotEmpty;
  String get aiUnavailableMessage =>
      backendLoginRequired ? '当前账号需要重新登录一次，才能启用 AI 服务' : 'AI 服务暂不可用，请检查网络后稍后再试';
  BackendService? get ai {
    final url = prefs.getString('backend_url') ?? '';
    if (!isAuthenticated ||
        url.isEmpty ||
        backendToken.isEmpty ||
        !backendReachable) {
      return null;
    }
    return _backendFactory(url, sessionToken: backendToken);
  }

  Future<void> acceptLogin(String url, Map<String, dynamic> result) async {
    final token = result['access_token'];
    if (token is! String || token.isEmpty) {
      throw StateError('后端没有返回有效登录会话');
    }
    await prefs.setString('backend_url', url);
    username = result['username'] as String? ?? '';
    await prefs.setString('last_username', username);
    sessionToken = token;
    notifyListeners();
  }

  Future<void> logout() async {
    await disconnectBackend(notify: false);
    sessionToken = '';
    username = '';
    await prefs.remove('session_token');
    await prefs.remove('session_phone');
    notifyListeners();
  }

  /// 启动时恢复本机账户与后端 AI 会话。
  Future<void> restoreSession() async {
    final token = prefs.getString('session_token');
    if (token != null && token.isNotEmpty) {
      sessionToken = token;
      username = prefs.getString('session_phone') ?? '';
    }
    final bToken = prefs.getString('backend_token');
    final owner = prefs.getString('backend_phone') ?? '';
    // 旧版仅本机登录；升级后需正常登录一次以建立公网账户。
    if (kHostedBackendUrl.isNotEmpty &&
        sessionToken.isNotEmpty &&
        (bToken == null || bToken.isEmpty)) {
      await prefs.remove('session_token');
      await prefs.remove('session_phone');
      sessionToken = '';
      username = '';
    }
    if (sessionToken.isNotEmpty &&
        bToken != null &&
        bToken.isNotEmpty &&
        (owner.isEmpty || owner == username)) {
      backendToken = bToken;
      backendUser = prefs.getString('backend_user') ?? '';
      backendPhone = username;
      if (owner.isEmpty) await prefs.setString('backend_phone', username);
    }
    notifyListeners();
    // 老用户在后台同步本机资料与服务端副本，不阻塞进入应用。
    if (sessionToken.isNotEmpty && backendToken.isNotEmpty) {
      unawaited(syncFromBackend());
    }
  }

  /// 连接 AI 后端并保存会话令牌，供 [ai] 调用真实模型接口。
  Future<void> connectBackend(String url, Map<String, dynamic> result) async {
    final token = result['access_token'];
    if (token is! String || token.isEmpty) {
      throw StateError('后端没有返回有效登录会话');
    }
    if ('${result['username'] ?? ''}' != username) {
      throw StateError('登录会话与当前账号不一致，请重新登录');
    }
    final sessions = _savedBackendSessions();
    sessions[url] = {'token': token, 'username': username};
    await prefs.setString('backend_sessions', jsonEncode(sessions));
    await prefs.setString('backend_url', url);
    await prefs.setString('backend_token', token);
    await prefs.setString('backend_user', '${result['username'] ?? ''}');
    await prefs.setString('backend_phone', username);
    backendToken = token;
    backendUser = '${result['username'] ?? ''}';
    backendPhone = username;
    backendReachable = true;
    backendLoginRequired = false;
    notifyListeners();
  }

  /// 清除后端 AI 会话，但保留本机账户及媒体。
  Future<void> disconnectBackend({bool notify = true}) async {
    await prefs.remove('backend_token');
    await prefs.remove('backend_user');
    await prefs.remove('backend_phone');
    await prefs.remove('backend_sessions');
    backendToken = '';
    backendUser = '';
    backendPhone = '';
    backendReachable = false;
    backendLoginRequired = false;
    if (notify) notifyListeners();
  }

  /// 在公网、已保存或发现的地址上复用会话；后端密钥不编入 APK。
  Future<void> autoConnectBackend() {
    if (!isAuthenticated) return Future<void>.value();
    final inProgress = _backendConnectionAttempt;
    if (inProgress != null) return inProgress;
    final attempt = _tryConnectBackend();
    _backendConnectionAttempt = attempt;
    return attempt.whenComplete(() => _backendConnectionAttempt = null);
  }

  Future<BackendService?> ensureAi({bool force = false}) async {
    await autoConnectBackend();
    // 后端刚启动或手机切网时，用户主动重试可再尝试一次。
    if (ai == null && force) {
      await Future<void>.delayed(const Duration(milliseconds: 600));
      await autoConnectBackend();
    }
    return ai;
  }

  /// 强制重新连接后端，并返回是否成功。
  Future<bool> reconnectBackend() async {
    await autoConnectBackend();
    return ai != null;
  }

  Future<void> connectBackendWithCredentials(
    String url,
    String user,
    String password,
  ) async {
    final service = _backendFactory(url);
    final health = await service.health();
    if (health['status'] != 'ok') throw StateError('AI 服务未就绪');
    final result = await service.login(user, password);
    await connectBackend(url, result);
  }

  Future<void> connectBackendWithExistingSession(String url) async {
    final token = _sessionForRoute(url);
    if (token.isEmpty) throw StateError('请登录账号后使用 AI');
    final account = await _backendFactory(url, sessionToken: token).authMe();
    await connectBackend(url, {...account, 'access_token': token});
  }

  Map<String, dynamic> _savedBackendSessions() {
    try {
      return Map<String, dynamic>.from(
        jsonDecode(prefs.getString('backend_sessions') ?? '{}') as Map,
      );
    } catch (_) {
      return {};
    }
  }

  String _sessionForRoute(String url) {
    final value = _savedBackendSessions()[url];
    if (value is Map &&
        value['username'] == username &&
        value['token'] is String) {
      return value['token'] as String;
    }
    // 用户主动从公网服务迁到本人电脑时，电脑端会先验证旧会话并导入其哈希。
    // 这里只尝试会话；新服务仍需通过 authMe 验证，不能凭客户端声明登录。
    if (url == kHostedBackendUrl &&
        isPrivateBackendUrl(kHostedBackendUrl) &&
        backendPhone == username &&
        (backendUser.isEmpty || backendUser == username)) {
      return backendToken;
    }
    // 其他旧令牌只对签发它的服务地址有效；但同一台本机电脑通过局域网 Wi-Fi、
    // Tailscale 或 USB (127.0.0.1) 访问时共享同一个本地后端实例，可复用令牌并由服务端 authMe 校验。
    final savedUrl = prefs.getString('backend_url') ?? '';
    if ((url == savedUrl ||
            (isPrivateBackendUrl(url) &&
                (savedUrl.isEmpty || isPrivateBackendUrl(savedUrl)))) &&
        backendPhone == username &&
        (backendUser.isEmpty || backendUser == username)) {
      return backendToken;
    }
    return '';
  }

  List<String> _preferredBackendRoutes() {
    final routes = <String>[];
    void add(String? url) {
      final value = url?.trim() ?? '';
      if (value.isNotEmpty && !routes.contains(value)) routes.add(value);
    }

    // 优先连接同局域网已保存地址、Windows 移动热点默认地址、内置局域网地址与 USB，最后再回退公网。
    final saved = prefs.getString('backend_url');
    if (saved == kHostedBackendUrl || isPrivateBackendUrl(saved ?? '')) {
      add(saved);
    }
    add(kDefaultBackendUrl);
    add('http://192.168.137.1:8000');
    if (kAllowUsbBackend) add(kUsbBackendUrl);
    if (Uri.tryParse(kHostedBackendUrl)?.scheme == 'https' ||
        isPrivateBackendUrl(kHostedBackendUrl)) {
      add(kHostedBackendUrl);
    }
    return routes;
  }

  Future<String?> _discoverPrivateBackend(Set<String> attempted) async {
    final discovered = await discoverBackendUrl();
    if (discovered == null ||
        attempted.contains(discovered) ||
        !isPrivateBackendUrl(discovered)) {
      return null;
    }
    return discovered;
  }

  Future<void> _tryConnectBackend() async {
    final routes = _preferredBackendRoutes();
    var sawRejectedSession = false;

    Future<bool> trySession(String url) async {
      if (url.isEmpty || _sessionForRoute(url).isEmpty) return false;
      try {
        await connectBackendWithExistingSession(url);
        return true;
      } catch (error) {
        final code = BackendService.statusCode(error);
        if (code == 401 || code == 403) sawRejectedSession = true;
        return false;
      }
    }

    final attempted = <String>{};
    // 先做一次毫秒级局域网 UDP 自动发现，换 Wi-Fi / 热点时无需等旧 IP 超时就能直连新地址。
    final quickDiscovered = await _discoverPrivateBackend(attempted);
    if (quickDiscovered != null) {
      attempted.add(quickDiscovered);
      if (await trySession(quickDiscovered)) return;
    }
    for (final url in routes) {
      if (attempted.contains(url)) continue;
      attempted.add(url);
      if (await trySession(url)) return;
    }
    backendReachable = false;
    backendLoginRequired =
        sawRejectedSession || backendToken.isEmpty || backendUser != username;
    notifyListeners();
  }

  // 账户系统：公网认证为主，本机保存校验信息供已登录设备离线重入。
  String _randomSalt() {
    final r = Random.secure();
    return base64.encode(List<int>.generate(16, (_) => r.nextInt(256)));
  }

  String _randomToken() {
    final r = Random.secure();
    return base64.encode(List<int>.generate(32, (_) => r.nextInt(256)));
  }

  /// 使用随机盐计算 PBKDF2-HMAC-SHA256 的单块密码校验值。
  String _hashPassword(String password, String salt, {int iterations = 31000}) {
    final hmac = Hmac(sha256, utf8.encode(salt));
    var block = hmac.convert(utf8.encode(password)).bytes;
    final acc = Uint8List.fromList(block);
    for (var i = 1; i < iterations; i++) {
      block = hmac.convert(block).bytes;
      for (var j = 0; j < acc.length; j++) {
        acc[j] ^= block[j];
      }
    }
    return base64.encode(acc);
  }

  Future<({String url, Map<String, dynamic> result})> _registerOnBackend(
    String phone,
    String password,
  ) async {
    Object? lastError;
    final attempted = <String>{};

    Future<({String url, Map<String, dynamic> result})?> tryRoute(
      String url,
    ) async {
      if (!attempted.add(url)) return null;
      try {
        final result = await _backendFactory(url).register(phone, password);
        return (url: url, result: result);
      } catch (error) {
        lastError = error;
        final code = BackendService.statusCode(error);
        // 4xx 是明确的账号结果；切换服务器不能把“已注册”等错误变成成功。
        if (code != null && code >= 400 && code < 500) {
          throw StateError(BackendService.explain(error));
        }
        return null;
      }
    }

    for (final route in _preferredBackendRoutes()) {
      final registered = await tryRoute(route);
      if (registered != null) return registered;
    }
    final discovered = await _discoverPrivateBackend(attempted);
    if (discovered != null) {
      final registered = await tryRoute(discovered);
      if (registered != null) return registered;
    }
    throw StateError(
      lastError == null
          ? '暂时无法连接账号服务，请确认电脑端或公网服务已经启动'
          : BackendService.explain(lastError!),
    );
  }

  Future<
    ({
      String? url,
      Map<String, dynamic>? result,
      Object? error,
      bool hostedRejected,
    })
  >
  _loginOnAvailableBackend(
    String phone,
    String password, {
    required bool migrateDeviceAccount,
  }) async {
    Object? lastError;
    // 账号的权威后端是公网服务；其 401 才是“密码错误”的权威结论。
    // 局域网/其他后端可能根本没有该账号（账号只注册在其中一个实例上），
    // 它们的 401 不应被当作最终答案，必须继续尝试其它后端。
    bool hostedAuthRejected = false;
    final attempted = <String>{};

    Future<({String url, Map<String, dynamic> result})?> tryRoute(
      String url,
    ) async {
      if (!attempted.add(url)) return null;
      final isHosted = url.replaceFirst(RegExp(r'/$'), '') == kHostedBackendUrl;
      final service = _backendFactory(url);
      try {
        return (url: url, result: await service.login(phone, password));
      } catch (error) {
        lastError = error;
        final code = BackendService.statusCode(error);
        if (code == 401) {
          if (isHosted) hostedAuthRejected = true;
          if (isHosted && !migrateDeviceAccount) {
            throw StateError('手机号或密码不正确');
          }
          // 旧版本账号只保存在手机上。只在本机密码已经验证通过时，
          // 才允许把它迁移到当前可用的后端。
          if (migrateDeviceAccount) {
            try {
              return (
                url: url,
                result: await service.register(phone, password),
              );
            } catch (registerError) {
              lastError = registerError;
            }
          }
          return null;
        }
        return null;
      }
    }

    for (final route in _preferredBackendRoutes()) {
      final loggedIn = await tryRoute(route);
      if (loggedIn != null) {
        return (
          url: loggedIn.url,
          result: loggedIn.result,
          error: null,
          hostedRejected: false,
        );
      }
    }
    final discovered = await _discoverPrivateBackend(attempted);
    if (discovered != null) {
      final loggedIn = await tryRoute(discovered);
      if (loggedIn != null) {
        return (
          url: loggedIn.url,
          result: loggedIn.result,
          error: null,
          hostedRejected: false,
        );
      }
    }
    if (hostedAuthRejected) {
      throw StateError('手机号或密码不正确');
    }
    return (url: null, result: null, error: lastError, hostedRejected: false);
  }

  /// 查询可达后端的账户状态；全部不可达时不能把 false 当作未注册证明。
  Future<bool> backendAccountExists(String phone) async {
    Future<bool> tryRoute(String url) async {
      try {
        return await _backendFactory(url).accountExists(phone);
      } catch (_) {
        return false;
      }
    }

    for (final route in _preferredBackendRoutes()) {
      if (await tryRoute(route)) return true;
    }
    final discovered = await _discoverPrivateBackend({});
    if (discovered != null && await tryRoute(discovered)) return true;
    return false;
  }

  /// 后端重置密码后更新本机校验值，保留离线查看媒体的能力。
  Future<void> resetPasswordRemote(String phone, String newPassword) async {
    Object? lastError;
    Future<bool> tryRoute(String url) async {
      try {
        await _backendFactory(url).resetPassword(phone, newPassword);
        return true;
      } catch (error) {
        lastError = error;
        return false;
      }
    }

    bool done = false;
    for (final route in _preferredBackendRoutes()) {
      if (await tryRoute(route)) {
        done = true;
        break;
      }
    }
    if (!done) {
      final discovered = await _discoverPrivateBackend({});
      if (discovered != null && await tryRoute(discovered)) done = true;
    }
    if (!done) {
      if (lastError != null) {
        throw StateError(BackendService.explain(lastError!));
      }
      throw StateError('无法连接账号服务，请稍后再试');
    }
    final salt = _randomSalt();
    final hash = _hashPassword(newPassword, salt);
    if (await db.accountExists(phone)) {
      await db.updateAccountPassword(phone, salt, hash);
    } else {
      await db.createAccount(phone, salt, hash);
    }
  }

  /// 在可用服务创建账户，并保存本机离线校验值供当前设备使用。
  Future<void> registerLocal(String phone, String password) async {
    if (await db.accountExists(phone)) {
      throw StateError('该手机号已注册，请直接登录');
    }
    await _registerOnBackend(phone, password);
    final salt = _randomSalt();
    await db.createAccount(phone, salt, _hashPassword(password, salt));
  }

  /// 登录时优先认证公网账户；曾登录设备在断网时仍可打开本机资料。
  Future<void> loginLocal(String phone, String password) async {
    final creds = await db.accountCredentials(phone);
    final localValid =
        creds != null &&
        _hashPassword(password, creds['salt']!) == creds['hash'];
    final remote = await _loginOnAvailableBackend(
      phone,
      password,
      migrateDeviceAccount: localValid,
    );
    if (remote.result == null) {
      if (!localValid) {
        if (remote.hostedRejected) {
          throw StateError('手机号或密码不正确');
        }
        if (remote.error != null) {
          throw StateError(BackendService.explain(remote.error!));
        }
        throw StateError('暂时无法连接账号服务，请稍后再试');
      }
      // 认证拒绝不可绕过；仅网络故障时允许用既有本机账户离线查看。
      final code = remote.error == null
          ? null
          : BackendService.statusCode(remote.error!);
      if (code == 401 || code == 409) {
        throw StateError('手机号或密码不正确');
      }
    } else if (creds == null) {
      final salt = _randomSalt();
      await db.createAccount(phone, salt, _hashPassword(password, salt));
    } else if (!localValid) {
      final salt = _randomSalt();
      await db.updateAccountPassword(
        phone,
        salt,
        _hashPassword(password, salt),
      );
    }
    if (backendPhone.isNotEmpty && backendPhone != phone) {
      await disconnectBackend();
    }
    final storedOwner = prefs.getString('backend_phone') ?? '';
    if (storedOwner.isNotEmpty && storedOwner != phone) {
      await disconnectBackend();
    }
    final token = _randomToken();
    await prefs.setString('session_token', token);
    await prefs.setString('session_phone', phone);
    sessionToken = token;
    username = phone;
    notifyListeners();
    if (remote.result != null && remote.url != null) {
      await connectBackend(remote.url!, remote.result!);
    } else {
      unawaited(autoConnectBackend());
    }
    // 新设备登录后拉取同账户媒体与报告，恢复已有历史。
    unawaited(syncFromBackend());
  }

  /// 重置已有本机账户的密码。
  Future<void> resetPasswordLocal(String phone, String newPassword) async {
    if (!await db.accountExists(phone)) {
      throw StateError('该手机号尚未注册');
    }
    final salt = _randomSalt();
    await db.updateAccountPassword(
      phone,
      salt,
      _hashPassword(newPassword, salt),
    );
  }

  Future<bool> phoneRegistered(String phone) => db.accountExists(phone);

  AppController(
    this.db,
    this.media,
    this.expressions,
    this.prefs,
    this.notifications, {
    BackendServiceFactory? backendFactory,
  }) : _backendFactory =
           backendFactory ??
           ((url, {sessionToken}) =>
               BackendService(url, sessionToken: sessionToken));
  ThemeMode get themeMode =>
      ThemeMode.values.byName(prefs.getString('theme') ?? 'system');
  Future<void> theme(ThemeMode mode) async {
    await prefs.setString('theme', mode.name);
    notifyListeners();
  }

  Future<void> refresh() async {
    entries = await db.media();
    todos = await db.todos();
    storageBytes = await media.usedBytes();
    notifyListeners();
  }

  bool _syncing = false;

  /// 将本机资料库与账户服务端副本对齐；同步失败不阻塞登录。
  Future<void> syncFromBackend() async {
    if (_syncing) return;
    _syncing = true;
    try {
      var service = ai;
      if (service == null) {
        await autoConnectBackend();
        service = ai;
      }
      if (service == null) return;

      // --- media ---
      final known = await db.remoteMediaIds();
      final remote = await service.listMedia();
      for (final item in remote) {
        final id = item['id'] as String? ?? '';
        if (id.isEmpty || known.contains(id)) continue;
        final kind = _mediaKindFromString('${item['kind']}');
        final ext = (item['ext'] as String? ?? '').isEmpty
            ? 'bin'
            : item['ext'];
        final savePath = p.join(media.root.path, 'cloud', '$id.$ext');
        await Directory(p.dirname(savePath)).create(recursive: true);
        try {
          await service.downloadMedia(id, savePath);
        } catch (_) {
          continue; // skip items that fail to download
        }
        final created =
            DateTime.tryParse('${item['created_at']}') ?? DateTime.now();
        final entry = MediaEntry(
          title: item['name'] as String? ?? '云端媒体',
          path: savePath,
          kind: kind,
          createdAt: created,
          bytes: (item['bytes'] as int? ?? 0),
          durationMs: 0,
        );
        await db.addRemoteMedia(entry, id);
      }

      // --- reports (best-effort) ---
      try {
        final reports = await service.listAllReports();
        for (final r in reports) {
          try {
            await db.saveReport(AiReport.fromJson(r));
          } catch (_) {}
        }
      } catch (_) {}

      await refresh();
    } catch (_) {
      // 同步错误不传递到登录流程。
    } finally {
      _syncing = false;
    }
  }

  MediaKind _mediaKindFromString(String value) {
    switch (value) {
      case 'photo':
        return MediaKind.photo;
      case 'video':
        return MediaKind.video;
      case 'audio':
        return MediaKind.audio;
      case 'collage':
        return MediaKind.collage;
      default:
        return MediaKind.photo;
    }
  }

  Future<void> setMode(DeviceMode next) async {
    await device.disconnect();
    mode = next;
    device = next == DeviceMode.phone ? phone : NecklaceDeviceAdapter();
    if (next == DeviceMode.phone) {
      await device.connect();
    }
    notifyListeners();
  }

  Future<MediaEntry> saveCapture(
    String path,
    MediaKind kind, {
    int durationMs = 0,
    String? category,
  }) async {
    final entry = await media.importFile(
      path,
      kind,
      durationMs: durationMs,
      category: category,
      title: kind == MediaKind.audio
          ? '${category ?? '录音'} ${timeLabel(DateTime.now())}'
          : null,
    );
    // 拍摄路径指向插件缓存；持久副本已经入库。
    try {
      await File(path).delete();
    } on FileSystemException {
      /* 缓存清理失败可稍后重试。 */
    }
    expressions.setState(
      kind == MediaKind.photo ? 'photo' : 'saved',
      temporary: true,
    );
    await refresh();
    return entry;
  }

  Future<String?> saveTodo(Todo todo) async {
    if (todo.title.trim().isEmpty) {
      throw ArgumentError('请填写任务名称');
    }
    var effective = todo;
    String? warning;
    if (todo.reminder && !todo.done) {
      if (todo.dueAt == null || !todo.dueAt!.isAfter(DateTime.now())) {
        throw ArgumentError('请选择未来的提醒时间');
      }
      if (!await notifications.requestPermission()) {
        effective = todo.copyWith(reminder: false);
        warning = '任务已保存；通知权限未开启，未设置提醒';
      }
    }
    final id = await db.saveTodo(effective);
    await notifications.cancel(id);
    if (effective.reminder && !effective.done) {
      try {
        await notifications.schedule(effective.copyWith(id: id));
      } catch (e) {
        await db.saveTodo(effective.copyWith(id: id, reminder: false));
        warning = '任务已保存，提醒设置失败：$e';
      }
    }
    await refresh();
    return warning;
  }

  Future<void> deleteTodo(Todo todo) async {
    await notifications.cancel(todo.id!);
    await db.deleteTodo(todo.id!);
    await refresh();
  }

  Future<void> favorite(MediaEntry entry) async {
    await db.updateMedia(entry.id!, {'favorite': entry.favorite ? 0 : 1});
    await refresh();
  }

  Future<void> deleteMedia(MediaEntry entry) async {
    // 音频记录仅从 App 档案库移除，保留本机音频文件不删除。
    if (entry.kind == MediaKind.audio) {
      if (entry.id != null) await db.deleteMedia(entry.id!);
    } else {
      await media.delete(entry);
    }
    await refresh();
  }
}

class AppScope extends InheritedNotifier<AppController> {
  const AppScope({
    super.key,
    required AppController controller,
    required super.child,
  }) : super(notifier: controller);
  static AppController of(BuildContext context) =>
      context.dependOnInheritedWidgetOfExactType<AppScope>()!.notifier!;
}
