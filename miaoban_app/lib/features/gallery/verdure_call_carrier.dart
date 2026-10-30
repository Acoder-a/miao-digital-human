import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/gestures.dart';
import 'package:webview_flutter/webview_flutter.dart';

import '../../services/backend_service.dart';
import '../../services/verdure_asset_server.dart';

/// 实时通话使用的真实 STL 模型，面部屏幕由模型纹理承载。
class VerdureCallCarrier extends StatefulWidget {
  final BackendService service;
  final Map<String, dynamic> profile;
  final String callState;
  final String emotion;
  final double speechEnergy;

  const VerdureCallCarrier({
    super.key,
    required this.service,
    required this.profile,
    required this.callState,
    required this.emotion,
    required this.speechEnergy,
  });

  @override
  State<VerdureCallCarrier> createState() => _VerdureCallCarrierState();
}

class _VerdureCallCarrierState extends State<VerdureCallCarrier> {
  late final WebViewController _web;
  bool _ready = false;
  String? _error;
  Timer? _flush;
  Timer? _loadTimeout;
  bool _dirty = true;
  bool _sending = false;
  String? _portrait;
  String? _talkingPortrait;
  int _portraitGeneration = 0;

  @override
  void initState() {
    super.initState();
    _web = WebViewController()
      ..setJavaScriptMode(JavaScriptMode.unrestricted)
      ..setBackgroundColor(const Color(0xff07111f))
      ..addJavaScriptChannel(
        'VerdureBridge',
        onMessageReceived: (message) {
          if (!mounted) return;
          final data = jsonDecode(message.message) as Map<String, dynamic>;
          if (data['type'] == 'ready') {
            _loadTimeout?.cancel();
            setState(() {
              _ready = true;
              _error = null;
            });
            _dirty = true;
            unawaited(_sendState());
            unawaited(_sendPortrait());
          } else if (data['type'] == 'error') {
            _loadTimeout?.cancel();
            setState(() => _error = '3D 形象暂时无法显示，请重试');
            debugPrint('Verdure render error: ${data['message']}');
          }
        },
      )
      ..setNavigationDelegate(
        NavigationDelegate(
          onWebResourceError: (error) {
            if (error.isForMainFrame == true && mounted) {
              setState(() => _error = '3D 页面加载失败，请重试');
            }
          },
          onNavigationRequest: (request) {
            final uri = Uri.tryParse(request.url);
            return uri?.host == '127.0.0.1' && uri?.port == 18764
                ? NavigationDecision.navigate
                : NavigationDecision.prevent;
          },
        ),
      );
    _flush = Timer.periodic(const Duration(milliseconds: 100), (_) {
      if (_dirty && _ready && !_sending) unawaited(_sendState());
    });
    unawaited(_load());
    unawaited(_loadPortrait());
  }

  Future<void> _load() async {
    _loadTimeout?.cancel();
    if (mounted) {
      setState(() {
        _ready = false;
        _error = null;
      });
    }
    try {
      final uri = await VerdureAssetServer.page('call.html');
      if (!mounted) return;
      await _web.loadRequest(uri);
      _loadTimeout = Timer(const Duration(seconds: 30), () {
        if (mounted && !_ready) {
          setState(() => _error = '3D 形象加载较慢，可点击重试');
        }
      });
    } catch (error) {
      if (mounted) setState(() => _error = '无法准备 3D 形象，请重试');
    }
  }

  Future<void> _sendState() async {
    if (!_ready || !mounted || _sending) return;
    _dirty = false;
    _sending = true;
    final payload = jsonEncode({
      'callState': widget.callState,
      'emotion': widget.emotion,
      'energy': widget.speechEnergy.clamp(0.0, 1.0),
    });
    try {
      await _web.runJavaScript('window.verdureCall?.setState($payload);');
    } catch (_) {
      _dirty = true;
    } finally {
      _sending = false;
    }
  }

  String _dataImage(Uint8List data) =>
      'data:image/${data.length > 2 && data[0] == 0xff && data[1] == 0xd8 ? 'jpeg' : 'png'};base64,${base64Encode(data)}';

  Future<void> _loadPortrait() async {
    final generation = ++_portraitGeneration;
    _portrait = null;
    _talkingPortrait = null;
    final profile = widget.profile;
    if (profile['id'] != 'miaoban' &&
        (profile['has_photo'] == true || profile['avatar_state'] == 'ready')) {
      try {
        final image = await widget.service.companionAvatar('${profile['id']}');
        if (!mounted || generation != _portraitGeneration) return;
        _portrait = _dataImage(image);
        if (profile['mouth_ready'] == true) {
          final talking = await widget.service.companionAvatar(
            '${profile['id']}',
            talking: true,
          );
          if (!mounted || generation != _portraitGeneration) return;
          _talkingPortrait = _dataImage(talking);
        }
      } catch (_) {
        // 自定义头像缺失时，通话和内置微笑表情仍可正常使用。
      }
    }
    if (mounted && generation == _portraitGeneration) await _sendPortrait();
  }

  Future<void> _sendPortrait() async {
    if (!_ready || !mounted) return;
    try {
      await _web.runJavaScript(
        'window.verdureCall?.setPortrait(${jsonEncode({'image': _portrait, 'talking': _talkingPortrait})});',
      );
    } catch (_) {
      /* 页面就绪事件触发后会再次尝试。 */
    }
  }

  @override
  void didUpdateWidget(covariant VerdureCallCarrier oldWidget) {
    super.didUpdateWidget(oldWidget);
    _dirty = true;
    if (oldWidget.profile['id'] != widget.profile['id'] ||
        oldWidget.profile['avatar_state'] != widget.profile['avatar_state'] ||
        oldWidget.profile['mouth_ready'] != widget.profile['mouth_ready'] ||
        oldWidget.service != widget.service) {
      unawaited(_loadPortrait());
    }
  }

  @override
  void dispose() {
    _flush?.cancel();
    _loadTimeout?.cancel();
    _portraitGeneration++;
    unawaited(
      _web.runJavaScript('window.verdureCall?.dispose();').catchError((_) {}),
    );
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Stack(
    fit: StackFit.expand,
    children: [
      WebViewWidget(
        controller: _web,
        gestureRecognizers: {
          Factory<OneSequenceGestureRecognizer>(() => EagerGestureRecognizer()),
        },
      ),
      if (!_ready && _error == null)
        const IgnorePointer(
          child: Center(
            child: CircularProgressIndicator(color: Color(0xff79e7dd)),
          ),
        ),
      if (_error != null)
        Center(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Text(_error!, style: const TextStyle(color: Colors.white70)),
              TextButton(onPressed: _load, child: const Text('重新加载 3D 形象')),
            ],
          ),
        ),
    ],
  );
}
