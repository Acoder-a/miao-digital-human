import 'package:flutter/material.dart';

import '../../app/app_controller.dart';
import '../../services/api/backend_service.dart';

class ScheduledTasksPage extends StatefulWidget {
  const ScheduledTasksPage({super.key});

  @override
  State<ScheduledTasksPage> createState() => _ScheduledTasksPageState();
}

class _ScheduledTasksPageState extends State<ScheduledTasksPage> {
  List<Map<String, dynamic>> _tasks = const [];
  bool _loading = true;
  String? _error;

  static const _actionLabels = <String, String>{
    'video_digest_summary': '短视频日报整理',
    'todo_briefing': '待办事项早报',
    'harness_prompt': '自定义 Agent 指令',
  };

  static const _weekdayLabels = <int, String>{
    1: '一',
    2: '二',
    3: '三',
    4: '四',
    5: '五',
    6: '六',
    7: '日',
  };

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => _load());
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final app = AppScope.of(context);
      final backend = await app.ensureAi();
      if (backend == null) {
        throw StateError(app.aiUnavailableMessage);
      }
      final items = await backend.scheduledTasks();
      if (mounted) {
        setState(() {
          _tasks = items;
          _loading = false;
        });
      }
    } catch (error) {
      if (mounted) {
        setState(() {
          _error = error is StateError
              ? error.message.toString()
              : BackendService.explain(error);
          _loading = false;
        });
      }
    }
  }

  String _scheduleText(Map<String, dynamic> task) {
    final kind = '${task['schedule_kind'] ?? 'daily'}';
    final time = '${task['time_hhmm'] ?? '22:00'}';
    if (kind == 'daily') return '每天 $time';
    if (kind == 'weekly') {
      final days = ((task['weekdays'] as List?) ?? const [])
          .map((e) => _weekdayLabels[e] ?? '$e')
          .join('、');
      return '每周$days $time';
    }
    final runAt = '${task['run_at'] ?? ''}';
    return runAt.length >= 16 ? '单次 ${runAt.substring(0, 16).replaceAll('T', ' ')}' : '单次定时';
  }

  Future<void> _toggleEnabled(Map<String, dynamic> task, bool enabled) async {
    try {
      final backend = await AppScope.of(context).ensureAi();
      if (backend == null) return;
      await backend.updateScheduledTask('${task['id']}', {'enabled': enabled});
      await _load();
    } catch (error) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(BackendService.explain(error))),
      );
    }
  }

  Future<void> _runNow(Map<String, dynamic> task) async {
    try {
      final backend = await AppScope.of(context).ensureAi();
      if (backend == null) return;
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('正在执行「${task['name']}」…')),
      );
      final res = await backend.runScheduledTaskNow('${task['id']}');
      await _load();
      if (!mounted) return;
      final exec = res['execution'] as Map?;
      final summary = '${exec?['summary'] ?? '已完成执行'}';
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(summary)),
      );
    } catch (error) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(BackendService.explain(error))),
      );
    }
  }

  Future<void> _deleteTask(Map<String, dynamic> task) async {
    try {
      final backend = await AppScope.of(context).ensureAi();
      if (backend == null) return;
      await backend.deleteScheduledTask('${task['id']}');
      await _load();
    } catch (error) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(BackendService.explain(error))),
      );
    }
  }

  Future<void> _showExecutions(Map<String, dynamic> task) async {
    try {
      final backend = await AppScope.of(context).ensureAi();
      if (backend == null) return;
      final items = await backend.scheduledTaskExecutions('${task['id']}');
      if (!mounted) return;
      await showModalBottomSheet<void>(
        context: context,
        showDragHandle: true,
        isScrollControlled: true,
        builder: (ctx) => SafeArea(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(16, 0, 16, 20),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  '${task['name']} · 执行记录',
                  style: Theme.of(ctx).textTheme.titleMedium?.copyWith(
                    fontWeight: FontWeight.w700,
                  ),
                ),
                const SizedBox(height: 12),
                if (items.isEmpty)
                  const Padding(
                    padding: EdgeInsets.symmetric(vertical: 24),
                    child: Center(child: Text('暂无执行记录，可以点“立即执行”先试一次')),
                  )
                else
                  ConstrainedBox(
                    constraints: const BoxConstraints(maxHeight: 360),
                    child: ListView.separated(
                      shrinkWrap: true,
                      itemCount: items.length,
                      separatorBuilder: (_, _) => const Divider(height: 16),
                      itemBuilder: (_, i) {
                        final item = items[i];
                        final ok = item['status'] == 'succeeded';
                        final finished = '${item['finished_at'] ?? ''}';
                        final timeLabel = finished.length >= 16
                            ? finished.substring(0, 16).replaceAll('T', ' ')
                            : finished;
                        return Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Row(
                              children: [
                                Icon(
                                  ok
                                      ? Icons.check_circle_rounded
                                      : Icons.error_rounded,
                                  size: 16,
                                  color: ok ? Colors.green : Colors.red,
                                ),
                                const SizedBox(width: 6),
                                Text(
                                  ok ? '执行成功' : '执行失败',
                                  style: const TextStyle(
                                    fontWeight: FontWeight.w600,
                                  ),
                                ),
                                const Spacer(),
                                Text(
                                  timeLabel,
                                  style: Theme.of(ctx).textTheme.bodySmall,
                                ),
                              ],
                            ),
                            const SizedBox(height: 4),
                            Text('${item['summary'] ?? ''}'),
                          ],
                        );
                      },
                    ),
                  ),
              ],
            ),
          ),
        ),
      );
    } catch (error) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(BackendService.explain(error))),
      );
    }
  }

  Future<void> _openEditor([Map<String, dynamic>? existing]) async {
    final nameCtrl = TextEditingController(
      text: existing != null ? '${existing['name'] ?? ''}' : '每晚短视频日报',
    );
    final promptCtrl = TextEditingController(
      text: existing != null ? '${existing['prompt'] ?? ''}' : '',
    );
    var actionKind = existing != null
        ? '${existing['action_kind'] ?? 'video_digest_summary'}'
        : 'video_digest_summary';
    var scheduleKind = existing != null
        ? '${existing['schedule_kind'] ?? 'daily'}'
        : 'daily';
    final initialParts =
        (existing != null ? '${existing['time_hhmm'] ?? '22:00'}' : '22:00')
            .split(':');
    var selectedTime = TimeOfDay(
      hour: int.tryParse(initialParts.first) ?? 22,
      minute: initialParts.length > 1 ? int.tryParse(initialParts[1]) ?? 0 : 0,
    );
    var selectedDays = existing != null
        ? ((existing['weekdays'] as List?) ?? const [])
              .map((e) => int.tryParse('$e') ?? 1)
              .toSet()
        : <int>{1, 3, 5};
    var selectedDate = DateTime.now().add(const Duration(days: 1));
    if (existing != null && existing['run_at'] is String) {
      final parsed = DateTime.tryParse(existing['run_at'] as String);
      if (parsed != null) selectedDate = parsed;
    }

    final saved = await showModalBottomSheet<bool>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setSheetState) {
          final hhmm =
              '${selectedTime.hour.toString().padLeft(2, '0')}:${selectedTime.minute.toString().padLeft(2, '0')}';
          return Padding(
            padding: EdgeInsets.fromLTRB(
              18,
              0,
              18,
              MediaQuery.of(ctx).viewInsets.bottom + 20,
            ),
            child: SingleChildScrollView(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(
                    existing == null ? '新建自主定时 Agent' : '编辑定时任务',
                    style: Theme.of(ctx).textTheme.titleMedium?.copyWith(
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                  const SizedBox(height: 14),
                  TextField(
                    controller: nameCtrl,
                    decoration: const InputDecoration(
                      labelText: '任务名称',
                      border: OutlineInputBorder(),
                    ),
                  ),
                  const SizedBox(height: 12),
                  DropdownButtonFormField<String>(
                    initialValue: actionKind,
                    decoration: const InputDecoration(
                      labelText: '执行内容',
                      border: OutlineInputBorder(),
                    ),
                    items: _actionLabels.entries
                        .map(
                          (e) => DropdownMenuItem(
                            value: e.key,
                            child: Text(e.value),
                          ),
                        )
                        .toList(),
                    onChanged: (v) {
                      if (v != null) setSheetState(() => actionKind = v);
                    },
                  ),
                  if (actionKind == 'harness_prompt') ...[
                    const SizedBox(height: 12),
                    TextField(
                      controller: promptCtrl,
                      maxLines: 3,
                      decoration: const InputDecoration(
                        labelText: '发送给 Agent 的指令',
                        hintText: '例如：汇总最近记忆里关于毕设的重点',
                        border: OutlineInputBorder(),
                      ),
                    ),
                  ],
                  const SizedBox(height: 14),
                  SegmentedButton<String>(
                    segments: const [
                      ButtonSegment(value: 'daily', label: Text('每天')),
                      ButtonSegment(value: 'weekly', label: Text('每周')),
                      ButtonSegment(value: 'once', label: Text('单次')),
                    ],
                    selected: {scheduleKind},
                    onSelectionChanged: (s) =>
                        setSheetState(() => scheduleKind = s.first),
                  ),
                  const SizedBox(height: 12),
                  ListTile(
                    contentPadding: EdgeInsets.zero,
                    leading: const Icon(Icons.access_time_rounded),
                    title: const Text('执行时间'),
                    trailing: FilledButton.tonal(
                      onPressed: () async {
                        final picked = await showTimePicker(
                          context: ctx,
                          initialTime: selectedTime,
                        );
                        if (picked != null) {
                          setSheetState(() => selectedTime = picked);
                        }
                      },
                      child: Text(hhmm),
                    ),
                  ),
                  if (scheduleKind == 'weekly') ...[
                    const SizedBox(height: 6),
                    Wrap(
                      spacing: 8,
                      children: _weekdayLabels.entries.map((entry) {
                        final active = selectedDays.contains(entry.key);
                        return FilterChip(
                          label: Text('周${entry.value}'),
                          selected: active,
                          onSelected: (v) => setSheetState(() {
                            if (v) {
                              selectedDays.add(entry.key);
                            } else if (selectedDays.length > 1) {
                              selectedDays.remove(entry.key);
                            }
                          }),
                        );
                      }).toList(),
                    ),
                  ],
                  if (scheduleKind == 'once') ...[
                    ListTile(
                      contentPadding: EdgeInsets.zero,
                      leading: const Icon(Icons.calendar_today_rounded),
                      title: const Text('执行日期'),
                      trailing: FilledButton.tonal(
                        onPressed: () async {
                          final picked = await showDatePicker(
                            context: ctx,
                            initialDate: selectedDate,
                            firstDate: DateTime.now(),
                            lastDate: DateTime.now().add(
                              const Duration(days: 365),
                            ),
                          );
                          if (picked != null) {
                            setSheetState(() => selectedDate = picked);
                          }
                        },
                        child: Text(
                          '${selectedDate.year}-${selectedDate.month.toString().padLeft(2, '0')}-${selectedDate.day.toString().padLeft(2, '0')}',
                        ),
                      ),
                    ),
                  ],
                  const SizedBox(height: 16),
                  FilledButton(
                    onPressed: () async {
                      final backend = await AppScope.of(context).ensureAi();
                      if (backend == null) return;
                      String? runAt;
                      if (scheduleKind == 'once') {
                        final dt = DateTime(
                          selectedDate.year,
                          selectedDate.month,
                          selectedDate.day,
                          selectedTime.hour,
                          selectedTime.minute,
                        );
                        runAt = dt.toIso8601String();
                      }
                      final payload = <String, dynamic>{
                        'name': nameCtrl.text.trim(),
                        'action_kind': actionKind,
                        'prompt': promptCtrl.text.trim(),
                        'schedule_kind': scheduleKind,
                        'time_hhmm': hhmm,
                        'weekdays': selectedDays.toList()..sort(),
                        'run_at': runAt,
                        'enabled': true,
                      };
                      try {
                        if (existing == null) {
                          await backend.createScheduledTask(payload);
                        } else {
                          await backend.updateScheduledTask(
                            '${existing['id']}',
                            payload,
                          );
                        }
                        if (ctx.mounted) Navigator.pop(ctx, true);
                      } catch (error) {
                        if (ctx.mounted) {
                          ScaffoldMessenger.of(ctx).showSnackBar(
                            SnackBar(
                              content: Text(BackendService.explain(error)),
                            ),
                          );
                        }
                      }
                    },
                    child: const Text('保存定时计划'),
                  ),
                ],
              ),
            ),
          );
        },
      ),
    );
    nameCtrl.dispose();
    promptCtrl.dispose();
    if (saved == true) await _load();
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    return Scaffold(
      appBar: AppBar(
        title: const Text('已安排 · 自主定时 Agent'),
        actions: [
          IconButton(
            tooltip: '刷新',
            icon: const Icon(Icons.refresh_rounded),
            onPressed: _load,
          ),
        ],
      ),
      floatingActionButton: FloatingActionButton.extended(
        onPressed: () => _openEditor(),
        icon: const Icon(Icons.add_alarm_rounded),
        label: const Text('新建定时'),
      ),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : _error != null
          ? Center(
              child: Padding(
                padding: const EdgeInsets.all(24),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Text(_error!, textAlign: TextAlign.center),
                    const SizedBox(height: 12),
                    FilledButton(onPressed: _load, child: const Text('重试')),
                  ],
                ),
              ),
            )
          : _tasks.isEmpty
          ? Center(
              child: Padding(
                padding: const EdgeInsets.all(32),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Icon(
                      Icons.schedule_rounded,
                      size: 56,
                      color: colors.primary.withValues(alpha: 0.55),
                    ),
                    const SizedBox(height: 12),
                    Text(
                      '还没有定时 Agent 任务',
                      style: theme.textTheme.titleMedium?.copyWith(
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                    const SizedBox(height: 6),
                    Text(
                      '可以自由设置每天/每周/单次时间，让喵伴或大肥鱼定时自动整理视频、汇总待办或执行自定义指令。',
                      textAlign: TextAlign.center,
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: colors.onSurfaceVariant,
                      ),
                    ),
                  ],
                ),
              ),
            )
          : ListView.builder(
              padding: const EdgeInsets.fromLTRB(16, 12, 16, 96),
              itemCount: _tasks.length,
              itemBuilder: (_, index) {
                final task = _tasks[index];
                final enabled = task['enabled'] == true;
                final lastSummary = '${task['last_summary'] ?? ''}';
                return Card(
                  margin: const EdgeInsets.only(bottom: 12),
                  shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(20),
                  ),
                  child: Padding(
                    padding: const EdgeInsets.all(16),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Row(
                          children: [
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(
                                    '${task['name'] ?? ''}',
                                    style: theme.textTheme.titleMedium
                                        ?.copyWith(fontWeight: FontWeight.w700),
                                  ),
                                  const SizedBox(height: 2),
                                  Text(
                                    '${_actionLabels[task['action_kind']] ?? task['action_kind']} · ${_scheduleText(task)}',
                                    style: theme.textTheme.bodySmall?.copyWith(
                                      color: colors.onSurfaceVariant,
                                    ),
                                  ),
                                ],
                              ),
                            ),
                            Switch(
                              value: enabled,
                              onChanged: (v) => _toggleEnabled(task, v),
                            ),
                          ],
                        ),
                        if (lastSummary.isNotEmpty) ...[
                          const SizedBox(height: 8),
                          Container(
                            width: double.infinity,
                            padding: const EdgeInsets.all(10),
                            decoration: BoxDecoration(
                              color: colors.surfaceContainerHighest.withValues(
                                alpha: 0.45,
                              ),
                              borderRadius: BorderRadius.circular(12),
                            ),
                            child: Text(
                              lastSummary,
                              maxLines: 2,
                              overflow: TextOverflow.ellipsis,
                              style: theme.textTheme.bodySmall,
                            ),
                          ),
                        ],
                        const SizedBox(height: 10),
                        Wrap(
                          spacing: 8,
                          children: [
                            ActionChip(
                              avatar: const Icon(
                                Icons.play_arrow_rounded,
                                size: 16,
                              ),
                              label: const Text('立即执行'),
                              onPressed: () => _runNow(task),
                            ),
                            ActionChip(
                              avatar: const Icon(
                                Icons.history_rounded,
                                size: 16,
                              ),
                              label: const Text('记录'),
                              onPressed: () => _showExecutions(task),
                            ),
                            ActionChip(
                              avatar: const Icon(Icons.edit_rounded, size: 16),
                              label: const Text('改时间'),
                              onPressed: () => _openEditor(task),
                            ),
                            ActionChip(
                              avatar: const Icon(
                                Icons.delete_outline_rounded,
                                size: 16,
                              ),
                              label: const Text('删除'),
                              onPressed: () => _deleteTask(task),
                            ),
                          ],
                        ),
                      ],
                    ),
                  ),
                );
              },
            ),
    );
  }
}
