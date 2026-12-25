import 'dart:async';
import 'dart:io';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:go_router/go_router.dart';

import '../../app/app_controller.dart';
import '../../core/models.dart';
import '../../core/widgets.dart';
import '../../services/api/backend_service.dart';
import '../../services/local/screen_awake.dart';

class AssistantPage extends StatefulWidget {
  final bool autoStart;
  const AssistantPage({super.key, this.autoStart = false});
  @override
  State<AssistantPage> createState() => _AssistantPageState();
}

class _AssistantPageState extends State<AssistantPage>
    with WidgetsBindingObserver {
  static const maxRecordingDuration = Duration(hours: 1);
  AppController? app;
  String mode = '会议 / 组会';
  bool busy = false, recording = false;
  bool background = false;
  Timer? timer;
  final elapsed = Stopwatch();
  final taskText = TextEditingController();
  bool sending = false;
  bool importing = false;

  Future<void> importReportMedia({required bool video}) async {
    if (recording || busy || sending || importing) return;
    setState(() => importing = true);
    String? preparedPath;
    try {
      final file = await FilePicker.pickFile(
        type: video ? FileType.video : FileType.audio,
      );
      if (file == null) return;
      final source = file.path;
      if (source == null) throw StateError('请先把文件下载到本机，再选择导入');
      final prepared = await const MethodChannel('cn.miaoban/device')
          .invokeMapMethod<String, dynamic>('prepareReportMedia', {
            'path': source,
          });
      preparedPath = prepared?['path'] as String?;
      if (preparedPath == null) throw StateError('无法读取音轨，请选择带声音的文件');
      final entry = await app!.media.importFile(
        preparedPath,
        MediaKind.audio,
        title: '${video ? '视频音轨' : '导入音频'} · ${file.name}',
        category: mode,
        durationMs: (prepared?['duration_ms'] as num?)?.toInt() ?? 0,
      );
      await app!.refresh();
      if (!mounted) return;
      final organize = await showDialog<bool>(
        context: context,
        builder: (dialog) => AlertDialog(
          title: const Text('文件已导入'),
          content: Text('${file.name}\n已保存完整音轨，可按“$mode”整理成含完整原文与总结的 Word 报告。'),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(dialog, false),
              child: const Text('稍后整理'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(dialog, true),
              child: const Text('上传并整理'),
            ),
          ],
        ),
      );
      if (organize == true && mounted) await processRecording(entry);
    } on PlatformException catch (error) {
      if (mounted) toast(context, error.message ?? '音视频导入失败');
    } catch (error) {
      if (mounted) toast(context, '导入失败：$error');
    } finally {
      if (preparedPath != null) {
        try {
          await File(preparedPath).delete();
        } on FileSystemException catch (_) {}
      }
      if (mounted) setState(() => importing = false);
    }
  }

  Future<void> _explainUnavailable({required bool recording}) async {
    final controller = app!;
    if (!controller.backendLoginRequired) {
      toast(
        context,
        recording
            ? '${controller.aiUnavailableMessage}，录音仍保存在本机'
            : controller.aiUnavailableMessage,
      );
      return;
    }
    final relogin = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        icon: const Icon(Icons.lock_clock_outlined),
        title: const Text('需要重新登录一次'),
        content: Text(
          recording
              ? '这段录音已经安全保存在本机。当前是旧版本留下的本机账号状态，尚未迁移到公网服务。请用原手机号和密码重新登录，账号会自动迁移，之后其他设备也能登录。'
              : '当前是旧版本留下的本机账号状态，尚未迁移到公网服务。请用原手机号和密码重新登录一次。',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('稍后'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('去重新登录'),
          ),
        ],
      ),
    );
    if (relogin == true && mounted) {
      // 先等弹窗路由退出，再由控制器刷新 GoRouter；手动重复跳转会导致路由重复销毁。
      await Future<void>.delayed(Duration.zero);
      if (!mounted) return;
      await controller.logout();
    }
  }

  Future<void> processRecording(MediaEntry entry) async {
    if (sending) return;
    setState(() => sending = true);
    try {
      final client = await app!.ensureAi(force: true);
      if (!mounted) return;
      if (client == null) {
        await _explainUnavailable(recording: true);
        return;
      }
      final kind = entry.category == '就诊记录'
          ? 'medical'
          : entry.category == '语音备忘'
          ? 'memo'
          : 'meeting';
      final uploaded = await client.uploadRecording(entry.path, kind);
      final job = await client.createReport('${uploaded['id']}', kind);
      if (mounted) toast(context, '音频已上传，任务 ${job['id']} 已提交；完成后在报告页下载 Word');
    } catch (e) {
      if (mounted) toast(context, BackendService.explain(e));
    } finally {
      if (mounted) setState(() => sending = false);
    }
  }

  Future<void> extractTextTask() async {
    final text = taskText.text.trim();
    if (text.isEmpty) return;
    final client = await app!.ensureAi(force: true);
    if (!mounted) return;
    if (client == null) {
      await _explainUnavailable(recording: false);
      return;
    }
    try {
      final job = await client.extractTasks(text);
      if (mounted) toast(context, '提取任务 ${job['id']} 已提交；请到任务中心确认建议');
    } catch (e) {
      if (mounted) toast(context, BackendService.explain(e));
    }
  }

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    app ??= AppScope.of(context);
  }

  Future<void> toggle() async {
    if (busy || importing) return;
    setState(() => busy = true);
    var failed = false;
    try {
      if (!recording) {
        await app!.device.startAudio();
        await ScreenAwake.setEnabled(true);
        if (!mounted) {
          final path = await app!.device.stopAudio();
          await ScreenAwake.setEnabled(false);
          await app!.saveCapture(path, MediaKind.audio, category: mode);
          return;
        }
        recording = true;
        elapsed
          ..reset()
          ..start();
        app!.expressions.setState('listening');
        timer = Timer.periodic(const Duration(seconds: 1), (_) {
          if (!mounted) return;
          if (recording && !busy && elapsed.elapsed >= maxRecordingDuration) {
            unawaited(_finishAtLimit());
          } else {
            setState(() {});
          }
        });
      } else {
        recording = false;
        final path = await app!.device.stopAudio();
        await ScreenAwake.setEnabled(false);
        elapsed.stop();
        timer?.cancel();
        await app!.saveCapture(
          path,
          MediaKind.audio,
          category: mode,
          durationMs: elapsed.elapsedMilliseconds,
        );
        if (mounted) toast(context, '录音已保存到本机');
      }
    } catch (e) {
      failed = true;
      recording = app!.audio.recording;
      if (!recording) {
        timer?.cancel();
        elapsed.stop();
        unawaited(ScreenAwake.setEnabled(false));
      }
      if (mounted) toast(context, '录音未完成：$e');
      app!.expressions.setState('error', temporary: true);
    } finally {
      if (mounted) setState(() => busy = false);
      if (mounted && background && recording && !failed) unawaited(toggle());
    }
  }

  Future<void> _finishAtLimit() async {
    await toggle();
    if (mounted && !recording) toast(context, '已录满 1 小时，录音已保存到本机');
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.paused) {
      background = true;
      if (recording && !busy) unawaited(toggle());
    } else if (state == AppLifecycleState.resumed) {
      background = false;
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    timer?.cancel();
    taskText.dispose();
    elapsed.stop();
    unawaited(ScreenAwake.setEnabled(false));
    if (recording) {
      recording = false;
      unawaited(_saveOnExit());
    }
    super.dispose();
  }

  Future<void> _saveOnExit() async {
    final a = app!;
    try {
      final path = await a.device.stopAudio();
      await a.saveCapture(
        path,
        MediaKind.audio,
        category: mode,
        durationMs: elapsed.elapsedMilliseconds,
      );
    } catch (e) {
      a.notice = '离开页面时录音保存失败：$e';
      await a.refresh();
    }
  }

  @override
  Widget build(BuildContext context) {
    final a = AppScope.of(context);
    final recordings = a.entries
        .where((e) => e.kind == MediaKind.audio)
        .toList();
    return PageBody(
      children: [
        Text(
          '说出来，喵帮你记住。',
          style: Theme.of(context).textTheme.headlineSmall
              ?.copyWith(fontWeight: FontWeight.w700),
        ),
        const SizedBox(height: 8),
        const Text('留住声音，也留住重要的事。'),
        const SizedBox(height: 20),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(20),
            child: Column(
              children: [
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: ['会议 / 组会', '就诊记录', '语音备忘']
                      .map(
                        (s) => ChoiceChip(
                          label: Text(s),
                          selected: mode == s,
                          onSelected: recording || busy || importing
                              ? null
                              : (_) => setState(() => mode = s),
                        ),
                      )
                      .toList(),
                ),
                const SizedBox(height: 24),
                ListenableBuilder(
                  listenable: a.expressions,
                  builder: (c, _) => ExpressionView(
                    expression: a.expressions.current,
                    size: 108,
                  ),
                ),
                const SizedBox(height: 16),
                Text(
                  durationLabel(elapsed.elapsedMilliseconds),
                  style: Theme.of(context).textTheme.displaySmall,
                ),
                const SizedBox(height: 8),
                Text(recording ? '正在认真听 · 离开页面会停止并保存' : '准备好了，就开始吧'),
                const SizedBox(height: 4),
                const Text('单次最长 1 小时；录满后自动保存。请保持此页面打开。'),
                const SizedBox(height: 20),
                FilledButton.icon(
                  onPressed: busy || importing ? null : () => toggle(),
                  icon: Icon(recording ? Icons.stop : Icons.mic),
                  label: Text(
                    busy
                        ? '正在保存'
                        : recording
                        ? '停止录音'
                        : '开始录音',
                  ),
                ),
              ],
            ),
          ),
        ),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text(
                  '导入会议录音 / 录像',
                  style: TextStyle(fontSize: 18, fontWeight: FontWeight.w700),
                ),
                const SizedBox(height: 8),
                const Text(
                  '单个文件最长1小时。视频会提取完整音轨，整理内容以声音为依据。报告含完整转写原文和重要内容总结，可导出 Word。',
                ),
                const SizedBox(height: 12),
                Wrap(
                  spacing: 10,
                  runSpacing: 8,
                  children: [
                    OutlinedButton.icon(
                      onPressed: recording || busy || sending || importing
                          ? null
                          : () => importReportMedia(video: false),
                      icon: const Icon(Icons.audio_file_outlined),
                      label: const Text('添加音频'),
                    ),
                    OutlinedButton.icon(
                      onPressed: recording || busy || sending || importing
                          ? null
                          : () => importReportMedia(video: true),
                      icon: const Icon(Icons.video_file_outlined),
                      label: const Text('添加视频'),
                    ),
                  ],
                ),
                if (importing)
                  const Padding(
                    padding: EdgeInsets.only(top: 8),
                    child: Text('正在导入并准备音轨，请保持 App 打开…'),
                  ),
              ],
            ),
          ),
        ),
        if (a.notice != null) InfoCard(a.notice!),
        const SectionTitle('个人助理'),
        Card(
          child: ListTile(
            leading: const Icon(Icons.hub_outlined),
            title: const Text('喵伴的小帮手'),
            subtitle: const Text('录音整理、待办提取与生成进度'),
            trailing: const Icon(Icons.chevron_right),
            onTap: () => context.push('/agent-jobs'),
          ),
        ),
        Card(
          child: ListTile(
            leading: const Icon(Icons.check_circle_outline),
            title: const Text('我的待办'),
            subtitle: Text('${a.todos.where((t) => !t.done).length} 项未完成'),
            trailing: const Icon(Icons.chevron_right),
            onTap: recording ? null : () => context.push('/tasks'),
          ),
        ),
        Row(
          children: [
            Expanded(
              child: Card(
                child: ListTile(
                  leading: const Icon(Icons.description_outlined),
                  title: const Text('会议报告'),
                  subtitle: const Text('真实原文整理'),
                  onTap: recording
                      ? null
                      : () => context.push('/reports/meeting'),
                ),
              ),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: Card(
                child: ListTile(
                  leading: const Icon(Icons.health_and_safety_outlined),
                  title: const Text('就诊摘要'),
                  subtitle: const Text('原文核对'),
                  onTap: recording
                      ? null
                      : () => context.push('/reports/medical'),
                ),
              ),
            ),
          ],
        ),
        const SectionTitle('录音与导入档案'),
        if (recordings.isEmpty)
          const EmptyState(
            title: '还没有音频档案',
            subtitle: '可以直接录音，也可以添加已有音频。',
            icon: Icons.mic_none,
          ),
        ...recordings.map(
          (e) => Card(
            child: Column(
              children: [
                ListTile(
                  leading: CircleAvatar(
                    backgroundColor: Theme.of(
                      context,
                    ).colorScheme.primaryContainer,
                    child: Icon(
                      Icons.graphic_eq_rounded,
                      color: Theme.of(context).colorScheme.onPrimaryContainer,
                    ),
                  ),
                  title: Text(
                    e.title,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                  ),
                  subtitle: Text(
                    '${durationLabel(e.durationMs)} · ${sizeLabel(e.bytes)}',
                  ),
                  onTap: recording ? null : () => context.push('/media/${e.id}'),
                  trailing: IconButton(
                    tooltip: '直接删除记录',
                    onPressed: recording || sending || importing || busy
                        ? null
                        : () => guarded(
                            context,
                            () => AppScope.of(context).deleteMedia(e),
                          ),
                    icon: Icon(
                      Icons.delete_outline_rounded,
                      color: Theme.of(context).colorScheme.error,
                    ),
                  ),
                ),
                Padding(
                  padding: const EdgeInsets.fromLTRB(12, 0, 12, 6),
                  child: Row(
                    mainAxisAlignment: MainAxisAlignment.end,
                    children: [
                      TextButton.icon(
                        onPressed: recording || sending || importing || busy
                            ? null
                            : () => processRecording(e),
                        icon: const Icon(Icons.cloud_upload_outlined, size: 18),
                        label: const Text('上传并整理'),
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ),
        ),
        const SectionTitle('从文字提取待办'),
        TextField(
          controller: taskText,
          minLines: 2,
          maxLines: 4,
          decoration: const InputDecoration(hintText: '粘贴一段会议记录或备忘文字'),
        ),
        const SizedBox(height: 8),
        FilledButton.tonalIcon(
          onPressed: extractTextTask,
          icon: const Icon(Icons.playlist_add),
          label: const Text('提取待确认任务'),
        ),
      ],
    );
  }
}
