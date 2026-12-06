import 'package:flutter_test/flutter_test.dart';
import 'package:dio/dio.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:miaoban_app/app/app_controller.dart';
import 'package:miaoban_app/services/api/backend_config.dart';
import 'package:miaoban_app/services/api/backend_service.dart';
import 'package:miaoban_app/services/local/database_service.dart';
import 'package:miaoban_app/services/media/expression_service.dart';
import 'package:miaoban_app/services/media/media_service.dart';
import 'package:miaoban_app/services/local/notification_service.dart';

class _DeviceDatabase extends DatabaseService {
  final accounts = <String, Map<String, String>>{};
  @override
  Future<bool> accountExists(String phone) async => accounts.containsKey(phone);
  @override
  Future<Map<String, String>?> accountCredentials(String phone) async =>
      accounts[phone];
  @override
  Future<void> createAccount(String phone, String salt, String hash) async {
    accounts[phone] = {'salt': salt, 'hash': hash};
  }
}

class _AccountServer {
  final passwords = <String, String>{};
  final tokens = <String, String>{};
  final routes = <String>[];
  Map<String, dynamic> session(String user) {
    final token = 'session-${tokens.length}';
    tokens[token] = user;
    return {'access_token': token, 'username': user};
  }

  BackendService service(String url, {String? sessionToken}) {
    routes.add(url);
    return _AccountService(this, url, sessionToken);
  }
}

class _AccountService extends BackendService {
  final _AccountServer server;
  final String? token;
  _AccountService(this.server, String url, this.token) : super(url);
  @override
  Future<Map<String, dynamic>> register(
    String username,
    String password,
  ) async {
    server.passwords[username] = password;
    return server.session(username);
  }

  @override
  Future<Map<String, dynamic>> login(String username, String password) async {
    if (server.passwords[username] != password) {
      final request = RequestOptions(path: '/api/v1/auth/login');
      throw DioException(
        requestOptions: request,
        response: Response(requestOptions: request, statusCode: 401),
      );
    }
    return server.session(username);
  }

  @override
  Future<Map<String, dynamic>> authMe() async => {
    'username': server.tokens[token],
  };
}

Future<AppController> _newDevice(_AccountServer server) async {
  SharedPreferences.setMockInitialValues({});
  final prefs = await SharedPreferences.getInstance();
  final db = _DeviceDatabase();
  return AppController(
    db,
    MediaService(db),
    ExpressionService(prefs),
    prefs,
    NotificationService(),
    backendFactory: server.service,
  );
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  test('fresh devices register and sign in through the public default without saved URLs', () async {
    expect(Uri.parse(kHostedBackendUrl).scheme, 'https');
    expect(kAllowUsbBackend, isFalse);
    final server = _AccountServer();
    final first = await _newDevice(server);
    final second = await _newDevice(server);
    addTearDown(first.dispose);
    addTearDown(second.dispose);
    const user = '13800000990';
    await first.registerLocal(user, 'test-password');
    await first.loginLocal(user, 'test-password');
    expect(first.backendReachable, isTrue);
    expect(first.backendUser, user);
    // 第二台设备没有数据库账户、服务地址或继承的令牌。
    expect(second.prefs.getString('backend_url'), isNull);
    await second.loginLocal(user, 'test-password');
    expect(second.backendReachable, isTrue);
    expect(second.backendToken, isNot(first.backendToken));
    await second.restoreSession();
    expect(await second.ensureAi(), isNotNull);
    expect(server.routes.every((url) => url == kHostedBackendUrl), isTrue);
    final requests = server.routes.length;
    await expectLater(
      second.connectBackendWithExistingSession('http://192.168.1.2:8000'),
      throwsStateError,
    );
    expect(
      server.routes.length,
      requests,
      reason: 'public token must not be sent to a private origin',
    );
    await expectLater(
      second.connectBackend(kHostedBackendUrl, {
        'username': 'another-user',
        'access_token': 'wrong-owner',
      }),
      throwsStateError,
    );
    final fresh = await _newDevice(server);
    addTearDown(fresh.dispose);
    final beforeWrongPassword = server.routes.length;
    await expectLater(
      fresh.loginLocal(user, 'incorrect-password'),
      throwsStateError,
    );
    expect(
      server.routes.length,
      beforeWrongPassword + 1,
      reason: 'a public password rejection must not try private servers',
    );
  });
}
