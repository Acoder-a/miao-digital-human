import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';

import '../../app/app_controller.dart';

class _HubItem {
  final String id;
  final String title;
  final String subtitle;
  final String route;
  final IconData icon;
  final Color primaryColor;
  final Color secondaryColor;
  final bool isShellRoute;

  const _HubItem({
    required this.id,
    required this.title,
    required this.subtitle,
    required this.route,
    required this.icon,
    required this.primaryColor,
    required this.secondaryColor,
    this.isShellRoute = false,
  });
}

class MoreHubPage extends StatefulWidget {
  const MoreHubPage({super.key});

  @override
  State<MoreHubPage> createState() => _MoreHubPageState();
}

class _MoreHubPageState extends State<MoreHubPage> {
  static const _pinnedKey = 'more_hub_pinned_ids';
  final _search = TextEditingController();
  List<String> _pinnedIds = const [];
  bool _loaded = false;

  static const _items = <_HubItem>[
    _HubItem(
      id: 'library',
      title: '资料空间',
      subtitle: '录音档案与整理报告',
      route: '/assistant',
      icon: Icons.folder_copy_rounded,
      primaryColor: Color(0xFFF6B73C),
      secondaryColor: Color(0xFFFFD86F),
      isShellRoute: true,
    ),
    _HubItem(
      id: 'videos',
      title: '视频整理',
      subtitle: '抖音 / 快手 / B站精华',
      route: '/videos',
      icon: Icons.video_collection_rounded,
      primaryColor: Color(0xFF38A5F5),
      secondaryColor: Color(0xFF7DD3FC),
    ),
    _HubItem(
      id: 'comic',
      title: '图像',
      subtitle: '四格漫画与生活手账',
      route: '/comic',
      icon: Icons.photo_library_rounded,
      primaryColor: Color(0xFF2196F3),
      secondaryColor: Color(0xFFF7D154),
    ),
    _HubItem(
      id: 'scheduled',
      title: '已安排',
      subtitle: '自主定时 Agent 与日程',
      route: '/scheduled',
      icon: Icons.schedule_rounded,
      primaryColor: Color(0xFF7C3AED),
      secondaryColor: Color(0xFFA78BFA),
    ),
    _HubItem(
      id: 'workbench',
      title: '任务工作台',
      subtitle: 'LangGraph 与 scode 沙箱',
      route: '/sandbox',
      icon: Icons.terminal_rounded,
      primaryColor: Color(0xFF2563EB),
      secondaryColor: Color(0xFF60A5FA),
    ),
    _HubItem(
      id: 'plugins',
      title: '插件与技能',
      subtitle: 'Skill 与 MCP 工具能力',
      route: '/capabilities',
      icon: Icons.extension_rounded,
      primaryColor: Color(0xFF14B8A6),
      secondaryColor: Color(0xFF5EEAD4),
    ),
    _HubItem(
      id: 'customize',
      title: '自定义',
      subtitle: '喵伴 / 大肥鱼与语音',
      route: '/characters',
      icon: Icons.tune_rounded,
      primaryColor: Color(0xFF9333EA),
      secondaryColor: Color(0xFFF472B6),
      isShellRoute: true,
    ),
    _HubItem(
      id: 'ops',
      title: '用量与审计',
      subtitle: '配额策略与脱敏监控',
      route: '/ops',
      icon: Icons.grid_view_rounded,
      primaryColor: Color(0xFF0EA5E9),
      secondaryColor: Color(0xFF7DD3FC),
    ),
    _HubItem(
      id: 'travel',
      title: '旅行规划',
      subtitle: '百度地图 MCP 行程路线',
      route: '/travel',
      icon: Icons.explore_rounded,
      primaryColor: Color(0xFF10B981),
      secondaryColor: Color(0xFF6EE7B7),
    ),
    _HubItem(
      id: 'tasks',
      title: '待办清单',
      subtitle: '待确认事项与提醒',
      route: '/tasks',
      icon: Icons.task_alt_rounded,
      primaryColor: Color(0xFFF97316),
      secondaryColor: Color(0xFFFDBA74),
    ),
  ];

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!_loaded) {
      _loaded = true;
      final app = AppScope.of(context);
      _pinnedIds = List<String>.from(
        app.prefs.getStringList(_pinnedKey) ?? const [],
      );
    }
  }

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  Future<void> _togglePin(_HubItem item) async {
    final app = AppScope.of(context);
    final next = List<String>.from(_pinnedIds);
    final wasPinned = next.contains(item.id);
    if (wasPinned) {
      next.remove(item.id);
    } else {
      next.insert(0, item.id);
    }
    await app.prefs.setStringList(_pinnedKey, next);
    if (!mounted) return;
    setState(() => _pinnedIds = next);
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(wasPinned ? '已取消置顶「${item.title}」' : '已将「${item.title}」置顶'),
        duration: const Duration(seconds: 2),
      ),
    );
  }

  void _open(_HubItem item) {
    final router = GoRouter.maybeOf(context);
    if (router == null) return;
    if (item.isShellRoute) {
      router.go(item.route);
    } else {
      router.push(item.route);
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final dark = theme.brightness == Brightness.dark;
    final cardBg = dark ? const Color(0xFF1A252E) : Colors.white;
    final pageBg = dark ? const Color(0xFF0F171E) : const Color(0xFFF7F8FA);
    final query = _search.text.trim().toLowerCase();

    final ordered = [
      ..._pinnedIds
          .map((id) => _items.where((e) => e.id == id))
          .expand((e) => e),
      ..._items.where((e) => !_pinnedIds.contains(e.id)),
    ];
    final visible = query.isEmpty
        ? ordered
        : ordered
              .where(
                (item) =>
                    item.title.toLowerCase().contains(query) ||
                    item.subtitle.toLowerCase().contains(query),
              )
              .toList();

    Widget circleBtn(IconData icon, String tooltip, VoidCallback onTap) =>
        Material(
          color: cardBg,
          shape: const CircleBorder(),
          elevation: 0,
          child: InkWell(
            customBorder: const CircleBorder(),
            onTap: onTap,
            child: Container(
              width: 44,
              height: 44,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                color: cardBg,
                boxShadow: [
                  BoxShadow(
                    color: Colors.black.withValues(alpha: dark ? 0.25 : 0.06),
                    blurRadius: 12,
                    offset: const Offset(0, 3),
                  ),
                ],
              ),
              child: Icon(icon, size: 20, color: colors.onSurface),
            ),
          ),
        );

    return Scaffold(
      backgroundColor: pageBg,
      body: SafeArea(
        child: Column(
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 12, 16, 8),
              child: Row(
                children: [
                  circleBtn(
                    Icons.arrow_back_rounded,
                    '返回',
                    () => context.canPop() ? context.pop() : context.go('/chat'),
                  ),
                  const SizedBox(width: 12),
                  Text(
                    '更多',
                    style: theme.textTheme.titleLarge?.copyWith(
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                  const Spacer(),
                  circleBtn(
                    Icons.settings_outlined,
                    '设置',
                    () => context.push('/device'),
                  ),
                ],
              ),
            ),
            Expanded(
              child: ListView(
                padding: const EdgeInsets.fromLTRB(16, 8, 16, 16),
                children: [
                  GridView.builder(
                    shrinkWrap: true,
                    physics: const NeverScrollableScrollPhysics(),
                    itemCount: visible.length,
                    gridDelegate:
                        const SliverGridDelegateWithFixedCrossAxisCount(
                          crossAxisCount: 2,
                          mainAxisSpacing: 14,
                          crossAxisSpacing: 14,
                          childAspectRatio: 1.28,
                        ),
                    itemBuilder: (_, index) {
                      final item = visible[index];
                      final pinned = _pinnedIds.contains(item.id);
                      return _ColorfulHubCard(
                        item: item,
                        cardBg: cardBg,
                        dark: dark,
                        pinned: pinned,
                        onTap: () => _open(item),
                        onLongPress: () => _togglePin(item),
                      );
                    },
                  ),
                  const SizedBox(height: 18),
                  Center(
                    child: Text(
                      '长按某个项目，即可将其置顶到顶部',
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: colors.onSurfaceVariant,
                      ),
                    ),
                  ),
                ],
              ),
            ),
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 4, 16, 16),
              child: Container(
                decoration: BoxDecoration(
                  color: cardBg,
                  borderRadius: BorderRadius.circular(28),
                  boxShadow: [
                    BoxShadow(
                      color: Colors.black.withValues(alpha: dark ? 0.25 : 0.06),
                      blurRadius: 14,
                      offset: const Offset(0, 4),
                    ),
                  ],
                ),
                child: TextField(
                  controller: _search,
                  onChanged: (_) => setState(() {}),
                  textAlignVertical: TextAlignVertical.center,
                  decoration: InputDecoration(
                    hintText: '搜索功能、定时任务或工具',
                    prefixIcon: Icon(
                      Icons.search_rounded,
                      color: colors.onSurfaceVariant,
                    ),
                    suffixIcon: _search.text.isEmpty
                        ? null
                        : IconButton(
                            icon: const Icon(Icons.close_rounded, size: 18),
                            onPressed: () {
                              _search.clear();
                              setState(() {});
                            },
                          ),
                    border: InputBorder.none,
                    contentPadding: const EdgeInsets.symmetric(
                      horizontal: 16,
                      vertical: 14,
                    ),
                  ),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _ColorfulHubCard extends StatelessWidget {
  final _HubItem item;
  final Color cardBg;
  final bool dark;
  final bool pinned;
  final VoidCallback onTap;
  final VoidCallback onLongPress;

  const _ColorfulHubCard({
    required this.item,
    required this.cardBg,
    required this.dark,
    required this.pinned,
    required this.onTap,
    required this.onLongPress,
  });

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    return Material(
      color: cardBg,
      borderRadius: BorderRadius.circular(24),
      elevation: 0,
      child: InkWell(
        borderRadius: BorderRadius.circular(24),
        onTap: onTap,
        onLongPress: onLongPress,
        child: Container(
          padding: const EdgeInsets.all(18),
          decoration: BoxDecoration(
            borderRadius: BorderRadius.circular(24),
            color: cardBg,
            boxShadow: [
              BoxShadow(
                color: Colors.black.withValues(alpha: dark ? 0.24 : 0.045),
                blurRadius: 16,
                offset: const Offset(0, 4),
              ),
            ],
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Expanded(
                    child: Text(
                      item.title,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: theme.textTheme.titleMedium?.copyWith(
                        fontWeight: FontWeight.w600,
                        color: colors.onSurface,
                      ),
                    ),
                  ),
                  if (pinned)
                    Icon(
                      Icons.push_pin_rounded,
                      size: 15,
                      color: item.primaryColor,
                    ),
                ],
              ),
              const SizedBox(height: 3),
              Text(
                item.subtitle,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: theme.textTheme.bodySmall?.copyWith(
                  color: colors.onSurfaceVariant,
                  fontSize: 11.5,
                ),
              ),
              const Spacer(),
              Container(
                width: 40,
                height: 40,
                decoration: BoxDecoration(
                  borderRadius: BorderRadius.circular(13),
                  gradient: LinearGradient(
                    begin: Alignment.topLeft,
                    end: Alignment.bottomRight,
                    colors: [item.primaryColor, item.secondaryColor],
                  ),
                  boxShadow: [
                    BoxShadow(
                      color: item.primaryColor.withValues(alpha: 0.28),
                      blurRadius: 8,
                      offset: const Offset(0, 3),
                    ),
                  ],
                ),
                child: Icon(item.icon, color: Colors.white, size: 22),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
