import 'dart:async';

import 'package:flutter/material.dart';

import '../../app/app_controller.dart';
import '../../core/models.dart';
import '../../core/widgets.dart';
import '../../services/api/backend_service.dart';
import '../tasks/tasks_page.dart';

class MemoriesPage extends StatefulWidget {
  const MemoriesPage({super.key});
  @override
  State<MemoriesPage> createState() => _MemoriesPageState();
}

class _MemoriesPageState extends State<MemoriesPage> {
  final search = TextEditingController();
  final aiQuestion = TextEditingController();
  Timer? debounce;
  DateTime? day;
  List<MediaEntry> media = [];
  List<Todo> todos = [];
  bool loading = true;
  int generation = 0;
  String? error;
  String? aiAnswer;
  String? aiError;
  bool asking = false;
  List<Map<String, dynamic>> sources = [];

  Future<void> askAi() async {
    final question = aiQuestion.text.trim();
    if (question.isEmpty) return;
    final app = AppScope.of(context);
    final client = await app.ensureAi();
    if (!mounted) return;
    if (client == null) {
      setState(() => aiError = 'AI 服务暂不可用，应用会自动恢复连接');
      return;
    }
    setState(() {
      asking = true;
      aiError = null;
      aiAnswer = null;
      sources = [];
    });
    app.expressions.setState('thinking');
    try {
      final task = await client.searchMemory(question);
      final id = '${task['id']}';
      for (var i = 0; i < 90 && mounted; i++) {
        final job = await client.job(id);
        if (job['state'] == 'failed') throw StateError('${job['error']}');
        if (job['state'] == 'succeeded') {
          final result = Map<String, dynamic>.from(job['result'] as Map);
          final history = app.prefs.getStringList('memory_questions') ?? [];
          await app.prefs.setStringList(
            'memory_questions',
            [
              question,
              ...history.where((q) => q != question),
            ].take(10).toList(),
          );
          if (mounted) {
            setState(() {
              aiAnswer = '${result['answer']}';
              sources = ((result['sources'] as List?) ?? [])
                  .map((s) => Map<String, dynamic>.from(s as Map))
                  .toList();
            });
          }
          app.expressions.setState('saved', temporary: true);
          return;
        }
        await Future<void>.delayed(const Duration(seconds: 2));
      }
      if (mounted) throw StateError('查询仍在进行，可到任务中心查看');
    } catch (e) {
      app.expressions.setState('error', temporary: true);
      if (mounted) setState(() => aiError = BackendService.explain(e));
    } finally {
      if (mounted) setState(() => asking = false);
    }
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    refresh();
  }

  Future<void> refresh() async {
    final n = ++generation;
    final app = AppScope.of(context);
    try {
      final found = await app.db.media(query: search.text.trim());
      final tasks = await app.db.todos(query: search.text.trim());
      if (mounted && n == generation) {
        setState(() {
          media = found;
          todos = tasks;
          loading = false;
          error = null;
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          error = e.toString();
          loading = false;
        });
      }
    }
  }

  @override
  void dispose() {
    debounce?.cancel();
    search.dispose();
    aiQuestion.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final entries = media
        .where((m) => day == null || DateUtils.isSameDay(day, m.createdAt))
        .toList();
    final tasks = todos
        .where(
          (t) =>
              day == null || DateUtils.isSameDay(day, t.dueAt ?? t.createdAt),
        )
        .toList();
    return PageBody(
      children: [
        Text(
          '那些瞬间，都在这里。',
          style: Theme.of(context).textTheme.headlineSmall
              ?.copyWith(fontWeight: FontWeight.w700),
        ),
        const SizedBox(height: 16),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('问问喵伴', style: Theme.of(context).textTheme.titleLarge),
                const SizedBox(height: 6),
                const Text('只根据已上传到私有后端的真实记录回答，并列出来源。'),
                const SizedBox(height: 12),
                TextField(
                  controller: aiQuestion,
                  maxLines: 2,
                  decoration: const InputDecoration(hintText: '例如：上次会议讨论了什么？'),
                ),
                const SizedBox(height: 8),
                FilledButton.icon(
                  onPressed: asking ? null : askAi,
                  icon: const Icon(Icons.auto_awesome),
                  label: const Text('查询 AI 记忆'),
                ),
                if (asking) const LinearProgressIndicator(),
                if (aiError != null) InfoCard(aiError!),
                if (aiAnswer != null) SelectableText(aiAnswer!),
                for (final source in sources)
                  ListTile(
                    leading: const Icon(Icons.link),
                    title: Text('${source['content']}'),
                    subtitle: Text(
                      '来源 ${source['source_id']} · ${source['category']}',
                    ),
                    onTap: source['category'] == 'photo'
                        ? () async {
                            try {
                              final bytes = await AppScope.of(context).ai!
                                  .mediaFile('${source['source_id']}');
                              if (context.mounted) {
                                showDialog<void>(
                                  context: context,
                                  builder: (c) => Dialog(
                                    child: InteractiveViewer(
                                      child: Image.memory(bytes),
                                    ),
                                  ),
                                );
                              }
                            } catch (e) {
                              if (context.mounted) {
                                toast(context, BackendService.explain(e));
                              }
                            }
                          }
                        : null,
                  ),
                if ((AppScope.of(context).prefs
                            .getStringList('memory_questions') ??
                        [])
                    .isNotEmpty) ...[
                  const SizedBox(height: 8),
                  const Text('最近搜索'),
                  ...AppScope.of(context).prefs
                      .getStringList('memory_questions')!
                      .take(3)
                      .map(
                        (q) => ActionChip(
                          label: Text(q),
                          onPressed: () {
                            aiQuestion.text = q;
                            askAi();
                          },
                        ),
                      ),
                ],
              ],
            ),
          ),
        ),
        const SizedBox(height: 12),
        TextField(
          controller: search,
          decoration: InputDecoration(
            hintText: '搜索名称、录音模式或任务备注',
            prefixIcon: const Icon(Icons.search),
            suffixIcon: IconButton(
              tooltip: '清空搜索',
              onPressed: () {
                search.clear();
                refresh();
              },
              icon: const Icon(Icons.close),
            ),
          ),
          onChanged: (_) {
            debounce?.cancel();
            debounce = Timer(const Duration(milliseconds: 250), refresh);
          },
        ),
        const SizedBox(height: 10),
        Row(
          children: [
            TextButton.icon(
              onPressed: () async {
                final date = await showDatePicker(
                  context: context,
                  firstDate: DateTime(2000),
                  lastDate: DateTime(2100),
                  initialDate: day ?? DateTime.now(),
                );
                if (date != null) setState(() => day = date);
              },
              icon: const Icon(Icons.calendar_month),
              label: Text(day == null ? '所有日期' : dateLabel(day!)),
            ),
            if (day != null)
              IconButton(
                tooltip: '清除日期',
                onPressed: () => setState(() => day = null),
                icon: const Icon(Icons.close),
              ),
          ],
        ),
        if (loading) const LinearProgressIndicator(),
        if (error != null) InfoCard(error!),
        if (!loading && entries.isEmpty && tasks.isEmpty)
          const EmptyState(
            title: '暂时没有找到',
            subtitle: '试试文件名称、任务标题或其他日期。',
            icon: Icons.manage_search,
          ),
        if (entries.isNotEmpty) SectionTitle('生活时间轴 · ${entries.length}'),
        for (var i = 0; i < entries.length; i++) ...[
          if (i == 0 ||
              !DateUtils.isSameDay(
                entries[i - 1].createdAt,
                entries[i].createdAt,
              ))
            Padding(
              padding: const EdgeInsets.only(top: 16, bottom: 8),
              child: Text(
                dateLabel(entries[i].createdAt),
                style: Theme.of(context).textTheme.labelLarge,
              ),
            ),
          MediaTile(entries[i]),
        ],
        if (tasks.isNotEmpty) SectionTitle('任务记忆 · ${tasks.length}'),
        ...tasks.map(
          (t) => Card(
            child: ListTile(
              leading: Icon(
                t.done ? Icons.check_circle : Icons.radio_button_unchecked,
              ),
              title: Text(t.title),
              subtitle: Text(t.dueAt == null ? '无截止时间' : timeLabel(t.dueAt!)),
              onTap: () => editTodo(context, t),
            ),
          ),
        ),
      ],
    );
  }
}
