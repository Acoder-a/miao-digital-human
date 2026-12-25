import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:video_player/video_player.dart';
import 'package:just_audio/just_audio.dart';
import 'package:share_plus/share_plus.dart';

import '../../app/app_controller.dart';
import '../../core/models.dart';
import '../../core/widgets.dart';
import '../comic/shape_editor.dart';

class MediaPage extends StatefulWidget {
  final int id;
  const MediaPage({super.key, required this.id});
  @override
  State<MediaPage> createState() => _MediaPageState();
}

class _MediaPageState extends State<MediaPage> with WidgetsBindingObserver {
  VideoPlayerController? video;
  AudioPlayer? audio;
  MediaEntry? entry;
  String? error;
  bool loaded = false;
  int imageRevision = 0;
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!loaded) {
      loaded = true;
      load();
    }
  }

  Future<void> load() async {
    try {
      entry = AppScope.of(context).entries
          .where((e) => e.id == widget.id)
          .firstOrNull;
      if (entry == null) throw StateError('这条记录已不存在');
      if (!await File(entry!.path).exists()) throw StateError('本地文件已丢失');
      if (entry!.kind == MediaKind.video) {
        video = VideoPlayerController.file(File(entry!.path));
        await video!.initialize();
      }
      if (entry!.kind == MediaKind.audio) {
        audio = AudioPlayer();
        await audio!.setFilePath(entry!.path);
      }
    } catch (e) {
      error = e.toString();
    }
    if (mounted) setState(() {});
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state != AppLifecycleState.resumed) {
      video?.pause();
      audio?.pause();
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    video?.dispose();
    audio?.dispose();
    super.dispose();
  }

  Future<void> rename() async {
    final app = AppScope.of(context);
    final input = TextEditingController(text: entry!.title);
    final value = await showDialog<String>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('重命名'),
        content: TextField(controller: input, autofocus: true, maxLength: 80),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(c),
            child: const Text('取消'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(c, input.text.trim()),
            child: const Text('保存'),
          ),
        ],
      ),
    );
    if (value == null || value.isEmpty) return;
    await app.db.updateMedia(entry!.id!, {'title': value});
    await app.refresh();
    if (mounted) {
      setState(() => entry = app.entries.firstWhere((e) => e.id == widget.id));
    }
  }

  Future<void> editComic() async {
    final current = entry!;
    final jobId = current.category!.substring('ai_job:'.length);
    final app = AppScope.of(context);
    final service = await app.ensureAi();
    if (service == null) throw StateError('电脑 AI 服务未连接');
    final job = await service.job(jobId);
    if (!mounted) return;
    if (job['state'] != 'succeeded') throw StateError('这张动漫图尚未完成');
    final result = Map<String, dynamic>.from(job['result'] as Map);
    final count = (result['count'] as num).toInt();
    final captions =
        (result['captions'] as List?)?.map((e) => '$e').toList() ??
        List<String>.filled(count, '');
    final inputs = captions.map((e) => TextEditingController(text: e)).toList();
    var layout = '${result['layout'] ?? 'auto'}';
    var anchors = comicAnchorsFromJson(result['anchors'], count);
    try {
      final save = await showDialog<bool>(
        context: context,
        builder: (dialogContext) => StatefulBuilder(
          builder: (dialogContext, setDialog) => AlertDialog(
            title: const Text('修改漫画配文与排版'),
            content: SizedBox(
              width: 420,
              height: 420,
              child: ListView(
                children: [
                  const Text('配文直接叠在对应画面内；不确定时可留空。改字或换拼片形状不会再次调用生图模型。'),
                  const SizedBox(height: 12),
                  if (count > 1)
                    DropdownButtonFormField<String>(
                      initialValue: layout,
                      decoration: const InputDecoration(labelText: '拼片形状'),
                      items: const [
                        DropdownMenuItem(value: 'auto', child: Text('自动异形拼片')),
                        DropdownMenuItem(
                          value: 'scrapbook',
                          child: Text('自由拼片'),
                        ),
                        DropdownMenuItem(
                          value: 'diagonal',
                          child: Text('斜切拼片'),
                        ),
                        DropdownMenuItem(value: 'story', child: Text('主次分镜')),
                        DropdownMenuItem(value: 'grid', child: Text('整齐画格')),
                        DropdownMenuItem(value: 'circle', child: Text('圆形分镜')),
                        DropdownMenuItem(value: 'custom', child: Text('自定形状')),
                      ],
                      onChanged: (value) {
                        if (value != null) setDialog(() => layout = value);
                      },
                    ),
                  if (count > 1 && layout == 'custom')
                    ComicShapeEditor(
                      anchors: anchors,
                      onChanged: (value) => setDialog(() => anchors = value),
                    ),
                  for (var i = 0; i < inputs.length; i++)
                    Padding(
                      padding: const EdgeInsets.only(top: 10),
                      child: TextField(
                        controller: inputs[i],
                        maxLength: 12,
                        decoration: InputDecoration(
                          labelText: '第 ${i + 1} 张配文',
                        ),
                      ),
                    ),
                ],
              ),
            ),
            actions: [
              TextButton(
                onPressed: () => Navigator.pop(dialogContext, false),
                child: const Text('取消'),
              ),
              FilledButton(
                onPressed: () => Navigator.pop(dialogContext, true),
                child: const Text('保存新成图'),
              ),
            ],
          ),
        ),
      );
      if (save != true) return;
      final values = inputs.map((e) => e.text.trim()).toList();
      await service.updateComicComposition(
        jobId,
        values,
        layout,
        layout == 'custom' ? comicAnchorsToJson(anchors) : null,
      );
      final bytes = await service.jobFile(jobId);
      await File(current.path).writeAsBytes(bytes, flush: true);
      await FileImage(File(current.path)).evict();
      await app.db.updateMedia(current.id!, {
        'bytes': bytes.length,
        'width': 1440,
        'height': 1440,
      });
      await app.refresh();
      if (mounted) {
        setState(() {
          entry = app.entries.firstWhere((item) => item.id == current.id);
          imageRevision++;
        });
        toast(context, '漫画配文已更新');
      }
    } finally {
      for (final input in inputs) {
        input.dispose();
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context);
    final e = entry;
    return Scaffold(
      appBar: AppBar(
        title: const Text('记录详情'),
        actions: [
          if (e != null)
            IconButton(
              tooltip: '收藏',
              onPressed: () => guarded(context, () async {
                await app.favorite(e);
                if (mounted) {
                  setState(
                    () => entry = app.entries.firstWhere((m) => m.id == e.id),
                  );
                }
              }),
              icon: Icon(e.favorite ? Icons.favorite : Icons.favorite_border),
            ),
        ],
      ),
      body: PageBody(
        children: [
          if (error != null) InfoCard(error!),
          if (e != null) ...[
            Text(e.title, style: Theme.of(context).textTheme.headlineSmall),
            const SizedBox(height: 18),
            if (error == null &&
                (e.kind == MediaKind.photo || e.kind == MediaKind.collage))
              ClipRRect(
                borderRadius: BorderRadius.circular(20),
                child: Image.file(
                  File(e.path),
                  key: ValueKey('${e.path}-$imageRevision'),
                  fit: BoxFit.contain,
                  errorBuilder: (_, e, s) => const Text('图片无法显示'),
                ),
              ),
            if (video != null && video!.value.isInitialized)
              ListenableBuilder(
                listenable: video!,
                builder: (c, _) => Column(
                  children: [
                    AspectRatio(
                      aspectRatio: video!.value.aspectRatio,
                      child: VideoPlayer(video!),
                    ),
                    VideoProgressIndicator(video!, allowScrubbing: true),
                    IconButton(
                      tooltip: video!.value.isPlaying ? '暂停' : '播放',
                      onPressed: () => guarded(context, () async {
                        if (video!.value.isPlaying) {
                          await video!.pause();
                        } else {
                          if (video!.value.position >= video!.value.duration) {
                            await video!.seekTo(Duration.zero);
                          }
                          await video!.play();
                        }
                      }),
                      icon: Icon(
                        video!.value.isPlaying
                            ? Icons.pause_circle
                            : Icons.play_circle,
                        size: 52,
                      ),
                    ),
                    Text(
                      '${durationLabel(video!.value.position.inMilliseconds)} / ${durationLabel(video!.value.duration.inMilliseconds)}',
                    ),
                  ],
                ),
              ),
            if (audio != null)
              StreamBuilder<PlayerState>(
                stream: audio!.playerStateStream,
                builder: (c, s) => Card(
                  child: Padding(
                    padding: const EdgeInsets.all(24),
                    child: Column(
                      children: [
                        const Icon(Icons.graphic_eq, size: 60),
                        const SizedBox(height: 16),
                        StreamBuilder<Duration>(
                          stream: audio!.positionStream,
                          builder: (c, s) => Column(
                            children: [
                              Slider(
                                value: (s.data?.inMilliseconds ?? 0)
                                    .toDouble()
                                    .clamp(
                                      0,
                                      (audio!.duration?.inMilliseconds ?? 1)
                                          .toDouble(),
                                    ),
                                max: (audio!.duration?.inMilliseconds ?? 1)
                                    .toDouble()
                                    .clamp(1, double.infinity),
                                onChanged: (v) => audio!.seek(
                                  Duration(milliseconds: v.round()),
                                ),
                              ),
                              Text(
                                '${durationLabel(s.data?.inMilliseconds ?? 0)} / ${durationLabel(audio!.duration?.inMilliseconds ?? e.durationMs)}',
                              ),
                            ],
                          ),
                        ),
                        FilledButton.icon(
                          onPressed: () => guarded(context, () async {
                            if (audio!.playing &&
                                audio!.processingState !=
                                    ProcessingState.completed) {
                              await audio!.pause();
                            } else {
                              if (audio!.processingState ==
                                  ProcessingState.completed) {
                                await audio!.seek(Duration.zero);
                              }
                              audio!.play();
                            }
                          }),
                          icon: Icon(
                            audio!.playing &&
                                    audio!.processingState !=
                                        ProcessingState.completed
                                ? Icons.pause
                                : Icons.play_arrow,
                          ),
                          label: Text(
                            audio!.playing &&
                                    audio!.processingState !=
                                        ProcessingState.completed
                                ? '暂停录音'
                                : '播放录音',
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              ),
            const SectionTitle('文件信息'),
            Text('创建时间  ${timeLabel(e.createdAt)}'),
            const SizedBox(height: 8),
            Text('文件大小  ${sizeLabel(e.bytes)}'),
            if (e.durationMs > 0)
              Padding(
                padding: const EdgeInsets.only(top: 8),
                child: Text('实际时长  ${durationLabel(e.durationMs)}'),
              ),
            if (e.width != null)
              Padding(
                padding: const EdgeInsets.only(top: 8),
                child: Text('文件分辨率  ${e.width} × ${e.height}'),
              ),
            if (e.kind == MediaKind.video)
              Padding(
                padding: const EdgeInsets.only(top: 8),
                child: Text(
                  '文件帧率  ${e.fps == null ? '元数据未提供，未知' : '${e.fps!.toStringAsFixed(2)} fps（文件元数据）'}',
                ),
              ),
            const SizedBox(height: 8),
            SelectableText(
              e.path,
              style: Theme.of(context).textTheme.bodySmall,
            ),
            const SizedBox(height: 20),
            Wrap(
              spacing: 10,
              runSpacing: 10,
              children: [
                if (e.kind == MediaKind.collage &&
                    (e.category?.startsWith('ai_job:') ?? false))
                  OutlinedButton.icon(
                    onPressed: () => guarded(context, editComic),
                    icon: const Icon(Icons.draw_outlined),
                    label: const Text('修改漫画配文'),
                  ),
                OutlinedButton.icon(
                  onPressed: () => guarded(context, rename),
                  icon: const Icon(Icons.edit_outlined),
                  label: const Text('重命名'),
                ),
                if (e.kind == MediaKind.photo || e.kind == MediaKind.collage)
                  OutlinedButton.icon(
                    onPressed: () => guarded(context, () async {
                      await const MethodChannel('cn.miaoban/device')
                          .invokeMethod('exportImage', {'path': e.path});
                      if (context.mounted) {
                        toast(context, '已保存至系统相册 Pictures/Miaoban');
                      }
                    }),
                    icon: const Icon(Icons.download),
                    label: const Text('保存到相册'),
                  ),
                if (e.kind == MediaKind.photo || e.kind == MediaKind.collage)
                  OutlinedButton.icon(
                    onPressed: () => guarded(context, () async {
                      await SharePlus.instance.share(
                        ShareParams(
                          files: [XFile(e.path)],
                          text: e.kind == MediaKind.collage
                              ? '喵伴 · 我的漫画故事'
                              : '喵伴 · 生活瞬间',
                        ),
                      );
                    }),
                    icon: const Icon(Icons.share_outlined),
                    label: const Text('分享图片'),
                  ),
                TextButton.icon(
                  onPressed: () => guarded(context, () async {
                    if (e.kind != MediaKind.audio &&
                        !await confirmDelete(context, e.title)) {
                      return;
                    }
                    await video?.pause();
                    await audio?.stop();
                    await app.deleteMedia(e);
                    if (context.mounted) Navigator.pop(context);
                  }),
                  icon: const Icon(Icons.delete_outline),
                  label: const Text('删除记录'),
                ),
              ],
            ),
          ],
        ],
      ),
    );
  }
}
