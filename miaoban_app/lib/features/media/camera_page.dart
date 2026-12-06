import 'dart:async';

import 'package:camera/camera.dart';
import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';

import '../../app/app_controller.dart';
import '../../core/models.dart';
import '../../core/widgets.dart';
import '../../services/media/device_adapter.dart';

class CameraPage extends StatefulWidget {
  final bool video;
  const CameraPage({super.key, this.video = false});
  @override
  State<CameraPage> createState() => _CameraPageState();
}

class _CameraPageState extends State<CameraPage> with WidgetsBindingObserver {
  AppController? app;
  bool busy = true, recording = false, front = false, ready = false;
  String? error;
  Timer? timer;
  final elapsed = Stopwatch();
  bool background = false;
  bool suspending = false;
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (app == null) {
      app = AppScope.of(context);
      initialize();
    }
  }

  Future<void> initialize() async {
    if (mounted) {
      setState(() {
        busy = true;
        error = null;
        ready = false;
      });
    }
    try {
      if (app!.mode != DeviceMode.phone) {
        throw StateError('真实项链尚未接入，请在设备管理中切换到手机模拟模式');
      }
      await app!.camera.initialize(video: widget.video, front: front);
      if (!mounted || background) {
        await app!.camera.dispose();
        return;
      }
      ready = true;
    } catch (e) {
      error = e.toString();
    } finally {
      if (mounted) setState(() => busy = false);
      if (background && !suspending) _pause();
    }
  }

  Future<void> capture({bool openResult = true}) async {
    if (busy) return;
    setState(() => busy = true);
    try {
      if (widget.video && !recording) {
        await app!.device.startVideo();
        recording = true;
        elapsed
          ..reset()
          ..start();
        app!.expressions.setState('video');
        timer = Timer.periodic(const Duration(seconds: 1), (_) {
          if (mounted) setState(() {});
        });
      } else {
        final path = widget.video
            ? await app!.device.stopVideo()
            : await app!.device.capturePhoto();
        elapsed.stop();
        recording = false;
        timer?.cancel();
        final entry = await app!.saveCapture(
          path,
          widget.video ? MediaKind.video : MediaKind.photo,
          durationMs: elapsed.elapsedMilliseconds,
        );
        if (mounted && openResult && !background) {
          await app!.camera.dispose();
          ready = false;
          if (mounted) await context.push('/media/${entry.id}');
          if (mounted && !background) await initialize();
        } else if (mounted) {
          toast(context, '录制已停止并保存');
        }
      }
    } catch (e) {
      recording = app!.camera.controller?.value.isRecordingVideo ?? false;
      if (!recording) {
        timer?.cancel();
        elapsed.stop();
      }
      app!.expressions.setState('error', temporary: true);
      if (mounted) toast(context, '采集未完成：$e');
    } finally {
      if (mounted) setState(() => busy = false);
      if (background && !suspending) _pause();
    }
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.paused) {
      background = true;
      _pause();
    }
    if (state == AppLifecycleState.resumed && background) {
      background = false;
      _resume();
    }
  }

  Future<void>? pausing;
  void _pause() {
    if (busy || suspending || !mounted) return;
    suspending = true;
    pausing = () async {
      try {
        if (recording) await capture(openResult: false);
        await app?.camera.dispose();
        ready = false;
        if (mounted) setState(() {});
      } finally {
        suspending = false;
      }
    }();
  }

  Future<void> _resume() async {
    await pausing;
    if (mounted && !busy) await initialize();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    timer?.cancel();
    elapsed.stop();
    app?.camera.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final camera = app?.camera.controller;
    return PopScope(
      canPop: !recording && !busy,
      onPopInvokedWithResult: (didPop, result) async {
        if (!didPop && recording && !busy) {
          await capture(openResult: false);
          if (context.mounted && !recording) Navigator.pop(context);
        }
      },
      child: Scaffold(
        appBar: AppBar(title: Text(widget.video ? '记录一段生活' : '留住这一刻')),
        body: SafeArea(
          child: Column(
            children: [
              Expanded(
                child: Padding(
                  padding: const EdgeInsets.all(16),
                  child: ClipRRect(
                    borderRadius: BorderRadius.circular(24),
                    child: error != null
                        ? Center(
                            child: Column(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                Padding(
                                  padding: const EdgeInsets.all(16),
                                  child: Text(
                                    error!,
                                    textAlign: TextAlign.center,
                                  ),
                                ),
                                FilledButton(
                                  onPressed: initialize,
                                  child: const Text('重试'),
                                ),
                              ],
                            ),
                          )
                        : ready && camera != null
                        ? Center(child: CameraPreview(camera))
                        : const Center(child: CircularProgressIndicator()),
                  ),
                ),
              ),
              if (widget.video)
                Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 20),
                  child: Text(
                    '${app?.camera.configurationNote ?? '请求 1920×1080 · 30 fps'}\n${camera?.value.previewSize == null ? '等待相机初始化' : '预览流：${camera!.value.previewSize!.width.toInt()}×${camera.value.previewSize!.height.toInt()}'}\n成片参数以文件信息为准，预览尺寸不是录制尺寸。',
                    textAlign: TextAlign.center,
                    style: Theme.of(context).textTheme.bodySmall,
                  ),
                ),
              if (recording)
                Padding(
                  padding: const EdgeInsets.all(8),
                  child: Text(
                    '● ${durationLabel(elapsed.elapsedMilliseconds)}',
                    style: const TextStyle(color: Colors.red, fontSize: 24),
                  ),
                ),
              Padding(
                padding: const EdgeInsets.all(20),
                child: Row(
                  mainAxisAlignment: MainAxisAlignment.center,
                  children: [
                    IconButton(
                      tooltip: '切换摄像头',
                      onPressed: busy || recording
                          ? null
                          : () {
                              front = !front;
                              initialize();
                            },
                      icon: const Icon(Icons.cameraswitch_outlined),
                    ),
                    const SizedBox(width: 20),
                    FilledButton.icon(
                      onPressed: busy || !ready ? null : () => capture(),
                      icon: Icon(
                        recording
                            ? Icons.stop
                            : widget.video
                            ? Icons.videocam
                            : Icons.camera_alt,
                      ),
                      label: Text(
                        busy
                            ? '请稍候'
                            : recording
                            ? '停止并保存'
                            : widget.video
                            ? '开始录像'
                            : '拍照',
                      ),
                    ),
                    const SizedBox(width: 20),
                    const SizedBox(width: 48),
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
