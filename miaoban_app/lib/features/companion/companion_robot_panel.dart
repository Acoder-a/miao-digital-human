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
    this.characterId = 'miaoban',
    this.height = 176,
    this.width = 176,
    this.floating = true,
    this.onDrag,
    this.onScaleStart,
    this.onScaleUpdate,
    this.onScaleEnd,
  });

  final VoidCallback onClose;
  final bool thinking;
  final String characterId;
  final double height;
  final double width;
  final bool floating;
  final ValueChanged<Offset>? onDrag;
  final VoidCallback? onScaleStart;
  final ValueChanged<double>? onScaleUpdate;
  final VoidCallback? onScaleEnd;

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

  bool get _isWhale => widget.characterId == 'dafeiyu';

  @override
  void didUpdateWidget(covariant CompanionRobotPanel oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.characterId != widget.characterId && _supported) {
      unawaited(_load());
    } else if (oldWidget.thinking != widget.thinking) {
      _syncState();
    }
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
      await controller?.runJavaScript(
        'window.verdureCall?.dispose(); window.whalePet?.dispose();',
      );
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
      final page = _isWhale
          ? await VerdureAssetServer.page('whale_pet/whale.html')
          : (await VerdureAssetServer.page(
              'call.html',
            )).replace(queryParameters: const {'desktop': '1'});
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
    if (_isWhale) {
      final mode = widget.thinking ? 'thinking' : 'idle';
      _runIfReady("window.whalePet?.setState('$mode')");
      return;
    }
    final state = jsonEncode({
      'callState': widget.thinking ? 'thinking' : 'listening',
      'emotion': widget.thinking ? 'thinking' : 'smile',
      'energy': 0,
    });
    _runIfReady('window.verdureCall?.setState($state)');
  }

  void _interact() {
    if (_isWhale) {
      _runIfReady('window.whalePet?.interact()');
    } else {
      _runIfReady("window.verdureCall?.interact('nod', 1800)");
    }
  }

  void _setDragging(bool active) {
    if (_isWhale) {
      _runIfReady('window.whalePet?.setDragging($active)');
    }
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

    final viewport = Stack(
      alignment: Alignment.center,
      children: [
        if (controller != null)
          Positioned.fill(
            child: IgnorePointer(
              ignoring: widget.floating,
              child: WebViewWidget(
                key: ValueKey(_loadId),
                controller: controller,
              ),
            ),
          ),
        if (!_supported)
          DecoratedBox(
            decoration: BoxDecoration(
              color: colors.surface.withValues(alpha: 0.9),
              borderRadius: BorderRadius.circular(14),
            ),
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
              child: Text(
                _isWhale ? '大肥鱼 Q 版' : '3D 喵伴',
                style: const TextStyle(fontSize: 12),
              ),
            ),
          )
        else if (_error case final error?)
          DecoratedBox(
            decoration: BoxDecoration(
              color: colors.surface.withValues(alpha: 0.92),
              borderRadius: BorderRadius.circular(14),
            ),
            child: Padding(
              padding: const EdgeInsets.all(8),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(error, style: const TextStyle(fontSize: 12)),
                  TextButton(onPressed: _load, child: const Text('重试')),
                ],
              ),
            ),
          )
        else if (!_ready)
          const SizedBox.square(
            dimension: 22,
            child: CircularProgressIndicator(strokeWidth: 2),
          ),
      ],
    );

    if (widget.floating) {
      return SizedBox(
        width: widget.width,
        height: widget.height,
        child: Stack(
          clipBehavior: Clip.none,
          children: [
            Positioned.fill(
              child: GestureDetector(
                behavior: HitTestBehavior.opaque,
                onTap: _interact,
                onScaleStart: (details) {
                  if (details.pointerCount == 1) _setDragging(true);
                  widget.onScaleStart?.call();
                },
                onScaleUpdate: (details) {
                  if (details.pointerCount >= 2 && details.scale != 1.0) {
                    widget.onScaleUpdate?.call(details.scale);
                  } else if (details.focalPointDelta != Offset.zero) {
                    widget.onDrag?.call(details.focalPointDelta);
                  }
                },
                onScaleEnd: (_) {
                  _setDragging(false);
                  widget.onScaleEnd?.call();
                },
                child: viewport,
              ),
            ),
            Positioned(
              top: widget.height * 0.12,
              right: widget.width * 0.12,
              child: Tooltip(
                message: '收起喵伴',
                child: Material(
                  color: colors.surface.withValues(alpha: 0.72),
                  shape: const CircleBorder(),
                  child: InkWell(
                    customBorder: const CircleBorder(),
                    onTap: widget.onClose,
                    child: Padding(
                      padding: const EdgeInsets.all(4),
                      child: Icon(
                        Icons.close_rounded,
                        size: 16,
                        color: colors.onSurfaceVariant,
                      ),
                    ),
                  ),
                ),
              ),
            ),
          ],
        ),
      );
    }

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
              Expanded(child: viewport),
            ],
          ),
        ),
      ),
    );
  }
}
