import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';

import '../../app/app_controller.dart';
import '../../core/models.dart';
import '../../core/widgets.dart';
import '../../services/api/backend_service.dart';

class JobCenterPage extends StatefulWidget {
  const JobCenterPage({super.key});
  @override
  State<JobCenterPage> createState() => _JobCenterPageState();
}

class _JobCenterPageState extends State<JobCenterPage> {
  final harnessInput = TextEditingController();
  final harnessSessionId =
      'task-center-${DateTime.now().microsecondsSinceEpoch}';
  bool harnessSending = false;
  String? harnessReply;
  bool? harnessAvailable;
  List<Map<String, dynamic>> jobs = [];
  List<Map<String, dynamic>> suggestions = [];
  Timer? timer;
  bool busy = false;
  String? error;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      refresh();
      probeHarness();
    });
    timer = Timer.periodic(const Duration(seconds: 3), (_) => refresh());
  }

  @override
  void dispose() {
    timer?.cancel();
    harnessInput.dispose();
    super.dispose();
  }

  Future<void> sendHarness() async {
    final text = harnessInput.text.trim();
    if (text.isEmpty || harnessSending) return;
    setState(() => harnessSending = true);
    try {
      final client = await AppScope.of(context).ensureAi();
      if (client == null) throw StateError('AI 服务暂不可用');
      final result = await client.sendHarnessEvent(harnessSessionId, text);
      if (!mounted) return;
      setState(() {
        harnessReply = '${result['message'] ?? '任务已提交'}';
        harnessInput.clear();
      });
      if ((result['result'] as Map?)?['job_id'] != null) await refresh();
    } catch (e) {
      if (mounted) toast(context, BackendService.explain(e));
    } finally {
      if (mounted) setState(() => harnessSending = false);
    }
  }

  Future<void> probeHarness() async {
    final client = await AppScope.of(context).ensureAi();
    if (client == null) return;
    try {
      await client.harnessCapabilities();
      if (mounted) setState(() => harnessAvailable = true);
    } catch (_) {
      if (mounted) setState(() => harnessAvailable = false);
    }
  }

  Future<void> refresh() async {
    if (!mounted || busy) return;
    final client = await AppScope.of(context).ensureAi();
    if (!mounted) return;
    if (client == null) {
      setState(() => error = 'AI 服务暂不可用，应用会自动恢复连接');
      return;
    }
    busy = true;
    try {
      final values = await Future.wait([client.jobs(), client.tasks()]);
      if (mounted) {
        setState(() {
          jobs = values[0];
          suggestions = values[1];
          error = null;
        });
      }
    } catch (e) {
      if (mounted) setState(() => error = BackendService.explain(e));
    } finally {
      busy = false;
    }
  }

  Future<void> confirm(Map<String, dynamic> suggestion) async {
    final client = AppScope.of(context).ai;
    if (client == null) return;
    final data = Map<String, dynamic>.from(suggestion['data'] as Map);
    final due = DateTime.tryParse('${data['due_at'] ?? ''}')?.toLocal();
    final app = AppScope.of(context);
    try {
      // 用户在此点击才算确认；Agent 仅能先提出待办建议。
      final warning = await app.saveTodo(
        Todo(
          title: '${data['title']}',
          note: '${data['note'] ?? ''}\n来源：${data['source_id'] ?? '手动提取'}',
          createdAt: DateTime.now(),
          dueAt: due,
          reminder: due != null && due.isAfter(DateTime.now()),
        ),
      );
      await client.confirmTask('${suggestion['id']}');
      if (mounted) toast(context, warning ?? '已确认并保存到本机待办');
      await refresh();
    } catch (e) {
      if (mounted) toast(context, '确认未完成：${BackendService.explain(e)}');
    }
  }

  Future<void> saveComic(String id) async {
    final app = AppScope.of(context);
    final existing = app.entries.where(
      (entry) => entry.category == 'ai_job:$id',
    );
    if (existing.isNotEmpty) {
      context.push('/media/${existing.first.id}');
      return;
    }
    final client = app.ai;
    if (client == null) return;
    try {
      final bytes = await client.jobFile(id);
      final temp = File(
        p.join((await getTemporaryDirectory()).path, '$id.jpg'),
      );
      await temp.writeAsBytes(bytes, flush: true);
      final saved = await app.media.importFile(
        temp.path,
        MediaKind.collage,
        title: 'AI 动漫九宫格 ${timeLabel(DateTime.now())}',
        category: 'ai_job:$id',
      );
      await temp.delete();
      await app.refresh();
      if (mounted) context.push('/media/${saved.id}');
    } catch (e) {
      if (mounted) toast(context, BackendService.explain(e));
    }
  }

  Future<void> resumeJob(Map job, {bool? approved}) async {
    final client = AppScope.of(context).ai;
    if (client == null) return;
    try {
      await client.resumeJob('${job['id']}', approved: approved);
      if (mounted) {
        toast(context, approved == false ? '已取消生成' : '已提交继续请求');
        await refresh();
      }
    } catch (error) {
      if (mounted) toast(context, BackendService.explain(error));
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('喵伴的小帮手'),
        actions: [
          IconButton(
            tooltip: '刷新',
            onPressed: refresh,
            icon: const Icon(Icons.refresh),
          ),
        ],
      ),
      body: PageBody(
        children: [
          Container(
            width: double.infinity,
            padding: const EdgeInsets.all(20),
            decoration: BoxDecoration(
              gradient: const LinearGradient(
                colors: [Color(0xffd9eff2), Color(0xfffff0dc)],
                begin: Alignment.topLeft,
                end: Alignment.bottomRight,
              ),
              borderRadius: BorderRadius.circular(24),
            ),
            child: Row(
              children: [
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        '有事就告诉喵伴',
                        style: Theme.of(context).textTheme.headlineSmall
                            ?.copyWith(fontWeight: FontWeight.w800),
                      ),
                      const SizedBox(height: 8),
                      const Text('找回忆、记待办、看进度，喵伴陪你一件件完成。'),
                    ],
                  ),
                ),
                const SizedBox(width: 12),
                ClipOval(
                  child: Image.asset(
                    'assets/emotes/smile.gif',
                    width: 76,
                    height: 76,
                    fit: BoxFit.cover,
                  ),
                ),
              ],
            ),
          ),
          const SectionTitle('和喵伴说说'),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text('想起什么就写下来，喵伴会帮你整理。待办保存前会请你确认。'),
                  if (harnessAvailable == false)
                    const Padding(
                      padding: EdgeInsets.only(top: 8),
                      child: Text('喵伴暂时无法回应，请稍后再试。'),
                    ),
                  const SizedBox(height: 12),
                  TextField(
                    controller: harnessInput,
                    maxLines: 2,
                    decoration: const InputDecoration(
                      hintText: '例如：明天早上提醒我交论文',
                      border: OutlineInputBorder(),
                    ),
                  ),
                  const SizedBox(height: 12),
                  FilledButton.icon(
                    onPressed: harnessSending || harnessAvailable == false
                        ? null
                        : sendHarness,
                    icon: const Icon(Icons.auto_awesome),
                    label: Text(harnessSending ? '喵伴正在想…' : '告诉喵伴'),
                  ),
                  if (harnessReply != null) ...[
                    const SizedBox(height: 8),
                    SelectableText(harnessReply!),
                  ],
                ],
              ),
            ),
          ),
          if (busy) const LinearProgressIndicator(),
          if (error != null) InfoCard(error!),
          const SectionTitle('最近帮你做的事'),
          if (jobs.isEmpty)
            const EmptyState(
              title: '还没有进行中的事',
              subtitle: '告诉喵伴你想做什么，进度会显示在这里。',
              icon: Icons.pets_outlined,
            ),
          for (final job in jobs)
            Card(
              child: ExpansionTile(
                leading: Icon(_icon('${job['state']}')),
                title: Text(_kind('${job['kind']}')),
                subtitle: Text(
                  '${_status('${job['state']}')} · ${job['progress'] ?? 0}%',
                ),
                children: [
                  if (job['state'] == 'running' || job['state'] == 'queued')
                    LinearProgressIndicator(
                      value: ((job['progress'] as num?)?.toDouble() ?? 0) / 100,
                    ),
                  if (job['error'] != null)
                    ListTile(title: Text('失败原因：${job['error']}')),
                  ...((job['steps'] as List?) ?? []).map((raw) {
                    final step = raw as Map;
                    final verification = step['verification'] as Map?;
                    final evidence = verification == null
                        ? ''
                        : _verification(verification);
                    return ListTile(
                      dense: true,
                      leading: Icon(_icon('${step['status']}'), size: 20),
                      title: Text(_action('${step['action']}')),
                      subtitle: Text(
                        [
                          _status('${step['status']}'),
                          if (evidence.isNotEmpty) evidence,
                          if (step['error'] != null) '${step['error']}',
                        ].join(' · '),
                      ),
                    );
                  }),
                  if (job['state'] == 'running' || job['state'] == 'queued')
                    TextButton.icon(
                      onPressed: () async {
                        try {
                          await AppScope.of(context).ai!
                              .cancelJob('${job['id']}');
                          await refresh();
                        } catch (e) {
                          if (context.mounted) {
                            toast(context, BackendService.explain(e));
                          }
                        }
                      },
                      icon: const Icon(Icons.cancel_outlined),
                      label: const Text('取消任务'),
                    ),
                  if (job['state'] == 'failed' || job['state'] == 'cancelled')
                    TextButton.icon(
                      onPressed: () async {
                        try {
                          await AppScope.of(context).ai!
                              .retryJob('${job['id']}');
                          await refresh();
                        } catch (e) {
                          if (context.mounted) {
                            toast(context, BackendService.explain(e));
                          }
                        }
                      },
                      icon: const Icon(Icons.refresh),
                      label: const Text('重试任务'),
                    ),
                  if (job['state'] == 'failed')
                    TextButton.icon(
                      onPressed: () => resumeJob(job),
                      icon: const Icon(Icons.play_arrow_outlined),
                      label: const Text('从断点继续'),
                    ),
                  if (job['state'] == 'waiting_confirmation') ...[
                    ListTile(
                      title: const Text('确认后才开始生成'),
                      subtitle: Text(
                        (job['interrupt'] as Map?)?['reason'] == 'travel_plan'
                            ? '将查询旅行地点与交通，可能产生外部调用费用。'
                            : (job['interrupt'] as Map?)?['reason'] ==
                                  'cloud_asr'
                            ? '将调用云端语音识别，可能产生转写费用。'
                            : '将处理 ${(job['interrupt'] as Map?)?['image_count'] ?? '多'} 张照片，可能产生模型调用费用。',
                      ),
                    ),
                    Wrap(
                      alignment: WrapAlignment.center,
                      spacing: 8,
                      children: [
                        TextButton(
                          onPressed: () => resumeJob(job, approved: false),
                          child: const Text('取消任务'),
                        ),
                        FilledButton(
                          onPressed: () => resumeJob(job, approved: true),
                          child: const Text('确认生成'),
                        ),
                      ],
                    ),
                  ],
                  if (job['state'] == 'succeeded' && job['kind'] == 'comic')
                    FutureBuilder(
                      future: AppScope.of(context).ai!.jobFile('${job['id']}'),
                      builder: (c, snapshot) => snapshot.hasError
                          ? const Padding(
                              padding: EdgeInsets.all(12),
                              child: Text('图片读取失败，请刷新后重试'),
                            )
                          : snapshot.hasData
                          ? Padding(
                              padding: const EdgeInsets.all(12),
                              child: Image.memory(snapshot.data!, height: 220),
                            )
                          : const Padding(
                              padding: EdgeInsets.all(12),
                              child: Text('正在载入生成图片…'),
                            ),
                    ),
                  if (job['state'] == 'succeeded' && job['kind'] == 'comic')
                    TextButton.icon(
                      onPressed: () => saveComic('${job['id']}'),
                      icon: const Icon(Icons.save_alt),
                      label: const Text('保存到生活影像库'),
                    ),
                  if (job['state'] == 'succeeded' && job['kind'] == 'memory')
                    Padding(
                      padding: const EdgeInsets.all(12),
                      child: SelectableText(
                        '${(job['result'] as Map?)?['answer'] ?? ''}\n来源：${(job['result'] as Map?)?['sources'] ?? []}',
                      ),
                    ),
                ],
              ),
            ),
          const SectionTitle('等你确认的待办'),
          for (final item in suggestions.where((s) => s['confirmed'] == 0))
            Card(
              child: ListTile(
                title: Text('${(item['data'] as Map)['title']}'),
                subtitle: Text(
                  '喵伴整理 · ${((item['data'] as Map)['due_at']) ?? '未设截止时间'}',
                ),
                trailing: FilledButton(
                  onPressed: () => confirm(item),
                  child: const Text('确认'),
                ),
              ),
            ),
        ],
      ),
    );
  }

  static String _kind(String value) =>
      {
        'comic': '动漫九宫格',
        'report': '录音报告',
        'report_text': '文字报告',
        'extract': '待办提取',
        'memory': '记忆问答',
      }[value] ??
      value;
  static String _action(String value) =>
      {
        'inspect_image': '检查照片',
        'edit': '生成画面',
        'collage': '合成漫画',
        'transcribe': '转写原文',
        'report': '整理报告',
        'extract': '提取待办',
        'search': '检索记忆',
        'event': '切换表情',
      }[value] ??
      value;
  static String _verification(Map evidence) {
    switch ('${evidence['check']}') {
      case 'image_file':
      case 'source_image':
        return '已核验图片 ${evidence['width']}×${evidence['height']}';
      case 'transcript':
        return '已核验原文 ${evidence['characters']} 字';
      case 'source_bound_report':
        return '报告已关联原文 ${evidence['transcript_characters']} 字';
      case 'pending_user_confirmation':
        return '${evidence['suggestions']} 项待办等待确认';
      case 'sourced_memory':
        return '找到 ${evidence['sources']} 条来源';
      case 'expression_event':
        return '表情事件已生成';
    }
    return '';
  }

  static String _status(String value) =>
      {
        'queued': '等待处理',
        'running': '正在处理',
        'waiting_confirmation': '待确认',
        'succeeded': '已完成',
        'failed': '失败',
        'cancelled': '已取消',
      }[value] ??
      value;
  static IconData _icon(String value) =>
      {
        'succeeded': Icons.check_circle_outline,
        'failed': Icons.error_outline,
        'running': Icons.sync,
        'cancelled': Icons.cancel_outlined,
      }[value] ??
      Icons.schedule;
}
