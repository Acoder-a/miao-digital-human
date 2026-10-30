import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'package:image_picker/image_picker.dart';

import '../../app/app_controller.dart';
import '../../core/models.dart';
import '../../core/widgets.dart';

class GalleryPage extends StatefulWidget {
  const GalleryPage({super.key});
  @override
  State<GalleryPage> createState() => _GalleryPageState();
}

class _GalleryPageState extends State<GalleryPage> {
  String filter = '全部';
  DateTime? day;
  bool importing = false;
  Future<void> import() async {
    final app = AppScope.of(context);
    setState(() => importing = true);
    try {
      final files = await ImagePicker().pickMultiImage(limit: 9);
      for (final f in files) {
        await app.media.importFile(f.path, MediaKind.photo, title: f.name);
      }
      await app.refresh();
      if (mounted && files.isNotEmpty) {
        toast(context, '已导入 ${files.length} 张照片');
      }
    } finally {
      // 后续文件导入失败时，已成功导入的内容仍然保留。
      await app.refresh();
      if (mounted) setState(() => importing = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context);
    final list = app.entries
        .where(
          (e) =>
              e.kind != MediaKind.audio &&
              (filter == '全部' ||
                  filter == '照片' && e.kind != MediaKind.video ||
                  filter == '视频' && e.kind == MediaKind.video ||
                  filter == '收藏' && e.favorite) &&
              (day == null || DateUtils.isSameDay(day, e.createdAt)),
        )
        .toList();
    return PageBody(
      children: [
        Text(
          '生活，值得被记住。',
          style: Theme.of(context).textTheme.headlineSmall
              ?.copyWith(fontWeight: FontWeight.w700),
        ),
        const SizedBox(height: 8),
        Text(
          '${app.entries.where((e) => e.kind != MediaKind.audio).length} 份影像 · 保存在这台手机',
        ),
        const SizedBox(height: 20),
        Wrap(
          spacing: 8,
          runSpacing: 8,
          children: [
            FilledButton.icon(
              onPressed: () => context.push('/camera'),
              icon: const Icon(Icons.add_a_photo_outlined),
              label: const Text('拍照'),
            ),
            FilledButton.tonalIcon(
              onPressed: () => context.push('/camera?mode=video'),
              icon: const Icon(Icons.videocam_outlined),
              label: const Text('录像'),
            ),
            OutlinedButton.icon(
              onPressed: importing ? null : () => guarded(context, import),
              icon: const Icon(Icons.file_download_outlined),
              label: Text(importing ? '正在导入' : '导入照片'),
            ),
          ],
        ),
        const SizedBox(height: 16),
        Card(
          color: const Color(0xffe7efea),
          child: ListTile(
            leading: const Icon(Icons.travel_explore),
            title: const Text('喵伴旅行'),
            subtitle: const Text('真实路线、住宿位置，和喵伴一起写旅行手账'),
            trailing: const Icon(Icons.arrow_forward),
            onTap: () => context.push('/travel'),
          ),
        ),
        Card(
          child: ListTile(
            leading: const Icon(Icons.call_outlined),
            title: const Text('语音陪伴'),
            subtitle: const Text('和喵伴打电话，也可以创建有独立记忆的陪伴人物'),
            trailing: const Icon(Icons.arrow_forward),
            onTap: () => context.push('/companion'),
          ),
        ),
        Card(
          child: ListTile(
            leading: const Icon(Icons.grid_view),
            title: const Text('九宫格工作室'),
            subtitle: const Text('挑选照片，拼出自己的日常'),
            trailing: const Icon(Icons.arrow_forward),
            onTap: () => context.push('/comic'),
          ),
        ),
        const SizedBox(height: 18),
        Wrap(
          spacing: 8,
          children: ['全部', '照片', '视频', '收藏']
              .map(
                (s) => ChoiceChip(
                  label: Text(s),
                  selected: filter == s,
                  onSelected: (_) => setState(() => filter = s),
                ),
              )
              .toList(),
        ),
        Row(
          children: [
            TextButton.icon(
              onPressed: () async {
                final d = await showDatePicker(
                  context: context,
                  firstDate: DateTime(2000),
                  lastDate: DateTime.now(),
                  initialDate: day ?? DateTime.now(),
                );
                if (d != null) setState(() => day = d);
              },
              icon: const Icon(Icons.calendar_today, size: 16),
              label: Text(day == null ? '按日期筛选' : dateLabel(day!)),
            ),
            if (day != null)
              IconButton(
                tooltip: '清除日期',
                onPressed: () => setState(() => day = null),
                icon: const Icon(Icons.close, size: 18),
              ),
          ],
        ),
        if (list.isEmpty)
          const EmptyState(
            title: '这里还没有影像',
            subtitle: '用镜头捕捉当下，或导入相册中的照片。',
            icon: Icons.photo_library_outlined,
          ),
        ...list.map(MediaTile.new),
      ],
    );
  }
}
