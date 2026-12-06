import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:webview_flutter/webview_flutter.dart';

import '../../services/realtime/verdure_asset_server.dart';

/// 承载 APK 内置的 Three.js Verdure EMO V2 形象定制器。
/// 渲染器、机器人网格和表情素材均随 APK 一起提供。
class VerdureStudioPage extends StatefulWidget {
  const VerdureStudioPage({super.key});

  @override
  State<VerdureStudioPage> createState() => _VerdureStudioPageState();
}

class _VerdureStudioPageState extends State<VerdureStudioPage>
    with WidgetsBindingObserver {
  static const _pet = MethodChannel('cn.miaoban/desktop_pet');
  bool _desktopRunning = false, _awaitPermission = false, _busy = false;
  late final WebViewController _controller;
  var _progress = 0;
  String? _error;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _controller = WebViewController()
      ..setJavaScriptMode(JavaScriptMode.unrestricted)
      ..setBackgroundColor(const Color(0xffeaf3f5))
      ..addJavaScriptChannel(
        'DesktopPetConfig',
        onMessageReceived: (_) => _syncDesktop(),
      )
      ..setNavigationDelegate(
        NavigationDelegate(
          onProgress: (progress) {
            if (mounted) setState(() => _progress = progress);
          },
          onWebResourceError: (error) {
            if (error.isForMainFrame == true && mounted) {
              setState(() => _error = error.description);
            }
          },
          onNavigationRequest: (request) =>
              Uri.tryParse(request.url)?.host == '127.0.0.1'
              ? NavigationDecision.navigate
              : NavigationDecision.prevent,
        ),
      );
    _load();
    _refreshDesktop();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) {
      if (_awaitPermission) {
        _awaitPermission = false;
        _finishPermission();
      } else {
        _refreshDesktop();
      }
    }
  }

  Future<void> _finishPermission() async {
    final status = await _pet.invokeMapMethod<String, dynamic>('status');
    if (!mounted) return;
    if (status?['allowed'] == true) {
      await _showDesktop();
    } else {
      ScaffoldMessenger.of(
        context,
      ).showSnackBar(const SnackBar(content: Text('尚未允许悬浮窗，可稍后点击“显示桌宠”重新开启')));
    }
  }

  Future<void> _refreshDesktop() async {
    if (!Platform.isAndroid) return;
    try {
      final status = await _pet.invokeMapMethod<String, dynamic>('status');
      if (mounted) setState(() => _desktopRunning = status?['running'] == true);
    } on PlatformException catch (_) {
    } on MissingPluginException catch (_) {}
  }

  Future<String> _desktopConfig() async {
    final value = await _controller.runJavaScriptReturningResult(
      "JSON.stringify(window.verdureStudio.configuration())",
    );
    final decoded = value is String ? jsonDecode(value) : value;
    return decoded is String ? decoded : jsonEncode(decoded);
  }

  Future<void> _syncDesktop() async {
    if (!Platform.isAndroid || _progress < 100) return;
    try {
      await _pet.invokeMethod('update', {'config': await _desktopConfig()});
    } catch (_) {}
  }

  Future<void> _showDesktop() async {
    if (_busy || !Platform.isAndroid) return;
    setState(() => _busy = true);
    try {
      final status = await _pet.invokeMapMethod<String, dynamic>('status');
      if (status?['allowed'] != true) {
        _awaitPermission = true;
        await _pet.invokeMethod('permission');
        return;
      }
      await _pet.invokeMethod('show', {'config': await _desktopConfig()});
      await Future<void>.delayed(const Duration(milliseconds: 600));
      await _refreshDesktop();
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(
              _desktopRunning
                  ? '桌宠已开启：可拖动拿起、摸头，点击 ⋮ 调整大小或关闭'
                  : '桌宠正在启动；如未显示，请检查系统悬浮窗权限',
            ),
          ),
        );
      }
    } catch (error) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text('桌宠开启失败：$error')));
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _hideDesktop() async {
    await _pet.invokeMethod('hide');
    await _refreshDesktop();
  }

  Future<void> _load() async {
    try {
      final uri = await VerdureAssetServer.page('index.html');
      if (mounted) await _controller.loadRequest(uri);
    } catch (error) {
      if (mounted) setState(() => _error = '无法加载形象，请重试');
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: const Text('3D 形象实验室'),
      actions: [
        if (Platform.isAndroid)
          TextButton.icon(
            onPressed: _busy || _progress < 100
                ? null
                : _desktopRunning
                ? _hideDesktop
                : _showDesktop,
            icon: Icon(
              _desktopRunning ? Icons.pets : Icons.picture_in_picture_alt,
            ),
            label: Text(_desktopRunning ? '关闭桌宠' : '显示桌宠'),
          ),
        IconButton(
          tooltip: '重新载入',
          onPressed: _controller.reload,
          icon: const Icon(Icons.refresh_rounded),
        ),
      ],
    ),
    bottomNavigationBar: Platform.isAndroid
        ? SafeArea(
            top: false,
            child: const Padding(
              padding: EdgeInsets.fromLTRB(16, 8, 16, 10),
              child: Text(
                '显示桌宠后返回手机桌面；桌宠 ⋮ 菜单可开启屏幕陪看和“你好喵伴”唤醒，首次需系统授权。换肤和拆装自动同步。',
                style: TextStyle(fontSize: 12),
              ),
            ),
          )
        : null,
    body: Stack(
      children: [
        WebViewWidget(controller: _controller),
        if (_progress < 100 && _error == null)
          LinearProgressIndicator(value: _progress / 100),
        if (_error != null)
          Center(
            child: Padding(
              padding: const EdgeInsets.all(28),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  const Icon(Icons.public_off_outlined, size: 52),
                  const SizedBox(height: 14),
                  const Text('3D 实验室无法加载', textAlign: TextAlign.center),
                  const SizedBox(height: 8),
                  Text(_error!, textAlign: TextAlign.center),
                  const SizedBox(height: 14),
                  FilledButton(
                    onPressed: () {
                      setState(() => _error = null);
                      _controller.reload();
                    },
                    child: const Text('重新尝试'),
                  ),
                ],
              ),
            ),
          ),
      ],
    ),
  );
}
