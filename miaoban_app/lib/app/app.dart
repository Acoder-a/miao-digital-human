import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:go_router/go_router.dart';

import 'app_controller.dart';
import '../core/models.dart';
import '../features/home/home_page.dart';
import '../features/media/gallery_page.dart';
import '../features/companion/companion_page.dart';
import '../features/companion/verdure_studio_page.dart';
import '../features/media/media_page.dart';
import '../features/media/camera_page.dart';
import '../features/comic/comic_page.dart';
import '../features/assistant/assistant_page.dart';
import '../features/assistant/reports_page.dart';
import '../features/assistant/job_center_page.dart';
import '../features/assistant/companion_chat_page.dart';
import '../features/assistant/video_digest_page.dart';
import '../features/assistant/scheduled_tasks_page.dart';
import '../features/assistant/ops_and_capabilities_pages.dart';
import '../features/more/more_hub_page.dart';
import '../features/tasks/tasks_page.dart';
import '../features/travel/travel_pages.dart';
import '../features/travel/travel_discover_pages.dart';
import '../features/memory/memories_page.dart';
import '../features/characters/characters_page.dart';
import '../features/settings/device_page.dart';
import '../features/auth/login_page.dart';
import '../features/auth/register_page.dart';
import '../features/auth/forgot_password_page.dart';

class MiaobanApp extends StatefulWidget {
  final AppController controller;
  const MiaobanApp({super.key, required this.controller});
  @override
  State<MiaobanApp> createState() => _MiaobanAppState();
}

class _MiaobanAppState extends State<MiaobanApp> with WidgetsBindingObserver {
  static const _desktopPet = MethodChannel('cn.miaoban/desktop_pet');
  static const _quickRecord = MethodChannel('cn.miaoban/quick_record');
  String? _desktopSessionKey;
  Future<void> _importPendingQuickRecordings() async {
    try {
      final items = await _quickRecord.invokeListMethod<dynamic>(
        'consumePendingRecordings',
      );
      if (items == null || items.isEmpty) return;
      var added = 0;
      for (final raw in items.whereType<Map>()) {
        final path = '${raw['path'] ?? ''}';
        if (path.isEmpty || !File(path).existsSync()) continue;
        final createdMs = (raw['created_at_ms'] as num?)?.toInt();
        final entry = MediaEntry(
          title: '${raw['title'] ?? '快捷录音'}',
          path: path,
          kind: MediaKind.audio,
          createdAt: createdMs != null
              ? DateTime.fromMillisecondsSinceEpoch(createdMs)
              : DateTime.now(),
          bytes: (raw['bytes'] as num?)?.toInt() ?? File(path).lengthSync(),
          durationMs: (raw['duration_ms'] as num?)?.toInt() ?? 1000,
        );
        await widget.controller.db.addMedia(entry);
        added++;
      }
      if (added > 0) await widget.controller.refresh();
    } catch (_) {}
  }

  Future<void> _checkSharedVideoIntent() async {
    if (!widget.controller.isAuthenticated) return;
    try {
      final shared = await _quickRecord.invokeMethod<String>(
        'consumeSharedText',
      );
      if (shared != null && shared.trim().isNotEmpty && mounted) {
        router.push('/videos', extra: shared.trim());
      }
    } catch (_) {}
  }
  Future<void> _syncDesktopChat() async {
    final controller = widget.controller;
    final base = controller.prefs.getString('backend_url') ?? '';
    final token = controller.isAuthenticated ? controller.backendToken : '';
    final key = '$base\n$token';
    if (_desktopSessionKey == key) return;
    _desktopSessionKey = key;
    try {
      await _desktopPet.invokeMethod('configureChat', {
        'baseUrl': base,
        'authorization': token.isEmpty ? '' : 'Bearer $token',
      });
    } on MissingPluginException catch (_) {
    } on PlatformException catch (_) {
      _desktopSessionKey = null;
    }
  }

  Timer? _aiReconnectTimer;
  late ThemeMode _themeMode;
  late final router = GoRouter(
    refreshListenable: widget.controller,
    initialLocation: widget.controller.notifications.openedFromNotification
        ? '/tasks'
        : '/',
    redirect: (context, state) {
      final path = state.uri.path;
      final public =
          path == '/login' || path == '/register' || path == '/forgot';
      if (!widget.controller.isAuthenticated && !public) return '/login';
      if (widget.controller.isAuthenticated && path == '/login') return '/';
      return null;
    },
    routes: [
      GoRoute(path: '/login', builder: (_, _) => const LoginPage()),
      GoRoute(path: '/register', builder: (_, _) => const RegisterPage()),
      GoRoute(path: '/forgot', builder: (_, _) => const ForgotPasswordPage()),
      ShellRoute(
        builder: (context, state, child) =>
            AppShell(path: state.uri.path, child: child),
        routes: [
          GoRoute(path: '/', builder: (_, s) => const HomePage()),
          GoRoute(path: '/life', builder: (_, s) => const GalleryPage()),
          GoRoute(
            path: '/assistant',
            builder: (_, s) => AssistantPage(
              autoStart: s.uri.queryParameters['record'] == '1',
            ),
          ),
          GoRoute(path: '/memories', builder: (_, s) => const MemoriesPage()),
          GoRoute(
            path: '/characters',
            builder: (_, s) => const CharactersPage(),
          ),
        ],
      ),
      GoRoute(
        path: '/camera',
        builder: (_, s) =>
            CameraPage(video: s.uri.queryParameters['mode'] == 'video'),
      ),
      GoRoute(path: '/comic', builder: (_, s) => const ComicPage()),
      GoRoute(path: '/chat', builder: (_, _) => const CompanionChatPage()),
      GoRoute(
        path: '/videos',
        builder: (_, s) => VideoDigestPage(
          initialShareText: s.extra is String ? s.extra as String : null,
        ),
      ),
      GoRoute(
        path: '/travel',
        builder: (_, s) => const TravelTheme(child: TravelSmartHubPage()),
      ),
      GoRoute(
        path: '/travel/spot/:id',
        builder: (_, s) => TravelTheme(
          child: TravelSpotDetailPage(
            spotId: int.tryParse(s.pathParameters['id'] ?? '') ?? 1,
          ),
        ),
      ),
      GoRoute(
        path: '/travel/new',
        builder: (_, s) => TravelTheme(
          child: TravelHomePage(
            initial: s.extra is Map
                ? Map<String, dynamic>.from(s.extra as Map)
                : null,
          ),
        ),
      ),
      GoRoute(
        path: '/travel/history',
        builder: (_, s) => const TravelTheme(child: TravelHistoryPage()),
      ),
      GoRoute(
        path: '/travel/plan/:id',
        builder: (_, s) =>
            TravelTheme(child: TravelDetailPage(id: s.pathParameters['id']!)),
      ),
      GoRoute(
        path: '/travel/plan/:id/map',
        builder: (_, s) => TravelTheme(
          child: TravelMapPage(
            id: s.pathParameters['id']!,
            day: int.tryParse(s.uri.queryParameters['day'] ?? '') ?? 1,
          ),
        ),
      ),
      GoRoute(path: '/companion', builder: (_, s) => const CompanionPage()),
      GoRoute(
        path: '/companion/studio',
        builder: (_, s) => const VerdureStudioPage(),
      ),
      GoRoute(
        path: '/companion/call/:id',
        builder: (_, s) => CompanionCallPage(
          profileId: s.pathParameters['id']!,
          voice: s.uri.queryParameters['voice'] ?? 'longanlingxin_v3.1',
        ),
      ),
      GoRoute(
        path: '/media/:id',
        builder: (_, s) =>
            MediaPage(id: int.tryParse(s.pathParameters['id']!) ?? -1),
      ),
      GoRoute(path: '/tasks', builder: (_, s) => const TasksPage()),
      GoRoute(
        path: '/reports/:kind',
        builder: (_, s) => ReportsPage(kind: s.pathParameters['kind']!),
      ),
      GoRoute(path: '/device', builder: (_, s) => const DevicePage()),
      GoRoute(path: '/display', builder: (_, s) => const DisplayPage()),
      GoRoute(path: '/agent-jobs', builder: (_, s) => const JobCenterPage()),
      GoRoute(path: '/more', builder: (_, s) => const MoreHubPage()),
      GoRoute(
        path: '/scheduled',
        builder: (_, s) => const ScheduledTasksPage(),
      ),
      GoRoute(path: '/ops', builder: (_, s) => const OpsOverviewPage()),
      GoRoute(
        path: '/capabilities',
        builder: (_, s) => const CapabilitiesPage(),
      ),
      GoRoute(
        path: '/sandbox',
        builder: (_, s) => const SandboxWorkbenchPage(),
      ),
    ],
    errorBuilder: (c, s) => Scaffold(
      appBar: AppBar(title: const Text('页面未找到')),
      body: Center(
        child: TextButton(
          onPressed: () => c.go('/'),
          child: const Text('返回喵伴'),
        ),
      ),
    ),
  );
  @override
  void initState() {
    super.initState();
    _themeMode = widget.controller.themeMode;
    widget.controller.addListener(_handleControllerChange);
    WidgetsBinding.instance.addObserver(this);
    unawaited(_syncDesktopChat());
    unawaited(_importPendingQuickRecordings());
    unawaited(_checkSharedVideoIntent());
    _aiReconnectTimer = Timer.periodic(const Duration(seconds: 30), (_) {
      if (widget.controller.isAuthenticated &&
          widget.controller.backendToken.isNotEmpty &&
          !widget.controller.backendReachable) {
        unawaited(widget.controller.autoConnectBackend());
      }
    });
    widget.controller.notifications.onTap = () => router.push('/tasks');
  }

  void _handleControllerChange() {
    unawaited(_syncDesktopChat());
    unawaited(_importPendingQuickRecordings());
    unawaited(_checkSharedVideoIntent());
    final next = widget.controller.themeMode;
    if (next != _themeMode && mounted) {
      setState(() => _themeMode = next);
    }
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) {
      unawaited(_importPendingQuickRecordings());
      unawaited(_checkSharedVideoIntent());
    }
    if (state == AppLifecycleState.resumed &&
        widget.controller.isAuthenticated &&
        !widget.controller.backendReachable) {
      unawaited(widget.controller.autoConnectBackend());
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    widget.controller.removeListener(_handleControllerChange);
    _aiReconnectTimer?.cancel();
    widget.controller.notifications.onTap = null;
    router.dispose();
    super.dispose();
  }

  ThemeData theme(Brightness brightness) {
    final scheme = ColorScheme.fromSeed(
      seedColor: const Color(0xff4387aa),
      brightness: brightness,
    );
    return ThemeData(
      useMaterial3: true,
      colorScheme: scheme,
      brightness: brightness,
      scaffoldBackgroundColor: brightness == Brightness.light
          ? const Color(0xfff5f8fc)
          : const Color(0xff10191f),
      appBarTheme: const AppBarTheme(
        centerTitle: false,
        backgroundColor: Colors.transparent,
        scrolledUnderElevation: 0,
      ),
      cardTheme: CardThemeData(
        elevation: 0,
        margin: const EdgeInsets.symmetric(vertical: 5),
        color: brightness == Brightness.light
            ? Colors.white
            : const Color(0xff1a272f),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(22)),
      ),
      inputDecorationTheme: InputDecorationTheme(
        filled: true,
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(16),
          borderSide: BorderSide.none,
        ),
      ),
      filledButtonTheme: FilledButtonThemeData(
        style: FilledButton.styleFrom(
          minimumSize: const Size(48, 48),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(16),
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) => AppScope(
    controller: widget.controller,
    child: MaterialApp.router(
      title: '喵伴 · 随行',
      debugShowCheckedModeBanner: false,
      theme: theme(Brightness.light),
      darkTheme: theme(Brightness.dark),
      themeMode: _themeMode,
      locale: const Locale('zh', 'CN'),
      supportedLocales: const [Locale('zh', 'CN'), Locale('en')],
      localizationsDelegates: GlobalMaterialLocalizations.delegates,
      routerConfig: router,
    ),
  );
}

class AppShell extends StatelessWidget {
  final Widget child;
  final String path;
  const AppShell({super.key, required this.child, required this.path});
  static const paths = ['/', '/life', '/assistant', '/memories', '/characters'];
  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: const Text(
        '喵伴 · 随行',
        style: TextStyle(fontWeight: FontWeight.w700, fontSize: 21),
      ),
      actions: [
        IconButton(
          tooltip: '设置',
          onPressed: () => context.push('/device'),
          icon: const Icon(Icons.tune_rounded),
        ),
        const SizedBox(width: 8),
      ],
    ),
    body: SafeArea(top: false, child: child),
    bottomNavigationBar: NavigationBar(
      selectedIndex: paths.indexOf(path).clamp(0, 4),
      onDestinationSelected: (i) => context.go(paths[i]),
      destinations: const [
        NavigationDestination(
          icon: Icon(Icons.pets_outlined),
          selectedIcon: Icon(Icons.pets),
          label: '喵伴',
        ),
        NavigationDestination(
          icon: Icon(Icons.photo_library_outlined),
          selectedIcon: Icon(Icons.photo_library),
          label: '生活',
        ),
        NavigationDestination(
          icon: Icon(Icons.mic_none_rounded),
          selectedIcon: Icon(Icons.mic),
          label: '助理',
        ),
        NavigationDestination(
          icon: Icon(Icons.auto_awesome_outlined),
          selectedIcon: Icon(Icons.auto_awesome),
          label: '记忆',
        ),
        NavigationDestination(
          icon: Icon(Icons.face_outlined),
          selectedIcon: Icon(Icons.face),
          label: '形象',
        ),
      ],
    ),
  );
}
