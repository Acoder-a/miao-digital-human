import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:go_router/go_router.dart';
import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';

import '../../app/app_controller.dart';
import '../../core/widgets.dart';
import '../../services/api/backend_service.dart';

class ReportsPage extends StatefulWidget {
  final String kind;
  const ReportsPage({super.key, required this.kind});
  @override
  State<ReportsPage> createState() => _ReportsPageState();
}

class _ReportsPageState extends State<ReportsPage> {
  final source = TextEditingController();
  List<Map<String, dynamic>> reports = [];
  bool busy = false;
  String? exportingId;
  String? notice;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => refresh());
  }

  @override
  void dispose() {
    source.dispose();
    super.dispose();
  }

  Future<void> refresh() async {
    final service = await AppScope.of(context).ensureAi();
    if (service == null) return;
    try {
      final values = await service.reports(widget.kind);
      if (mounted) setState(() => reports = values);
    } catch (e) {
      if (mounted) setState(() => notice = BackendService.explain(e));
    }
  }

  Future<void> generate() async {
    final text = source.text.trim();
    if (text.isEmpty) return;
    final app = AppScope.of(context);
    final service = await app.ensureAi();
    if (!mounted) return;
    if (service == null) {
      toast(context, 'AI 服务暂不可用，请稍后再试');
      return;
    }
    setState(() {
      busy = true;
      notice = '正在根据你提供的真实文字整理…';
    });
    app.expressions.setState('thinking');
    try {
      final started = await service.reportFromText(text, widget.kind);
      for (var i = 0; i < 90 && mounted; i++) {
        final job = await service.job('${started['id']}');
        if (job['state'] == 'succeeded') {
          await refresh();
          if (mounted) setState(() => notice = '已生成并保存。模型提取的待办仍需在任务中心由你确认。');
          app.expressions.setState('saved', temporary: true);
          return;
        }
        if (job['state'] == 'failed') throw StateError('${job['error']}');
        await Future<void>.delayed(const Duration(seconds: 2));
      }
      if (mounted) setState(() => notice = '仍在整理，请到「喵伴的小帮手」查看进度');
    } catch (e) {
      app.expressions.setState('error', temporary: true);
      if (mounted) setState(() => notice = BackendService.explain(e));
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> edit(Map<String, dynamic> report) async {
    final data = Map<String, dynamic>.from(report['data'] as Map);
    final title = TextEditingController(text: '${data['title'] ?? ''}');
    final summary = TextEditingController(text: '${data['summary'] ?? ''}');
    try {
      final save = await showDialog<bool>(
        context: context,
        builder: (c) => AlertDialog(
          title: const Text('核对并修订报告'),
          content: SizedBox(
            width: 420,
            child: SingleChildScrollView(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  TextField(
                    controller: title,
                    decoration: const InputDecoration(labelText: '标题'),
                  ),
                  const SizedBox(height: 12),
                  TextField(
                    controller: summary,
                    minLines: 5,
                    maxLines: 10,
                    decoration: const InputDecoration(labelText: '摘要'),
                  ),
                  const SizedBox(height: 12),
                  SelectableText('原始依据：\n${data['transcript'] ?? '未保存原文'}'),
                ],
              ),
            ),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(c, false),
              child: const Text('取消'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(c, true),
              child: const Text('保存修订'),
            ),
          ],
        ),
      );
      if (save == true && mounted) {
        await AppScope.of(context).ai!.editReport(
          '${report['id']}',
          title.text.trim(),
          summary.text.trim(),
        );
        await refresh();
      }
    } catch (e) {
      if (mounted) toast(context, BackendService.explain(e));
    } finally {
      title.dispose();
      summary.dispose();
    }
  }

  Future<void> downloadWord(Map<String, dynamic> report) async {
    final id = '${report['id']}';
    final data = Map<String, dynamic>.from(report['data'] as Map);
    final rawTitle =
        '${data['title'] ?? (widget.kind == 'medical' ? '就诊嘱托报告' : '会议报告')}';
    final cleanedTitle = rawTitle
        .replaceAll(RegExp(r'[\\/:*?"<>|]'), '')
        .trim();
    final safeTitle = cleanedTitle.length > 40
        ? cleanedTitle.substring(0, 40)
        : cleanedTitle;
    final filename =
        '${safeTitle.isEmpty ? '录音报告' : safeTitle}-${id.substring(0, id.length.clamp(0, 8))}.docx';
    setState(() => exportingId = id);
    try {
      final service = await AppScope.of(context).ensureAi(force: true);
      if (service == null) throw StateError('AI 服务暂不可用，请稍后再试');
      final bytes = await service.reportDocx(id);
      final root = Directory(
        p.join((await getApplicationDocumentsDirectory()).path, 'reports'),
      );
      await root.create(recursive: true);
      final file = File(p.join(root.path, filename));
      await file.writeAsBytes(bytes, flush: true);
      await const MethodChannel('cn.miaoban/device').invokeMethod(
        'exportDocument',
        {'path': file.path, 'filename': filename},
      );
      if (mounted) toast(context, 'Word 报告已保存到“下载/Miaoban”');
    } catch (e) {
      if (mounted) toast(context, BackendService.explain(e));
    } finally {
      if (mounted) setState(() => exportingId = null);
    }
  }

  @override
  Widget build(BuildContext context) {
    final medical = widget.kind == 'medical';
    return Scaffold(
      appBar: AppBar(
        title: Text(medical ? '就诊摘要' : '会议报告'),
        actions: [
          IconButton(
            tooltip: '任务中心',
            onPressed: () => context.push('/agent-jobs'),
            icon: const Icon(Icons.hub_outlined),
          ),
        ],
      ),
      body: PageBody(
        children: [
          Text(
            medical ? '叮嘱有原文，回顾更安心。' : '把讨论整理成有据可查的记录。',
            style: Theme.of(context).textTheme.headlineSmall,
          ),
          const SizedBox(height: 12),
          InfoCard(
            medical
                ? '可粘贴医生说明的真实文字供 Plus 整理，也可在声音档案上传录音进行本地转写。请逐项核对原文；这里不提供独立诊疗意见。'
                : '可粘贴真实会议文字供 Plus 整理，也可在声音档案上传录音进行本地转写。原文会随报告保存，待办由你确认后才进入本机提醒。',
          ),
          const SectionTitle('根据原文生成'),
          TextField(
            controller: source,
            minLines: 5,
            maxLines: 10,
            decoration: const InputDecoration(hintText: '在这里粘贴真实会议记录或医生说明…'),
          ),
          const SizedBox(height: 10),
          FilledButton.icon(
            onPressed: busy ? null : generate,
            icon: const Icon(Icons.auto_awesome),
            label: Text(busy ? '正在整理' : '开始整理录音'),
          ),
          if (busy) const LinearProgressIndicator(),
          if (notice != null) InfoCard(notice!),
          const SectionTitle('已保存报告'),
          if (reports.isEmpty)
            const EmptyState(
              title: '还没有报告',
              subtitle: '可以粘贴原文，或在声音档案上传录音后整理。',
              icon: Icons.description_outlined,
            ),
          for (final report in reports)
            Card(
              child: ListTile(
                leading: const Icon(Icons.description_outlined),
                title: Text('${(report['data'] as Map)['title'] ?? '未命名报告'}'),
                subtitle: Text(
                  '${(report['data'] as Map)['summary'] ?? ''}',
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                ),
                trailing: IconButton(
                  tooltip: '下载 Word 报告',
                  onPressed: exportingId == '${report['id']}'
                      ? null
                      : () => downloadWord(report),
                  icon: exportingId == '${report['id']}'
                      ? const SizedBox.square(
                          dimension: 22,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : const Icon(Icons.download_outlined),
                ),
                onTap: () => edit(report),
              ),
            ),
        ],
      ),
    );
  }
}
