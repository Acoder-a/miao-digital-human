import 'package:flutter/material.dart';

import '../../app/app_controller.dart';
import '../../core/models.dart';
import '../../core/widgets.dart';

class TasksPage extends StatefulWidget {
  const TasksPage({super.key});
  @override
  State<TasksPage> createState() => _TasksPageState();
}

class _TasksPageState extends State<TasksPage> {
  bool onlyOpen = true;
  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context);
    final list = app.todos.where((t) => !onlyOpen || !t.done).toList();
    return Scaffold(
      appBar: AppBar(title: const Text('我的待办')),
      floatingActionButton: FloatingActionButton.extended(
        onPressed: () => editTodo(context),
        icon: const Icon(Icons.add),
        label: const Text('新建任务'),
      ),
      body: PageBody(
        children: [
          Text('把重要的事，轻轻放好。', style: Theme.of(context).textTheme.headlineSmall),
          SwitchListTile(
            contentPadding: EdgeInsets.zero,
            title: const Text('只看未完成'),
            value: onlyOpen,
            onChanged: (v) => setState(() => onlyOpen = v),
          ),
          if (list.isEmpty)
            const EmptyState(
              title: '这里很清爽',
              subtitle: '点击「新建任务」，写下下一件想做的事。',
              icon: Icons.task_alt,
            ),
          ...list.map(
            (t) => Card(
              child: ListTile(
                leading: Checkbox(
                  value: t.done,
                  onChanged: (v) => guarded(context, () async {
                    // 重新开启过期待办时，不自动创建已经过期的提醒。
                    final updated = t.copyWith(
                      done: v,
                      reminder:
                          v == false &&
                              t.dueAt?.isBefore(DateTime.now()) == true
                          ? false
                          : null,
                    );
                    final warning = await app.saveTodo(updated);
                    if (context.mounted && warning != null) {
                      toast(context, warning);
                    }
                  }),
                ),
                title: Text(
                  t.title,
                  style: TextStyle(
                    decoration: t.done ? TextDecoration.lineThrough : null,
                  ),
                ),
                subtitle: Text(
                  '${t.dueAt == null ? '未设置时间' : timeLabel(t.dueAt!)}${t.reminder ? ' · 提醒已开启' : ''}${t.note.isEmpty ? '' : '\n${t.note}'}',
                ),
                isThreeLine: t.note.isNotEmpty,
                onTap: () => editTodo(context, t),
                trailing: IconButton(
                  tooltip: '删除任务',
                  icon: const Icon(Icons.delete_outline),
                  onPressed: () => guarded(context, () async {
                    if (await confirmDelete(context, t.title)) {
                      await app.deleteTodo(t);
                    }
                  }),
                ),
              ),
            ),
          ),
          const SizedBox(height: 80),
        ],
      ),
    );
  }
}

Future<void> editTodo(BuildContext context, [Todo? todo]) async {
  final app = AppScope.of(context);
  await showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    useSafeArea: true,
    builder: (c) => TodoEditor(app: app, todo: todo),
  );
}

class TodoEditor extends StatefulWidget {
  final AppController app;
  final Todo? todo;
  const TodoEditor({super.key, required this.app, this.todo});
  @override
  State<TodoEditor> createState() => _TodoEditorState();
}

class _TodoEditorState extends State<TodoEditor> {
  late final title = TextEditingController(text: widget.todo?.title ?? '');
  late final note = TextEditingController(text: widget.todo?.note ?? '');
  late DateTime? due = widget.todo?.dueAt;
  late bool reminder = widget.todo?.reminder ?? false;
  bool saving = false;
  String? error;
  @override
  void dispose() {
    title.dispose();
    note.dispose();
    super.dispose();
  }

  Future<void> save() async {
    setState(() {
      saving = true;
      error = null;
    });
    try {
      final warning = await widget.app.saveTodo(
        Todo(
          id: widget.todo?.id,
          title: title.text.trim(),
          note: note.text.trim(),
          createdAt: widget.todo?.createdAt ?? DateTime.now(),
          dueAt: due,
          reminder: reminder,
          done: widget.todo?.done ?? false,
        ),
      );
      if (mounted) {
        final messenger = ScaffoldMessenger.of(context);
        Navigator.pop(context);
        if (warning != null) {
          messenger.showSnackBar(SnackBar(content: Text(warning)));
        }
      }
    } catch (e) {
      if (mounted) setState(() => error = e.toString());
    } finally {
      if (mounted) setState(() => saving = false);
    }
  }

  @override
  Widget build(BuildContext context) => SingleChildScrollView(
    padding: EdgeInsets.fromLTRB(
      24,
      24,
      24,
      24 + MediaQuery.viewInsetsOf(context).bottom,
    ),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      children: [
        Text(
          widget.todo == null ? '一件新的小事' : '编辑任务',
          style: Theme.of(context).textTheme.headlineSmall,
        ),
        const SizedBox(height: 20),
        TextField(
          key: const Key('todo-title'),
          controller: title,
          decoration: const InputDecoration(labelText: '任务名称'),
          maxLength: 100,
        ),
        const SizedBox(height: 12),
        TextField(
          controller: note,
          decoration: const InputDecoration(labelText: '备注（选填）'),
          maxLines: 3,
          maxLength: 500,
        ),
        ListTile(
          contentPadding: EdgeInsets.zero,
          leading: const Icon(Icons.schedule),
          title: Text(due == null ? '设置时间' : timeLabel(due!)),
          trailing: due == null
              ? null
              : IconButton(
                  tooltip: '清除时间',
                  onPressed: () => setState(() {
                    due = null;
                    reminder = false;
                  }),
                  icon: const Icon(Icons.close),
                ),
          onTap: () async {
            final d = await showDatePicker(
              context: context,
              firstDate: DateTime(2020),
              lastDate: DateTime(2100),
              initialDate: due ?? DateTime.now(),
            );
            if (d == null || !context.mounted) return;
            final t = await showTimePicker(
              context: context,
              initialTime: TimeOfDay.fromDateTime(
                due ?? DateTime.now().add(const Duration(hours: 1)),
              ),
            );
            if (t != null) {
              setState(
                () => due = DateTime(d.year, d.month, d.day, t.hour, t.minute),
              );
            }
          },
        ),
        SwitchListTile(
          contentPadding: EdgeInsets.zero,
          title: const Text('本地通知提醒'),
          subtitle: const Text('在所选时间附近提醒；系统省电可能延迟'),
          value: reminder,
          onChanged: (v) => setState(() => reminder = v),
        ),
        if (widget.app.notifications.startupWarning != null)
          InfoCard(widget.app.notifications.startupWarning!),
        if (error != null)
          Padding(
            padding: const EdgeInsets.only(bottom: 12),
            child: Text(
              error!,
              style: TextStyle(color: Theme.of(context).colorScheme.error),
            ),
          ),
        FilledButton(
          onPressed: saving ? null : save,
          child: Text(saving ? '正在保存' : '保存任务'),
        ),
      ],
    ),
  );
}
