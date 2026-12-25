import 'package:flutter/material.dart';

import 'dart:async';

import 'package:go_router/go_router.dart';

import '../../app/app_controller.dart';
import '../../core/models.dart';
import '../../core/widgets.dart';
import '../../services/media/device_adapter.dart';
import '../../services/api/backend_service.dart';

class HomePage extends StatelessWidget {
  const HomePage({super.key});
  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context);
    final now = DateTime.now();
    final today = app.todos
        .where(
          (t) =>
              !t.done && t.dueAt != null && DateUtils.isSameDay(t.dueAt, now),
        )
        .toList();
    final greeting = now.hour < 11
        ? '早安'
        : now.hour < 18
        ? '午后好'
        : '晚上好';
    return PageBody(
      children: [
        Text(
          '${dateLabel(now)}  ·  把日常，慢慢收藏',
          style: Theme.of(context).textTheme.bodyMedium
              ?.copyWith(color: Theme.of(context).colorScheme.onSurfaceVariant),
        ),
        const SizedBox(height: 18),
        Text(
          '$greeting，有喵在。',
          style: Theme.of(context).textTheme.headlineMedium
              ?.copyWith(fontWeight: FontWeight.w700),
        ),
        const SizedBox(height: 8),
        const Text('陪你记录每一个值得记住的瞬间。'),
        const SizedBox(height: 16),
        Row(
          children: [
            Expanded(
              child: FilledButton.icon(
                onPressed: () => context.push('/chat'),
                icon: const Icon(Icons.chat_bubble_outline_rounded),
                label: const Text('和喵伴对话'),
              ),
            ),
            const SizedBox(width: 10),
            FilledButton.tonalIcon(
              onPressed: () => context.push('/videos'),
              icon: const Icon(Icons.ondemand_video_outlined),
              label: const Text('视频与画像'),
            ),
          ],
        ),
        const SizedBox(height: 20),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(22),
            child: Column(
              children: [
                ListenableBuilder(
                  listenable: app.expressions,
                  builder: (c, _) => Column(
                    children: [
                      GestureDetector(
                        onTap: () => context.go('/characters'),
                        child: ExpressionView(
                          expression: app.expressions.current,
                          size: 168,
                        ),
                      ),
                      const SizedBox(height: 14),
                      Text(
                        app.expressions.state == 'idle'
                            ? '今天，也一起出发吧'
                            : app.expressions.current.label,
                        style: Theme.of(context).textTheme.titleMedium,
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ),
        ),
        const SizedBox(height: 12),
        Row(
          children: [
            _quick(
              context,
              Icons.camera_alt_outlined,
              '拍照',
              () => context.push('/camera'),
            ),
            const SizedBox(width: 10),
            _quick(
              context,
              Icons.mic_none,
              '录音',
              () => context.go('/assistant?record=1'),
            ),
            const SizedBox(width: 10),
            _quick(
              context,
              Icons.travel_explore_outlined,
              '旅行',
              () => context.push('/travel'),
            ),
            const SizedBox(width: 10),
            _quick(
              context,
              Icons.grid_view_rounded,
              '漫画',
              () => context.push('/comic'),
            ),
          ],
        ),
        const SizedBox(height: 12),
        const _AgentStatusCard(),
        SectionTitle(
          '今天的小事',
          action: '全部待办',
          onTap: () => context.push('/tasks'),
        ),
        if (today.isEmpty)
          Card(
            child: ListTile(
              leading: const Icon(Icons.wb_sunny_outlined),
              title: const Text('今天没有定时待办'),
              subtitle: const Text('留一点时间，给喜欢的事。'),
              trailing: const Icon(Icons.add),
              onTap: () => context.push('/tasks'),
            ),
          ),
        ...today
            .take(3)
            .map(
              (t) => Card(
                child: CheckboxListTile(
                  value: t.done,
                  onChanged: (v) => guarded(context, () async {
                    final warning = await app.saveTodo(t.copyWith(done: v));
                    if (warning != null && context.mounted) {
                      toast(context, warning);
                    }
                  }),
                  title: Text(t.title),
                  subtitle: Text(timeLabel(t.dueAt!)),
                  controlAffinity: ListTileControlAffinity.leading,
                ),
              ),
            ),
        SectionTitle('最近的生活', action: '查看全部', onTap: () => context.go('/life')),
        if (app.entries.isEmpty)
          const EmptyState(
            title: '故事从这一刻开始',
            subtitle: '拍一张照片，或记下一段声音。',
            icon: Icons.photo_camera_back_outlined,
          ),
        ...app.entries.take(3).map(MediaTile.new),
      ],
    );
  }

  Widget _quick(
    BuildContext c,
    IconData icon,
    String label,
    VoidCallback action,
  ) => Expanded(
    child: Card(
      child: InkWell(
        borderRadius: BorderRadius.circular(22),
        onTap: action,
        child: Padding(
          padding: const EdgeInsets.symmetric(vertical: 18),
          child: Column(
            children: [
              Icon(icon, color: Theme.of(c).colorScheme.primary, size: 27),
              const SizedBox(height: 8),
              Text(label),
            ],
          ),
        ),
      ),
    ),
  );
}

class _TravelEntranceCard extends StatelessWidget {
  const _TravelEntranceCard();

  @override
  Widget build(BuildContext context) => Material(
    color: Colors.transparent,
    child: InkWell(
      borderRadius: BorderRadius.circular(24),
      onTap: () => context.push('/travel'),
      child: Ink(
        padding: const EdgeInsets.all(18),
        decoration: BoxDecoration(
          color: Theme.of(context).colorScheme.surface,
          borderRadius: BorderRadius.circular(24),
        ),
        child: Row(
          children: [
            Container(
              width: 54,
              height: 54,
              decoration: BoxDecoration(
                color: Theme.of(context).colorScheme.primary,
                shape: BoxShape.circle,
              ),
              child: const Icon(Icons.flight_takeoff, color: Colors.white),
            ),
            const SizedBox(width: 14),
            const Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    '喵伴旅行',
                    style: TextStyle(
                      fontSize: 18,
                      fontWeight: FontWeight.w800,
                    ),
                  ),
                  SizedBox(height: 4),
                  Text('AI 规划真实路线，生成专属旅行手账'),
                ],
              ),
            ),
            Icon(Icons.chevron_right, color: Theme.of(context).colorScheme.primary),
          ],
        ),
      ),
    ),
  );
}

class _AgentStatusCard extends StatefulWidget {
  const _AgentStatusCard();
  @override
  State<_AgentStatusCard> createState() => _AgentStatusCardState();
}

class _AgentStatusCardState extends State<_AgentStatusCard> {
  Timer? timer;
  String status = 'AI 服务暂不可用';
  bool polling = false;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => poll());
    timer = Timer.periodic(const Duration(seconds: 5), (_) => poll());
  }

  @override
  void dispose() {
    timer?.cancel();
    super.dispose();
  }

  Future<void> poll() async {
    if (!mounted || polling) return;
    final service = AppScope.of(context).ai;
    if (service == null) return;
    polling = true;
    try {
      final jobs = await service.jobs();
      final active = jobs.where(
        (j) => j['state'] == 'running' || j['state'] == 'queued',
      );
      if (mounted) {
        setState(
          () => status = active.isEmpty
              ? '当前没有进行中的任务'
              : '${active.length} 项进行中 · 最近进度 ${active.first['progress'] ?? 0}%',
        );
      }
    } catch (e) {
      if (mounted) setState(() => status = BackendService.explain(e));
    } finally {
      polling = false;
    }
  }

  @override
  Widget build(BuildContext context) => Card(
    child: ListTile(
      leading: const Icon(Icons.hub_outlined),
      title: const Text('喵伴正在做什么'),
      subtitle: Text(status),
      trailing: const Icon(Icons.chevron_right),
      onTap: () => context.push('/agent-jobs'),
    ),
  );
}
