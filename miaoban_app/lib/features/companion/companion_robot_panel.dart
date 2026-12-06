import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:webview_flutter/webview_flutter.dart';

import '../../services/realtime/verdure_asset_server.dart';

/// Embeds the same bundled Verdure model and saved skin as the 3D studio.
class CompanionRobotPanel extends StatefulWidget {
  const CompanionRobotPanel({
    super.key,
    required this.onClose,
    this.thinking = false,
    this.height = 216,
  });

  final VoidCallback onClose;
  final bool thinking;
  final double height;

  @override
  State<CompanionRobotPanel> createState() => _CompanionRobotPanelState();
}

class _CompanionRobotPanelState extends State<CompanionRobotPanel>
    with WidgetsBindingObserver {
  WebViewController? _controller;
  Uri? _page;
  Timer? _loadTimeout;
  int _loadId = 0;
  bool _ready = false;
  String? _error;

  bool get _supported =>
      !kIsWeb &&
      (defaultTargetPlatform == TargetPlatform.android ||
          defaultTargetPlatform == TargetPlatform.iOS);

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    if (_supported) unawaited(_load());
  }

  @override
  void didUpdateWidget(covariant CompanionRobotPanel oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.thinking != widget.thinking) _syncState();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    _runIfReady(
      'window.verdureCall?.setDesktopVisible(${state == AppLifecycleState.resumed})',
    );
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _loadTimeout?.cancel();
    unawaited(_disposeRenderer(_controller));
    super.dispose();
  }

  Future<void> _disposeRenderer(WebViewController? controller) async {
    try {
      await controller?.runJavaScript('window.verdureCall?.dispose()');
    } catch (_) {
      // The native view can already have detached when the panel closes.
    }
  }

  Future<void> _load() async {
    final loadId = ++_loadId;
    _loadTimeout?.cancel();
    unawaited(_disposeRenderer(_controller));
    setState(() {
      _controller = null;
      _page = null;
      _ready = false;
      _error = null;
    });
    _loadTimeout = Timer(const Duration(seconds: 20), () {
      _fail(loadId, '3D 角色加载超时');
    });

    try {
      final page = (await VerdureAssetServer.page('call.html'))
          .replace(queryParameters: const {'desktop': '1'});
      if (!_active(loadId)) return;
      final controller = WebViewController();
      await controller.setJavaScriptMode(JavaScriptMode.unrestricted);
      await controller.setBackgroundColor(Colors.transparent);
      await controller.addJavaScriptChannel(
        'VerdureBridge',
        onMessageReceived: (message) => _onRendererEvent(loadId, message),
      );
      await controller.setNavigationDelegate(
        NavigationDelegate(
          onNavigationRequest: (request) => Uri.tryParse(request.url) == _page
              ? NavigationDecision.navigate
              : NavigationDecision.prevent,
          onWebResourceError: (error) {
            if (error.isForMainFrame == true) _fail(loadId, '无法加载 3D 角色');
          },
        ),
      );
      if (!_active(loadId)) return;
      setState(() {
        _page = page;
        _controller = controller;
      });
      await controller.loadRequest(page);
    } catch (_) {
      _fail(loadId, '无法加载 3D 角色');
    }
  }

  bool _active(int loadId) => mounted && loadId == _loadId && _error == null;

  void _fail(int loadId, String message) {
    if (!_active(loadId)) return;
    _loadTimeout?.cancel();
    unawaited(_disposeRenderer(_controller));
    setState(() {
      _controller = null;
      _ready = false;
      _error = message;
    });
  }

  void _onRendererEvent(int loadId, JavaScriptMessage message) {
    if (!_active(loadId)) return;
    try {
      final event = jsonDecode(message.message);
      if (event is! Map<String, dynamic>) return;
      if (event['type'] == 'ready' && !_ready) {
        _loadTimeout?.cancel();
        setState(() => _ready = true);
        final lifecycle = WidgetsBinding.instance.lifecycleState;
        if (lifecycle != null) didChangeAppLifecycleState(lifecycle);
        _syncState();
      } else if (event['type'] == 'error') {
        _fail(loadId, '3D 角色渲染失败');
      }
    } on FormatException {
      // Ignore messages that do not use the bundled renderer protocol.
    }
  }

  void _syncState() {
    final state = jsonEncode({
      'callState': widget.thinking ? 'thinking' : 'listening',
      'emotion': widget.thinking ? 'thinking' : 'smile',
      'energy': 0,
    });
    _runIfReady('window.verdureCall?.setState($state)');
  }

  void _runIfReady(String script) {
    final controller = _controller;
    if (!_ready || controller == null) return;
    unawaited(_runScript(controller, script));
  }

  Future<void> _runScript(WebViewController controller, String script) async {
    try {
      await controller.runJavaScript(script);
    } catch (_) {
      // The native view may detach between dispatch and evaluation.
    }
  }

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final controller = _controller;
    return SizedBox(
      height: widget.height,
      child: DecoratedBox(
        decoration: BoxDecoration(
          borderRadius: BorderRadius.circular(20),
          border: Border.all(color: colors.outlineVariant),
          color: colors.surfaceContainerLow,
        ),
        child: ClipRRect(
          borderRadius: BorderRadius.circular(20),
          child: Column(
            children: [
              Padding(
                padding: const EdgeInsets.only(left: 14, right: 4),
                child: Row(
                  children: [
                    Icon(
                      Icons.smart_toy_outlined,
                      size: 18,
                      color: colors.primary,
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: Text(
                        '喵伴',
                        style: Theme.of(context).textTheme.titleSmall,
                      ),
                    ),
                    if (_ready)
                      IconButton(
                        tooltip: '让喵伴打招呼',
                        onPressed: () => _runIfReady(
                          "window.verdureCall?.interact('nod', 1800)",
                        ),
                        icon: const Icon(Icons.waving_hand_outlined, size: 18),
                      ),
                    IconButton(
                      tooltip: '收起喵伴',
                      onPressed: widget.onClose,
                      icon: const Icon(Icons.close, size: 20),
                    ),
                  ],
                ),
              ),
              Expanded(
                child: Stack(
                  alignment: Alignment.center,
                  children: [
                    if (controller != null)
                      Positioned.fill(
                        child: WebViewWidget(
                          key: ValueKey(_loadId),
                          controller: controller,
                        ),
                      ),
                    if (!_supported)
                      const Text('当前设备无法展示 3D 喵伴')
                    else if (_error case final error?)
                      Column(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          Text(error),
                          TextButton(onPressed: _load, child: const Text('重试')),
                        ],
                      )
                    else if (!_ready)
                      const Column(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          SizedBox.square(
                            dimension: 20,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          ),
                          SizedBox(height: 10),
                          Text('正在召唤喵伴…'),
                        ],
                      ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
