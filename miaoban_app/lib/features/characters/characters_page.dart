import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';
import 'package:go_router/go_router.dart';
import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';

import '../../app/app_controller.dart';
import '../../core/models.dart';
import '../../core/widgets.dart';
import '../../services/media/expression_service.dart';

class CharactersPage extends StatelessWidget {
  const CharactersPage({super.key});
  Future<void> _import(BuildContext context) async {
    final app = AppScope.of(context);
    final file = await ImagePicker().pickImage(source: ImageSource.gallery);
    if (file == null) return;
    final data = await file.readAsBytes();
    if (data.length > 20 * 1024 * 1024) throw StateError('请选择小于 20 MB 的素材');
    final codec = await ui.instantiateImageCodec(data);
    final frame = await codec.getNextFrame();
    if (frame.image.width > 4096 || frame.image.height > 4096) {
      frame.image.dispose();
      codec.dispose();
      throw StateError('素材边长请控制在 4096 像素以内');
    }
    final png = await frame.image.toByteData(format: ui.ImageByteFormat.png);
    frame.image.dispose();
    codec.dispose();
    final folder = Directory(
      p.join((await getApplicationDocumentsDirectory()).path, 'custom_ip'),
    );
    await folder.create(recursive: true);
    final id = 'custom_${DateTime.now().microsecondsSinceEpoch}';
    final path = p.join(folder.path, '$id${p.extension(file.path)}');
    final thumb = p.join(folder.path, '${id}_thumb.png');
    await File(path).writeAsBytes(data);
    await File(thumb).writeAsBytes(png!.buffer.asUint8List());
    await app.expressions.add(
      Expression(
        id: id,
        label: file.name,
        source: path,
        thumbnail: thumb,
        custom: true,
      ),
    );
    if (context.mounted) toast(context, '自定义素材已保存，可配置为默认表情');
  }

  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context);
    final service = app.expressions;
    return ListenableBuilder(
      listenable: service,
      builder: (c, _) => PageBody(
        children: [
          Text(
            '每一种心情，都有回应。',
            style: Theme.of(context).textTheme.headlineSmall
                ?.copyWith(fontWeight: FontWeight.w700),
          ),
          const SizedBox(height: 8),
          Text('${service.expressions.length} 个表情 · 原有喵伴 IP'),
          const SizedBox(height: 20),
          Center(child: ExpressionView(expression: service.current, size: 200)),
          const SizedBox(height: 12),
          Center(
            child: Text(
              service.current.label,
              style: Theme.of(context).textTheme.titleMedium,
            ),
          ),
          const SizedBox(height: 16),
          Wrap(
            alignment: WrapAlignment.center,
            spacing: 10,
            runSpacing: 8,
            children: [
              FilledButton.tonalIcon(
                onPressed: () => guarded(
                  context,
                  () => service.assign('idle', service.current.id),
                ),
                icon: const Icon(Icons.check),
                label: const Text('设为默认'),
              ),
              OutlinedButton.icon(
                onPressed: () => context.push('/display'),
                icon: const Icon(Icons.watch_outlined),
                label: const Text('模拟圆屏'),
              ),
              OutlinedButton.icon(
                onPressed: () => guarded(context, () => _import(context)),
                icon: const Icon(Icons.file_upload_outlined),
                label: const Text('导入 IP'),
              ),
            ],
          ),
          const SectionTitle('喵伴表情馆'),
          LayoutBuilder(
            builder: (c, box) => GridView.builder(
              shrinkWrap: true,
              physics: const NeverScrollableScrollPhysics(),
              gridDelegate: SliverGridDelegateWithFixedCrossAxisCount(
                crossAxisCount: box.maxWidth < 340 ? 3 : 4,
                mainAxisSpacing: 10,
                crossAxisSpacing: 10,
                childAspectRatio: .78,
              ),
              itemCount: service.expressions.length,
              itemBuilder: (c, i) {
                final e = service.expressions[i];
                return Semantics(
                  button: true,
                  label: '预览${e.label}',
                  child: InkWell(
                    onTap: () => service.preview(e.id),
                    borderRadius: BorderRadius.circular(18),
                    child: Container(
                      padding: const EdgeInsets.all(8),
                      decoration: BoxDecoration(
                        color: service.current.id == e.id
                            ? Theme.of(c).colorScheme.primaryContainer
                            : Theme.of(c).cardColor,
                        borderRadius: BorderRadius.circular(18),
                      ),
                      child: Column(
                        children: [
                          Expanded(
                            child: FittedBox(
                              child: ExpressionView(
                                expression: e,
                                size: 90,
                                animate: false,
                              ),
                            ),
                          ),
                          const SizedBox(height: 8),
                          Text(
                            e.label,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                          ),
                        ],
                      ),
                    ),
                  ),
                );
              },
            ),
          ),
          const SectionTitle('让表情跟随状态'),
          ...ExpressionService.states.entries.map(
            (state) => Card(
              child: Padding(
                padding: const EdgeInsets.symmetric(
                  horizontal: 16,
                  vertical: 8,
                ),
                child: Row(
                  children: [
                    Expanded(
                      child: Text(
                        state.value,
                        style: Theme.of(context).textTheme.titleSmall,
                      ),
                    ),
                    Expanded(
                      child: DropdownButton<String>(
                        value: service.mapping[state.key],
                        isExpanded: true,
                        underline: const SizedBox.shrink(),
                        items: service.expressions
                            .map(
                              (e) => DropdownMenuItem(
                                value: e.id,
                                child: Text(
                                  e.label,
                                  overflow: TextOverflow.ellipsis,
                                ),
                              ),
                            )
                            .toList(),
                        onChanged: (v) {
                          if (v != null) {
                            guarded(
                              context,
                              () => service.assign(state.key, v),
                            );
                          }
                        },
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
          const InfoCard(
            '支持手机可解码的静态图片与 GIF。圆屏预览模拟 240×240 显示；硬件动画格式将在固件阶段单独适配。',
          ),
        ],
      ),
    );
  }
}

class DisplayPage extends StatelessWidget {
  const DisplayPage({super.key});
  @override
  Widget build(BuildContext context) {
    final service = AppScope.of(context).expressions;
    return Scaffold(
      appBar: AppBar(title: const Text('模拟项链显示')),
      body: ListenableBuilder(
        listenable: service,
        builder: (c, _) => PageBody(
          children: [
            const SizedBox(height: 28),
            Center(
              child: ExpressionView(expression: service.current, size: 240),
            ),
            const SizedBox(height: 24),
            Center(
              child: Text(
                service.current.label,
                style: Theme.of(c).textTheme.titleLarge,
              ),
            ),
            const SizedBox(height: 8),
            Center(
              child: SelectableText('expression_id: ${service.current.id}'),
            ),
            const SizedBox(height: 20),
            const InfoCard(
              '240×240 逻辑像素圆形预览 · 手机模拟\n原素材均为 240×240 像素。实际物理显示尺寸随手机像素密度变化。',
            ),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: ExpressionService.states.entries
                  .map(
                    (e) => ActionChip(
                      label: Text(e.value),
                      onPressed: () => service.setState(e.key),
                    ),
                  )
                  .toList(),
            ),
          ],
        ),
      ),
    );
  }
}
