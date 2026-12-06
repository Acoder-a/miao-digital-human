import 'dart:io';

import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'package:image_picker/image_picker.dart';
import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';

import '../../app/app_controller.dart';
import '../../core/models.dart';
import '../../core/widgets.dart';
import '../../services/api/backend_service.dart';
import 'shape_editor.dart';

class ComicPage extends StatefulWidget {
  const ComicPage({super.key});
  @override
  State<ComicPage> createState() => _ComicPageState();
}

class _ComicPageState extends State<ComicPage> {
  final List<String> paths = [];
  String style = '清新日漫';
  String layout = 'auto';
  List<Offset> customAnchors = [];
  final Map<String, String> captionsByPath = {};
  bool captionsReady = false;
  int captionRevision = 0;
  bool busy = false;
  String stage = '';
  String? aiJobId;
  int progress = 0;
  final Map<String, String> uploadedPhotoIds = {};

  Future<void> pick() async {
    if (paths.length >= 9) {
      toast(context, '最多选择 9 张照片');
      return;
    }
    final remaining = 9 - paths.length;
    final picker = ImagePicker();
    final List<XFile> picked;
    if (remaining == 1) {
      final file = await picker.pickImage(
        source: ImageSource.gallery,
        maxWidth: 2400,
        maxHeight: 2400,
      );
      picked = file == null ? [] : [file];
    } else {
      picked = await picker.pickMultiImage(
        limit: remaining,
        maxWidth: 2400,
        maxHeight: 2400,
      );
    }
    if (mounted) {
      setState(() {
        for (final file in picked) {
          if (paths.length >= 9) break;
          if (!paths.contains(file.path)) paths.add(file.path);
        }
        captionsReady = false;
      });
    }
  }

  Future<void> library() async {
    final entries = AppScope.of(context).entries
        .where(
          (e) =>
              e.kind == MediaKind.photo &&
              !(e.category?.startsWith('ai_job:') ?? false),
        )
        .toList();
    final selected = <String>{};
    final result = await showDialog<List<String>>(
      context: context,
      builder: (c) => StatefulBuilder(
        builder: (c, set) => AlertDialog(
          title: const Text('选择不同场景的原始照片'),
          content: SizedBox(
            width: 360,
            height: 340,
            child: entries.isEmpty
                ? const Center(child: Text('影像库里还没有原始照片'))
                : ListView(
                    children: entries
                        .map(
                          (e) => CheckboxListTile(
                            value: selected.contains(e.path),
                            title: Text(e.title),
                            onChanged: (v) {
                              set(() {
                                if (v == true &&
                                    paths.length + selected.length < 9) {
                                  if (!paths.contains(e.path)) {
                                    selected.add(e.path);
                                  }
                                } else {
                                  selected.remove(e.path);
                                }
                              });
                            },
                          ),
                        )
                        .toList(),
                  ),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(c),
              child: const Text('取消'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(c, selected.toList()),
              child: const Text('添加'),
            ),
          ],
        ),
      ),
    );
    if (result != null) {
      setState(() {
        paths.addAll(result.where((path) => !paths.contains(path)));
        captionsReady = false;
      });
    }
  }

  Future<void> generate() async {
    final app = AppScope.of(context);
    setState(() {
      busy = true;
      stage = '正在裁剪、排版与保存…';
    });
    app.expressions.setState('thinking');
    try {
      final entry = await app.media.collage(List.of(paths));
      await app.refresh();
      app.expressions.setState('saved', temporary: true);
      if (mounted) {
        setState(() => stage = '已保存到生活影像库');
        await context.push('/media/${entry.id}');
      }
    } catch (e) {
      app.expressions.setState('error', temporary: true);
      if (mounted) toast(context, '拼图失败：$e');
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> generateAi() async {
    if (!captionsReady) {
      if (!await suggestCaptions()) return;
      if (!mounted || !captionsReady) return;
    }
    final app = AppScope.of(context);
    setState(() {
      busy = true;
      aiJobId = null;
      progress = 0;
      stage = '准备上传 ${paths.length} 张照片…';
    });
    app.expressions.setState('thinking');
    try {
      final service = app.ai ?? await app.ensureAi(force: true);
      if (service == null) {
        throw StateError('AI 服务暂不可用，请检查网络后重试');
      }
      final ids = await prepareUploads(service);
      final task = await service.createComic(
        ids,
        style,
        paths.map((path) => (captionsByPath[path] ?? '').trim()).toList(),
        layout,
        layout == 'custom'
            ? comicAnchorsToJson(
                customAnchors.length == paths.length
                    ? customAnchors
                    : comicDefaultAnchors(paths.length),
              )
            : null,
      );
      final id = '${task['id']}';
      aiJobId = id;
      while (mounted) {
        final job = await service.job(id);
        if (!mounted) return;
        if (job['state'] == 'waiting_confirmation') {
          final preview = job['interrupt'];
          final count = preview is Map ? preview['image_count'] : null;
          setState(() => stage = '等待确认生成照片');
          final approval = await showDialog<bool>(
            context: context,
            builder: (context) => AlertDialog(
              title: const Text('确认生成漫画？'),
              content: Text('将处理 ${count ?? ids.length} 张照片，可能产生模型调用费用。'),
              actions: [
                TextButton(
                  onPressed: () => Navigator.pop(context, false),
                  child: const Text('取消任务'),
                ),
                FilledButton(
                  onPressed: () => Navigator.pop(context, true),
                  child: const Text('确认生成'),
                ),
              ],
            ),
          );
          if (!mounted) return;
          if (approval == null) return;
          await service.resumeJob(id, approved: approval);
          if (!approval) return;
          await Future<void>.delayed(const Duration(seconds: 2));
          continue;
        }
        final current = (job['progress'] as num?)?.toInt() ?? 0;
        setState(() {
          progress = current;
          stage = 'AI 动漫化处理中 · $current%';
        });
        if (job['state'] == 'failed') {
          throw StateError('${job['error'] ?? '图像生成失败'}');
        }
        if (job['state'] == 'cancelled') throw StateError('任务已取消');
        if (job['state'] == 'succeeded') {
          final bytes = await service.jobFile(id);
          final temp = File(
            p.join((await getTemporaryDirectory()).path, '$id.jpg'),
          );
          await temp.writeAsBytes(bytes, flush: true);
          final entry = await app.media.importFile(
            temp.path,
            MediaKind.collage,
            title: 'AI 动漫故事 ${timeLabel(DateTime.now())}',
            category: 'ai_job:$id',
          );
          await temp.delete();
          await app.refresh();
          app.expressions.setState('saved', temporary: true);
          if (mounted) {
            setState(() => stage = '真实生成图片已保存到生活影像库');
            await context.push('/media/${entry.id}');
          }
          return;
        }
        await Future<void>.delayed(const Duration(seconds: 2));
      }
    } catch (e) {
      app.expressions.setState('error', temporary: true);
      if (mounted) toast(context, 'AI 生成未完成：${BackendService.explain(e)}');
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<List<String>> prepareUploads(BackendService service) async {
    final ids = <String>[];
    for (var i = 0; i < paths.length; i++) {
      final path = paths[i];
      var mediaId = uploadedPhotoIds[path];
      if (mediaId == null) {
        final upload = await service.uploadPhoto(path);
        mediaId = '${upload['id']}';
        uploadedPhotoIds[path] = mediaId;
      }
      ids.add(mediaId);
      if (mounted) setState(() => stage = '已准备 ${i + 1}/${paths.length} 张照片');
    }
    return ids;
  }

  Future<bool> suggestCaptions() async {
    if (paths.isEmpty) return false;
    final app = AppScope.of(context);
    setState(() {
      busy = true;
      stage = '正在接入 AI 服务…';
    });
    try {
      final service = app.ai ?? await app.ensureAi(force: true);
      if (service == null) {
        throw StateError('AI 服务暂不可用，请检查网络后重试');
      }
      final ids = await prepareUploads(service);
      if (mounted) setState(() => stage = '正在识别照片内容…');
      final response = await service.suggestComicCaptions(ids);
      final suggestions = (response['suggestions'] as List?) ?? [];
      if (suggestions.length != paths.length) {
        throw StateError('配文数量与照片不一致');
      }
      if (mounted) {
        setState(() {
          for (var i = 0; i < paths.length; i++) {
            final existing = captionsByPath[paths[i]]?.trim() ?? '';
            captionsByPath[paths[i]] = existing.isNotEmpty
                ? existing
                : '${(suggestions[i] as Map)['caption']}';
          }
          captionsReady = true;
          captionRevision++;
          stage = '已识别 ${paths.length} 张照片；可继续修改配文';
        });
      }
      return true;
    } catch (e) {
      if (mounted) toast(context, '识别配文失败：${BackendService.explain(e)}');
      return false;
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  void _removePhoto(int index) {
    setState(() {
      captionsByPath.remove(paths[index]);
      paths.removeAt(index);
      captionsReady = paths.every((p) => captionsByPath.containsKey(p));
    });
  }

  void _movePhoto(int index, int delta) {
    final target = index + delta;
    if (target < 0 || target >= paths.length) return;
    setState(() {
      final item = paths.removeAt(index);
      paths.insert(target, item);
    });
  }

  Widget _buildPhotoCard(int index) {
    final path = paths[index];
    final caption = captionsByPath[path] ?? '';
    return Container(
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(16),
        border: Border.all(
          color: Theme.of(context).colorScheme.outlineVariant,
          width: 1.5,
        ),
        boxShadow: [
          BoxShadow(
            color: Colors.black.withValues(alpha: 0.06),
            blurRadius: 6,
            offset: const Offset(0, 2),
          ),
        ],
      ),
      child: ClipRRect(
        borderRadius: BorderRadius.circular(16),
        child: Stack(
          fit: StackFit.expand,
          children: [
            GestureDetector(
              onTap: () => showDialog<void>(
                context: context,
                builder: (c) => Dialog(
                  child: InteractiveViewer(child: Image.file(File(path))),
                ),
              ),
              child: Image.file(
                File(path),
                fit: BoxFit.cover,
                errorBuilder: (_, e, s) => const Center(
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Icon(Icons.broken_image, size: 40, color: Colors.grey),
                      SizedBox(height: 4),
                      Text('无法加载图片', style: TextStyle(color: Colors.grey)),
                    ],
                  ),
                ),
              ),
            ),
            Positioned(
              top: 8,
              left: 8,
              child: CircleAvatar(
                radius: 14,
                backgroundColor: Colors.black.withValues(alpha: 0.7),
                child: Text(
                  '${index + 1}',
                  style: const TextStyle(
                    color: Colors.white,
                    fontSize: 13,
                    fontWeight: FontWeight.bold,
                  ),
                ),
              ),
            ),
            Positioned(
              top: 6,
              right: 6,
              child: Material(
                color: Colors.black.withValues(alpha: 0.6),
                borderRadius: BorderRadius.circular(20),
                child: InkWell(
                  borderRadius: BorderRadius.circular(20),
                  onTap: busy ? null : () => _removePhoto(index),
                  child: const Padding(
                    padding: EdgeInsets.all(5),
                    child: Icon(Icons.close, size: 16, color: Colors.white),
                  ),
                ),
              ),
            ),
            Positioned(
              bottom: 0,
              left: 0,
              right: 0,
              child: Container(
                color: Colors.black.withValues(alpha: 0.6),
                padding: const EdgeInsets.fromLTRB(4, 6, 4, 6),
                child: Row(
                  children: [
                    IconButton(
                      tooltip: '向前移动',
                      constraints: const BoxConstraints(
                        minWidth: 28,
                        minHeight: 32,
                      ),
                      padding: EdgeInsets.zero,
                      visualDensity: VisualDensity.compact,
                      onPressed: busy || index == 0
                          ? null
                          : () => _movePhoto(index, -1),
                      icon: const Icon(
                        Icons.chevron_left,
                        color: Colors.white,
                        size: 20,
                      ),
                    ),
                    Expanded(
                      child: TextFormField(
                        key: ValueKey('$path-$captionRevision'),
                        initialValue: caption,
                        maxLength: 12,
                        textAlign: TextAlign.center,
                        style: const TextStyle(
                          color: Colors.white,
                          fontSize: 13,
                          fontWeight: FontWeight.w500,
                        ),
                        decoration: InputDecoration(
                          hintText: '配文',
                          hintStyle: const TextStyle(color: Colors.white70),
                          filled: true,
                          fillColor: Colors.black.withValues(alpha: 0.35),
                          border: OutlineInputBorder(
                            borderRadius: BorderRadius.circular(20),
                            borderSide: BorderSide.none,
                          ),
                          contentPadding: const EdgeInsets.symmetric(
                            horizontal: 8,
                            vertical: 7,
                          ),
                          counterText: '',
                          suffixIcon: Padding(
                            padding: const EdgeInsets.only(right: 6, top: 8),
                            child: Text(
                              '${caption.length}/12',
                              style: const TextStyle(
                                color: Colors.white60,
                                fontSize: 9,
                              ),
                            ),
                          ),
                          suffixIconConstraints: const BoxConstraints(
                            minWidth: 24,
                            minHeight: 14,
                          ),
                        ),
                        onChanged: (value) {
                          captionsByPath[path] = value;
                          setState(
                            () => captionsReady = paths.every(
                              (p) => captionsByPath.containsKey(p),
                            ),
                          );
                        },
                      ),
                    ),
                    IconButton(
                      tooltip: '向后移动',
                      constraints: const BoxConstraints(
                        minWidth: 28,
                        minHeight: 32,
                      ),
                      padding: EdgeInsets.zero,
                      visualDensity: VisualDensity.compact,
                      onPressed: busy || index == paths.length - 1
                          ? null
                          : () => _movePhoto(index, 1),
                      icon: const Icon(
                        Icons.chevron_right,
                        color: Colors.white,
                        size: 20,
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildPhotoGrid() {
    final grid = GridView.builder(
      shrinkWrap: true,
      physics: const NeverScrollableScrollPhysics(),
      gridDelegate: SliverGridDelegateWithFixedCrossAxisCount(
        crossAxisCount: paths.length == 1
            ? 1
            : paths.length <= 4
            ? 2
            : 3,
        crossAxisSpacing: 10,
        mainAxisSpacing: 10,
        childAspectRatio: paths.length == 1 ? 1.0 : 1.0,
      ),
      itemCount: paths.length,
      itemBuilder: (c, i) => _buildPhotoCard(i),
    );
    if (paths.length == 1) {
      return Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 360),
          child: AspectRatio(aspectRatio: 1.0, child: _buildPhotoCard(0)),
        ),
      );
    }
    return grid;
  }

  Widget _buildStyleChips() => Wrap(
    spacing: 8,
    children: ['清新日漫', '治愈水彩', '复古漫画']
        .map(
          (s) => ChoiceChip(
            label: Text(s),
            selected: style == s,
            onSelected: busy ? null : (_) => setState(() => style = s),
          ),
        )
        .toList(),
  );

  Widget _buildLayoutChips() => Wrap(
    spacing: 8,
    runSpacing: 8,
    children:
        const [
              ('auto', '自动异形'),
              ('scrapbook', '自由拼片'),
              ('diagonal', '斜切拼片'),
              ('story', '主次分镜'),
              ('grid', '整齐画格'),
              ('circle', '圆形分镜'),
              ('custom', '自定形状'),
            ]
            .map(
              (option) => ChoiceChip(
                label: Text(option.$2),
                selected: layout == option.$1,
                onSelected: busy
                    ? null
                    : (_) => setState(() {
                        layout = option.$1;
                        if (layout == 'custom' &&
                            customAnchors.length != paths.length) {
                          customAnchors = comicDefaultAnchors(paths.length);
                        }
                      }),
              ),
            )
            .toList(),
  );

  @override
  Widget build(BuildContext context) {
    return PopScope(
      canPop: true,
      child: Scaffold(
        appBar: AppBar(title: const Text('动漫故事工作室')),
        body: PageBody(
          children: [
            Text(
              '几张照片，一页漫画。',
              style: Theme.of(context).textTheme.headlineSmall,
            ),
            const SizedBox(height: 16),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                OutlinedButton.icon(
                  onPressed: busy ? null : () => guarded(context, pick),
                  icon: const Icon(Icons.photo_library_outlined),
                  label: const Text('系统相册'),
                ),
                OutlinedButton.icon(
                  onPressed: busy ? null : library,
                  icon: const Icon(Icons.collections_outlined),
                  label: const Text('生活影像库'),
                ),
                Chip(
                  label: Text('${paths.length}/9 张'),
                  backgroundColor: Theme.of(context)
                      .colorScheme
                      .primaryContainer,
                ),
              ],
            ),
            if (paths.isNotEmpty) ...[
              const SectionTitle('已选照片与配文'),
              OutlinedButton.icon(
                onPressed: busy ? null : suggestCaptions,
                icon: const Icon(Icons.auto_fix_high),
                label: const Text('自动建议配文（可修改）'),
              ),
              const SizedBox(height: 12),
              _buildPhotoGrid(),
            ],
            const SectionTitle('动漫风格'),
            _buildStyleChips(),
            if (paths.length > 1) ...[
              const SectionTitle('拼片形状'),
              _buildLayoutChips(),
              if (layout == 'custom') ...[
                const SizedBox(height: 12),
                ComicShapeEditor(
                  anchors: customAnchors.length == paths.length
                      ? customAnchors
                      : comicDefaultAnchors(paths.length),
                  onChanged: (value) => setState(() => customAnchors = value),
                ),
              ],
            ] else if (paths.length == 1) ...[
              const SizedBox(height: 12),
              Text(
                '单张照片不拼接，直接生成一幅完整动漫图。',
                style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                  color: Theme.of(context).colorScheme.onSurfaceVariant,
                ),
              ),
            ],
            const SizedBox(height: 24),
            if (busy) ...[
              LinearProgressIndicator(
                value: aiJobId == null ? null : progress / 100,
              ),
              const SizedBox(height: 12),
              Text(stage),
              const SizedBox(height: 12),
            ],
            FilledButton.icon(
              onPressed: busy || paths.length < 2 ? null : generate,
              icon: const Icon(Icons.grid_on),
              label: const Text('生成本地整齐拼图'),
            ),
            const SizedBox(height: 10),
            FilledButton.tonalIcon(
              onPressed: busy || paths.isEmpty ? null : generateAi,
              icon: const Icon(Icons.auto_awesome),
              label: Text(
                paths.isEmpty
                    ? '先选照片'
                    : captionsReady
                    ? '生成一张 AI 动漫故事'
                    : '自动配文并生成 AI 动漫故事',
              ),
            ),
            if (aiJobId != null)
              TextButton(
                onPressed: () => context.push('/agent-jobs'),
                child: const Text('在任务中心查看完整步骤'),
              ),
          ],
        ),
      ),
    );
  }
}
