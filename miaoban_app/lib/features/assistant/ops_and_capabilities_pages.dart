import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';

import '../../app/app_controller.dart';
import '../../services/api/backend_service.dart';

class OpsOverviewPage extends StatefulWidget {
  const OpsOverviewPage({super.key});

  @override
  State<OpsOverviewPage> createState() => _OpsOverviewPageState();
}

class _OpsOverviewPageState extends State<OpsOverviewPage> {
  Map<String, dynamic>? _summary;
  Map<String, dynamic>? _traces;
  bool _loading = true;
  String? _error;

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
      if (backend == null) throw StateError(app.aiUnavailableMessage);
      final results = await Future.wait([
        backend.opsSummary(),
        backend.opsTraces(),
      ]);
      if (mounted) {
        setState(() {
          _summary = results[0];
          _traces = results[1];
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

  Future<void> _editPolicy() async {
    final policy = (_summary?['policy'] as Map?) ?? const {};
    final tokenCtrl = TextEditingController(
      text: '${policy['daily_token_limit'] ?? 200000}',
    );
    final jobCtrl = TextEditingController(
      text: '${policy['daily_job_limit'] ?? 50}',
    );
    final cnyCtrl = TextEditingController(
      text: '${policy['daily_cny_limit'] ?? 20.0}',
    );
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('调整每日用量配额'),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            TextField(
              controller: tokenCtrl,
              keyboardType: TextInputType.number,
              decoration: const InputDecoration(labelText: '每日 Token 上限'),
            ),
            TextField(
              controller: jobCtrl,
              keyboardType: TextInputType.number,
              decoration: const InputDecoration(labelText: '每日任务数上限'),
            ),
            TextField(
              controller: cnyCtrl,
              keyboardType: const TextInputType.numberWithOptions(
                decimal: true,
              ),
              decoration: const InputDecoration(labelText: '每日费用预算 (元)'),
            ),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: const Text('取消'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('保存'),
          ),
        ],
      ),
    );
    if (ok == true && mounted) {
      try {
        final backend = await AppScope.of(context).ensureAi();
        if (backend != null) {
          await backend.updateUsagePolicy(
            dailyTokenLimit: int.tryParse(tokenCtrl.text) ?? 200000,
            dailyJobLimit: int.tryParse(jobCtrl.text) ?? 50,
            dailyCnyLimit: double.tryParse(cnyCtrl.text) ?? 20.0,
          );
          await _load();
        }
      } catch (error) {
        if (mounted) {
          ScaffoldMessenger.of(context).showSnackBar(
            SnackBar(content: Text(BackendService.explain(error))),
          );
        }
      }
    }
    tokenCtrl.dispose();
    jobCtrl.dispose();
    cnyCtrl.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final jobs = (_summary?['jobs'] as Map?) ?? const {};
    final usage = (_summary?['usage'] as Map?) ?? const {};
    final policy = (_summary?['policy'] as Map?) ?? const {};
    final sched = (_summary?['scheduled_tasks'] as Map?) ?? const {};
    final audits = (_summary?['recent_audit'] as List?) ?? const [];

    Widget metricCard(String label, String value, IconData icon, Color color) =>
        Card(
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(18),
          ),
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Icon(icon, color: color, size: 22),
                const Spacer(),
                Text(
                  value,
                  style: theme.textTheme.titleLarge?.copyWith(
                    fontWeight: FontWeight.w700,
                  ),
                ),
                Text(label, style: theme.textTheme.bodySmall),
              ],
            ),
          ),
        );

    return Scaffold(
      appBar: AppBar(
        title: const Text('用量与脱敏审计'),
        actions: [
          IconButton(
            tooltip: '配额策略',
            icon: const Icon(Icons.tune_rounded),
            onPressed: _summary == null ? null : _editPolicy,
          ),
          IconButton(
            tooltip: '刷新',
            icon: const Icon(Icons.refresh_rounded),
            onPressed: _load,
          ),
        ],
      ),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : _error != null
          ? Center(child: Text(_error!))
          : ListView(
              padding: const EdgeInsets.all(16),
              children: [
                GridView.count(
                  shrinkWrap: true,
                  physics: const NeverScrollableScrollPhysics(),
                  crossAxisCount: 2,
                  mainAxisSpacing: 12,
                  crossAxisSpacing: 12,
                  childAspectRatio: 1.45,
                  children: [
                    metricCard(
                      '任务总计 (成功率 ${((jobs['success_rate'] ?? 1.0) * 100).toStringAsFixed(0)}%)',
                      '${jobs['total'] ?? 0}',
                      Icons.account_tree_rounded,
                      const Color(0xFF2563EB),
                    ),
                    metricCard(
                      '今日 Token / 限额 ${policy['daily_token_limit'] ?? 200000}',
                      '${usage['today_tokens'] ?? 0}',
                      Icons.bolt_rounded,
                      const Color(0xFFF59E0B),
                    ),
                    metricCard(
                      '定时任务 (已启用)',
                      '${sched['enabled'] ?? 0} / ${sched['total'] ?? 0}',
                      Icons.schedule_rounded,
                      const Color(0xFF7C3AED),
                    ),
                    metricCard(
                      '累计估算费用 (元)',
                      '¥${usage['total_estimated_cny'] ?? 0}',
                      Icons.payments_outlined,
                      const Color(0xFF10B981),
                    ),
                  ],
                ),
                const SizedBox(height: 16),
                Text(
                  '近期工具与审批审计（正文已脱敏隔离）',
                  style: theme.textTheme.titleSmall?.copyWith(
                    fontWeight: FontWeight.w700,
                  ),
                ),
                const SizedBox(height: 8),
                if (audits.isEmpty)
                  const Card(
                    child: Padding(
                      padding: EdgeInsets.all(16),
                      child: Text('暂无审计记录'),
                    ),
                  )
                else
                  ...audits.map((raw) {
                    final item = raw as Map;
                    return ListTile(
                      dense: true,
                      leading: const Icon(Icons.verified_user_outlined, size: 18),
                      title: Text('${item['event'] ?? item['action'] ?? 'audit'}'),
                      subtitle: Text('${item['created_at'] ?? ''}'),
                    );
                  }),
                const SizedBox(height: 16),
                Text(
                  'AI 链路追踪 (${_traces?['langfuse_enabled'] == true ? 'Langfuse 已接入' : '本地脱敏 JSONL'})',
                  style: theme.textTheme.titleSmall?.copyWith(
                    fontWeight: FontWeight.w700,
                  ),
                ),
                const SizedBox(height: 8),
                if (((_traces?['items'] as List?) ?? const []).isEmpty)
                  const Card(
                    child: Padding(
                      padding: EdgeInsets.all(16),
                      child: Text('暂无链路追踪记录，运行一次工作台或沙箱任务即可看到 Trace'),
                    ),
                  )
                else
                  ...((_traces?['items'] as List?) ?? const []).take(15).map((raw) {
                    final span = raw as Map;
                    return ListTile(
                      dense: true,
                      leading: const Icon(Icons.timeline_rounded, size: 18),
                      title: Text('${span['name'] ?? ''} · ${span['status'] ?? ''}'),
                      subtitle: Text(
                        '${span['kind'] ?? ''} · ${span['duration_ms'] ?? 0}ms · ${span['ts'] ?? ''}',
                      ),
                    );
                  }),
              ],
            ),
    );
  }
}

class CapabilitiesPage extends StatefulWidget {
  const CapabilitiesPage({super.key});

  @override
  State<CapabilitiesPage> createState() => _CapabilitiesPageState();
}

class _CapabilitiesPageState extends State<CapabilitiesPage> {
  Map<String, dynamic>? _caps;
  bool _loading = true;
  String? _error;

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
      if (backend == null) throw StateError(app.aiUnavailableMessage);
      final data = await backend.harnessCapabilities();
      if (mounted) {
        setState(() {
          _caps = data;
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

  @override
  Widget build(BuildContext context) {
    final skills = (_caps?['skills'] as List?) ?? const [];
    final mcps = (_caps?['mcp_servers'] as List?) ?? const [];
    return Scaffold(
      appBar: AppBar(title: const Text('插件与技能中心')),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : _error != null
          ? Center(child: Text(_error!))
          : ListView(
              padding: const EdgeInsets.all(16),
              children: [
                Text(
                  '已注册原生技能 (${skills.length})',
                  style: Theme.of(context).textTheme.titleMedium?.copyWith(
                    fontWeight: FontWeight.w700,
                  ),
                ),
                const SizedBox(height: 8),
                ...skills.map((raw) {
                  final s = raw as Map;
                  final id = '${s['id'] ?? ''}';
                  final enabled = s['enabled'] != false;
                  return Card(
                    margin: const EdgeInsets.only(bottom: 10),
                    child: ListTile(
                      leading: CircleAvatar(
                        backgroundColor: enabled
                            ? const Color(0xFF14B8A6)
                            : Colors.grey.shade400,
                        child: const Icon(
                          Icons.extension_rounded,
                          color: Colors.white,
                          size: 20,
                        ),
                      ),
                      title: Row(
                        children: [
                          Expanded(child: Text('${s['name'] ?? id}')),
                          Text(
                            'v${s['version'] ?? '1.0'}',
                            style: Theme.of(context).textTheme.labelSmall,
                          ),
                        ],
                      ),
                      subtitle: Text('${s['description'] ?? ''}'),
                      trailing: Switch(
                        value: enabled,
                        onChanged: id.isEmpty
                            ? null
                            : (next) async {
                                try {
                                  final backend = await AppScope.of(
                                    context,
                                  ).ensureAi();
                                  if (backend == null) return;
                                  await backend.setSkillEnabled(id, next);
                                  await _load();
                                } catch (error) {
                                  if (context.mounted) {
                                    ScaffoldMessenger.of(context).showSnackBar(
                                      SnackBar(
                                        content: Text(
                                          BackendService.explain(error),
                                        ),
                                      ),
                                    );
                                  }
                                }
                              },
                      ),
                    ),
                  );
                }),
                const SizedBox(height: 16),
                Text(
                  '白名单 MCP 服务 (${mcps.length})',
                  style: Theme.of(context).textTheme.titleMedium?.copyWith(
                    fontWeight: FontWeight.w700,
                  ),
                ),
                const SizedBox(height: 8),
                ...mcps.map(
                  (name) => Card(
                    child: ListTile(
                      leading: const CircleAvatar(
                        backgroundColor: Color(0xFF2563EB),
                        child: Icon(
                          Icons.hub_rounded,
                          color: Colors.white,
                          size: 20,
                        ),
                      ),
                      title: Text('$name'),
                      subtitle: const Text('已通过 ToolGateway 白名单校验'),
                    ),
                  ),
                ),
              ],
            ),
    );
  }
}

class SandboxWorkbenchPage extends StatefulWidget {
  const SandboxWorkbenchPage({super.key});

  @override
  State<SandboxWorkbenchPage> createState() => _SandboxWorkbenchPageState();
}

class _SandboxWorkbenchPageState extends State<SandboxWorkbenchPage> {
  final _input = TextEditingController();
  Map<String, dynamic>? _status;
  bool _loading = true;
  bool _submitting = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => _load());
  }

  @override
  void dispose() {
    _input.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final app = AppScope.of(context);
      final backend = await app.ensureAi();
      if (backend == null) throw StateError(app.aiUnavailableMessage);
      final data = await backend.sandboxStatus();
      if (mounted) {
        setState(() {
          _status = data;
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

  Future<void> _submit() async {
    final text = _input.text.trim();
    if (text.isEmpty || _submitting) return;
    setState(() => _submitting = true);
    try {
      final backend = await AppScope.of(context).ensureAi();
      if (backend == null) return;
      final job = await backend.runSandboxTask(text);
      _input.clear();
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text('已提交沙箱工作区任务 (${job['id'] ?? ''})'),
          action: SnackBarAction(
            label: '查看任务',
            onPressed: () => context.push('/agent-jobs'),
          ),
        ),
      );
      await _load();
    } catch (error) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text(BackendService.explain(error))),
        );
      }
    } finally {
      if (mounted) setState(() => _submitting = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final engine = '${_status?['engine_mode'] ?? 'local_confined_fallback'}';
    final tools = (_status?['allowed_tools'] as List?) ?? const [];
    final files = (_status?['workspace_files'] as List?) ?? const [];
    final engineLabel = switch (engine) {
      'scode_acp_docker' => 'Docker 沙箱 + scode ACP 引擎',
      'scode_acp_binary' => '本地 scode ACP 引擎',
      _ => '账号隔离受限工作区（支持无缝升级 Docker + scode）',
    };

    return Scaffold(
      appBar: AppBar(
        title: const Text('任务工作台 · 双引擎沙箱'),
        actions: [
          TextButton.icon(
            onPressed: () => context.push('/agent-jobs'),
            icon: const Icon(Icons.list_alt_rounded, size: 18),
            label: const Text('任务中心'),
          ),
        ],
      ),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : _error != null
          ? Center(child: Text(_error!))
          : ListView(
              padding: const EdgeInsets.all(16),
              children: [
                Card(
                  shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(18),
                  ),
                  child: Padding(
                    padding: const EdgeInsets.all(16),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Row(
                          children: [
                            const CircleAvatar(
                              backgroundColor: Color(0xFF2563EB),
                              child: Icon(
                                Icons.terminal_rounded,
                                color: Colors.white,
                              ),
                            ),
                            const SizedBox(width: 12),
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(
                                    '自主执行引擎状态',
                                    style: theme.textTheme.titleMedium
                                        ?.copyWith(fontWeight: FontWeight.w700),
                                  ),
                                  Text(
                                    engineLabel,
                                    style: theme.textTheme.bodySmall,
                                  ),
                                ],
                              ),
                            ),
                          ],
                        ),
                        const SizedBox(height: 12),
                        Wrap(
                          spacing: 6,
                          runSpacing: 6,
                          children: tools
                              .map(
                                (t) => Chip(
                                  label: Text('$t'),
                                  visualDensity: VisualDensity.compact,
                                ),
                              )
                              .toList(),
                        ),
                      ],
                    ),
                  ),
                ),
                const SizedBox(height: 14),
                TextField(
                  controller: _input,
                  maxLines: 3,
                  decoration: InputDecoration(
                    labelText: '下发自主工作区任务',
                    hintText: '例如：整理当前工作区里的所有文档并生成结构化报告',
                    border: OutlineInputBorder(
                      borderRadius: BorderRadius.circular(16),
                    ),
                  ),
                ),
                const SizedBox(height: 10),
                FilledButton.icon(
                  onPressed: _submitting ? null : _submit,
                  icon: _submitting
                      ? const SizedBox(
                          width: 16,
                          height: 16,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : const Icon(Icons.play_arrow_rounded),
                  label: const Text('在隔离工作区执行'),
                ),
                const SizedBox(height: 20),
                Text(
                  '当前账号隔离工作区文件 (${files.length})',
                  style: theme.textTheme.titleSmall?.copyWith(
                    fontWeight: FontWeight.w700,
                  ),
                ),
                const SizedBox(height: 8),
                if (files.isEmpty)
                  const Card(
                    child: Padding(
                      padding: EdgeInsets.all(16),
                      child: Text('工作区暂无产出文件，执行一次任务后会自动归档到这里'),
                    ),
                  )
                else
                  ...files.map((raw) {
                    final f = raw as Map;
                    return ListTile(
                      dense: true,
                      leading: const Icon(Icons.description_outlined, size: 18),
                      title: Text('${f['path'] ?? ''}'),
                      trailing: Text('${f['bytes'] ?? 0} B'),
                    );
                  }),
              ],
            ),
    );
  }
}
