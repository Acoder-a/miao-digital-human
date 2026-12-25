import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:go_router/go_router.dart';

import '../../app/app_controller.dart';
import '../../services/api/backend_service.dart';
import '../../services/local/companion_chat_history.dart';
import '../companion/companion_robot_panel.dart';

class CompanionChatPage extends StatelessWidget {
  const CompanionChatPage({super.key});

  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context);
    final account = app.username;
    if (!app.isAuthenticated || account.isEmpty) {
      return const Scaffold(body: Center(child: Text('请登录后开始对话')));
    }
    return _ChatWorkspace(key: ValueKey(account), app: app, account: account);
  }
}

class _ChatWorkspace extends StatefulWidget {
  const _ChatWorkspace({super.key, required this.app, required this.account});

  final AppController app;
  final String account;

  @override
  State<_ChatWorkspace> createState() => _ChatWorkspaceState();
}

class _ChatWorkspaceState extends State<_ChatWorkspace> {
  final _scaffold = GlobalKey<ScaffoldState>();
  final _input = TextEditingController();
  final _search = TextEditingController();
  final _focus = FocusNode();
  final _scroll = ScrollController();
  late final _history = CompanionChatHistory(
    widget.app.db.db,
    accountId: widget.account,
  );

  List<ChatConversation> _conversations = [];
  List<ChatMessage> _messages = [];
  ChatConversation? _conversation;
  Set<String> _pinnedIds = {};
  bool _showAllPinned = false;
  bool _searching = false;
  bool _loading = true;
  bool _sending = false;
  bool _robotVisible = false;
  String _characterId = 'dafeiyu';
  double _robotSize = 160;
  double _scaleStartSize = 160;
  Offset? _robotOffset;
  bool _storageFailed = false;
  String? _sendError;

  static const double _minRobotSize = 96;
  static const double _maxRobotSize = 280;
  static const _characterPrefKey = 'companion_character_id';
  static const _petSizePrefKey = 'companion_pet_size';
  static const _quickRecord = MethodChannel('cn.miaoban/quick_record');
  static const _desktopPet = MethodChannel('cn.miaoban/desktop_pet');

  String get _pinnedPrefsKey => 'chat_pinned_${widget.account}';
  bool get _sameAccount =>
      widget.app.isAuthenticated && widget.app.username == widget.account;
  bool get _active => mounted && _sameAccount;
  bool get _busy => _loading || _sending;

  @override
  void initState() {
    super.initState();
    _pinnedIds = (widget.app.prefs.getStringList(_pinnedPrefsKey) ?? const [])
        .toSet();
    _characterId =
        widget.app.prefs.getString(_characterPrefKey) ?? 'dafeiyu';
    _robotSize = (widget.app.prefs.getDouble(_petSizePrefKey) ?? 160.0)
        .clamp(_minRobotSize, _maxRobotSize);
    unawaited(_loadHistory());
  }

  void _updatePetSize(double next, {bool persist = false}) {
    final clamped = next.clamp(_minRobotSize, _maxRobotSize);
    setState(() => _robotSize = clamped);
    if (persist) {
      unawaited(widget.app.prefs.setDouble(_petSizePrefKey, clamped));
    }
  }

  Future<void> _selectCharacter(String id, {bool summon = true}) async {
    setState(() {
      _characterId = id;
      if (summon) _robotVisible = true;
    });
    await widget.app.prefs.setString(_characterPrefKey, id);
  }

  Future<void> _toggleBackgroundRecord() async {
    try {
      await _quickRecord.invokeMethod('toggle');
    } catch (_) {
      if (mounted) _notice('当前设备不支持后台快捷录音');
    }
  }

  Future<void> _summonPetUnified({String? characterId}) async {
    final target = characterId ?? _characterId;
    if (characterId != null) {
      setState(() => _characterId = characterId);
      await widget.app.prefs.setString(_characterPrefKey, characterId);
    }
    if (!Platform.isAndroid) {
      _toggleRobot();
      return;
    }
    try {
      final status = await _desktopPet.invokeMapMethod<String, dynamic>(
        'status',
      );
      if (status?['allowed'] == true) {
        final config = jsonEncode({
          'character': target,
          'size': _robotSize.round(),
        });
        await _desktopPet.invokeMethod('show', {'config': config});
        if (mounted) {
          setState(() => _robotVisible = false);
          _notice(
            target == 'dafeiyu'
                ? '大肥鱼已召唤（双指缩放、拖拽移动、长按关闭，回桌面刷视频自动陪看）'
                : '喵伴已召唤（双指缩放、拖拽移动、长按关闭，回桌面刷视频自动陪看）',
          );
        }
        return;
      }
      if (mounted) {
        setState(() => _robotVisible = true);
        _notice('已开启页内桌宠；若想回到桌面刷视频也显示，请允许“显示在其他应用上层”');
      }
      await _desktopPet.invokeMethod('permission');
    } catch (_) {
      // 测试环境或非 Android 平台走页内悬浮桌宠。
      if (mounted && !_robotVisible) {
        _focus.unfocus();
        setState(() => _robotVisible = true);
      }
    }
  }

  @override
  void dispose() {
    _input.dispose();
    _search.dispose();
    _focus.dispose();
    _scroll.dispose();
    super.dispose();
  }

  Future<void> _togglePin(ChatConversation item) async {
    final next = Set<String>.of(_pinnedIds);
    if (!next.remove(item.id)) next.add(item.id);
    setState(() => _pinnedIds = next);
    await widget.app.prefs.setStringList(_pinnedPrefsKey, next.toList());
  }

  Future<void> _loadHistory() async {
    setState(() {
      _loading = true;
      _storageFailed = false;
    });
    try {
      final conversations = await _history.list();
      final latest = conversations.isEmpty ? null : conversations.first;
      final messages = latest == null
          ? <ChatMessage>[]
          : await _history.messages(latest.id);
      if (!_active) return;
      setState(() {
        _conversations = conversations;
        _conversation = latest;
        _messages = messages;
        _sendError = null;
      });
    } catch (_) {
      if (_active) setState(() => _storageFailed = true);
    } finally {
      if (_active) setState(() => _loading = false);
    }
  }

  Future<void> _open(ChatConversation conversation) async {
    if (_busy || _conversation?.id == conversation.id) return;
    setState(() => _loading = true);
    try {
      final messages = await _history.messages(conversation.id);
      if (!_active) return;
      _input.clear();
      setState(() {
        _conversation = conversation;
        _messages = messages;
        _sendError = null;
      });
      _showNewest();
    } catch (_) {
      if (_active) _notice('无法读取这段对话，请重试。');
    } finally {
      if (_active) setState(() => _loading = false);
    }
  }

  void _newChat() {
    if (_busy) return;
    _input.clear();
    setState(() {
      _conversation = null;
      _messages = [];
      _sendError = null;
    });
  }

  Future<void> _delete(ChatConversation conversation) async {
    if (_busy) return;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('删除这段对话？'),
        content: const Text('这会删除此设备上的这段对话记录。'),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('取消'),
          ),
          TextButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('删除'),
          ),
        ],
      ),
    );
    if (!_active || _busy || confirmed != true) return;
    setState(() => _loading = true);
    try {
      await _history.delete(conversation.id);
      if (!_active) return;
      final deletingActive = _conversation?.id == conversation.id;
      if (deletingActive) _input.clear();
      if (_pinnedIds.contains(conversation.id)) {
        final next = Set<String>.of(_pinnedIds)..remove(conversation.id);
        _pinnedIds = next;
        await widget.app.prefs.setStringList(_pinnedPrefsKey, next.toList());
      }
      setState(() {
        _conversations = _conversations
            .where((item) => item.id != conversation.id)
            .toList();
        if (deletingActive) {
          _conversation = null;
          _messages = [];
          _sendError = null;
        }
      });
    } catch (_) {
      if (_active) _notice('无法删除这段对话，请重试。');
    } finally {
      if (_active) setState(() => _loading = false);
    }
  }

  void _notice(String text) =>
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(text)));

  void _showNewest() => WidgetsBinding.instance.addPostFrameCallback((_) {
    if (_active && _scroll.hasClients) {
      _scroll.jumpTo(_scroll.position.maxScrollExtent);
    }
  });

  void _remember(ChatConversation conversation, List<ChatMessage> messages) {
    setState(() {
      _conversation = conversation;
      _conversations = [
        conversation,
        ..._conversations.where((item) => item.id != conversation.id),
      ];
      _messages = messages;
    });
    _showNewest();
  }

  List<Map<String, String>> _recentTurns(List<ChatMessage> messages) {
    final turns = <Map<String, String>>[];
    ChatMessage? pending;
    String excerpt(String text) => String.fromCharCodes(text.runes.take(2000));
    for (final message in messages) {
      if (message.role == ChatRole.user) {
        pending = message;
      } else if (pending != null) {
        turns.add({'role': 'user', 'text': excerpt(pending.text)});
        turns.add({'role': 'assistant', 'text': excerpt(message.text)});
        pending = null;
      }
    }
    return turns.length > 12 ? turns.sublist(turns.length - 12) : turns;
  }

  Future<void> _send({bool retry = false}) async {
    if (_busy || _storageFailed || !_active) return;
    final last = _messages.isEmpty ? null : _messages.last;
    if (retry && last?.role != ChatRole.user) return;
    final text = retry ? last!.text : _input.text.trim();
    if (text.isEmpty) return;
    final previous = List<ChatMessage>.of(_messages);
    final contextTurns = _recentTurns(
      retry ? previous.sublist(0, previous.length - 1) : previous,
    );
    setState(() {
      _sending = true;
      _sendError = null;
    });

    try {
      final conversation = _conversation ?? await _history.create();
      if (!_sameAccount) return;
      final current = [...previous];
      if (!retry) {
        final message = ChatMessage(role: ChatRole.user, text: text);
        final saved = await _history.appendMessage(conversation.id, message);
        if (saved == null || !_sameAccount) return;
        current.add(message);
        if (_active) {
          if (_input.text.trim() == text) _input.clear();
          _remember(saved, current);
        }
      }

      final backend = await widget.app.ensureAi();
      if (!_sameAccount) return;
      if (backend == null) throw StateError(widget.app.aiUnavailableMessage);
      final response = await backend.sendHarnessEvent(
        conversation.id,
        text,
        history: contextTurns,
        chatOnly: true,
      );
      if (!_sameAccount) return;
      final reply = (response['message'] as String?)?.trim();
      if (response['state'] == 'failed' || response['state'] == 'cancelled') {
        if (_active) {
          setState(() => _sendError = reply ?? '喵伴暂时没有完成这次请求。');
        }
        return;
      }
      if (reply == null || reply.isEmpty) {
        throw StateError('喵伴没有返回文字，请重试。');
      }
      final result = response['result'];
      final jobId = result is Map ? result['job_id'] : null;
      final message = ChatMessage(
        role: ChatRole.assistant,
        text: reply,
        jobId: jobId is String && jobId.isNotEmpty ? jobId : null,
      );
      final saved = await _history.appendMessage(conversation.id, message);
      if (_active && saved != null) _remember(saved, [...current, message]);
    } catch (error) {
      if (_active) {
        final explanation = error is StateError
            ? error.message.toString()
            : BackendService.explain(error);
        setState(() => _sendError = explanation);
      }
    } finally {
      if (_active) setState(() => _sending = false);
    }
  }

  void _toggleRobot() {
    if (!_robotVisible) _focus.unfocus();
    setState(() => _robotVisible = !_robotVisible);
  }

  void _navigateTo(String route) {
    final router = GoRouter.maybeOf(context);
    if (router == null) return;
    if (route == '/' ||
        route == '/life' ||
        route == '/assistant' ||
        route == '/memories' ||
        route == '/characters') {
      router.go(route);
    } else {
      router.push(route);
    }
  }

  void _showQuickActionsSheet() {
    _focus.unfocus();
    showModalBottomSheet<void>(
      context: context,
      showDragHandle: true,
      builder: (sheetContext) {
        final colors = Theme.of(sheetContext).colorScheme;
        Widget tile(IconData icon, String title, VoidCallback onTap) => ListTile(
          leading: Icon(icon, color: colors.primary),
          title: Text(title),
          onTap: () {
            Navigator.pop(sheetContext);
            onTap();
          },
        );
        return SafeArea(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              tile(
                Icons.ondemand_video_rounded,
                '视频精华与画像（抖音/快手/B站）',
                () => _navigateTo('/videos'),
              ),
              tile(
                Icons.fiber_manual_record_rounded,
                '后台一键快捷录音',
                () => unawaited(_toggleBackgroundRecord()),
              ),
              tile(
                Icons.camera_alt_outlined,
                '拍照记录',
                () => _navigateTo('/camera'),
              ),
              tile(
                Icons.map_outlined,
                '旅行规划',
                () => _navigateTo('/travel'),
              ),
              const SizedBox(height: 8),
            ],
          ),
        );
      },
    );
  }

  void _showConversationMenu(ChatConversation item) {
    final isPinned = _pinnedIds.contains(item.id);
    showModalBottomSheet<void>(
      context: context,
      showDragHandle: true,
      builder: (sheetContext) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            ListTile(
              leading: Icon(
                isPinned ? Icons.push_pin_outlined : Icons.push_pin_rounded,
              ),
              title: Text(isPinned ? '取消置顶' : '置顶对话'),
              onTap: () {
                Navigator.pop(sheetContext);
                unawaited(_togglePin(item));
              },
            ),
            ListTile(
              leading: Icon(
                Icons.delete_outline_rounded,
                color: Theme.of(sheetContext).colorScheme.error,
              ),
              title: Text(
                '删除对话',
                style: TextStyle(
                  color: Theme.of(sheetContext).colorScheme.error,
                ),
              ),
              onTap: () {
                Navigator.pop(sheetContext);
                unawaited(_delete(item));
              },
            ),
            const SizedBox(height: 8),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final width = MediaQuery.sizeOf(context).width;
    final desktop = width >= 820;
    final drawerWidth = math.min(width * 0.84, 320.0);

    return Scaffold(
      key: _scaffold,
      drawer: desktop
          ? null
          : Drawer(
              width: drawerWidth,
              backgroundColor: Theme.of(context).scaffoldBackgroundColor,
              surfaceTintColor: Colors.transparent,
              shape: const RoundedRectangleBorder(),
              child: _sidebar(inDrawer: true),
            ),
      body: SafeArea(
        child: Row(
          children: [
            if (desktop) ...[
              SizedBox(width: 276, child: _sidebar(inDrawer: false)),
              const VerticalDivider(width: 1),
            ],
            Expanded(
              child: LayoutBuilder(
                builder: (context, constraints) {
                  // 允许透明留白贴出屏幕边界，让放大后的桌宠主体能紧贴手机边缘。
                  final bleed = _robotSize * 0.22;
                  final minX = -bleed;
                  final maxX = math.max(
                    minX,
                    constraints.maxWidth - _robotSize + bleed,
                  );
                  final minY = -bleed;
                  final maxY = math.max(
                    minY,
                    constraints.maxHeight - _robotSize + bleed,
                  );
                  final defaultOffset = Offset(
                    (constraints.maxWidth - _robotSize).clamp(minX, maxX),
                    64.0.clamp(minY, maxY),
                  );
                  final current = _robotOffset ?? defaultOffset;
                  final pos = Offset(
                    current.dx.clamp(minX, maxX),
                    current.dy.clamp(minY, maxY),
                  );
                  return Stack(
                    children: [
                      Column(
                        children: [
                          _topFloatingBar(desktop: desktop),
                          Expanded(child: _thread()),
                          _composer(),
                        ],
                      ),
                      if (_robotVisible)
                        Positioned(
                          left: pos.dx,
                          top: pos.dy,
                          child: CompanionRobotPanel(
                            floating: true,
                            characterId: _characterId,
                            width: _robotSize,
                            height: _robotSize,
                            thinking: _sending,
                            onClose: () =>
                                setState(() => _robotVisible = false),
                            onDrag: (delta) => setState(() {
                              final next = pos + delta;
                              _robotOffset = Offset(
                                next.dx.clamp(minX, maxX),
                                next.dy.clamp(minY, maxY),
                              );
                            }),
                            onScaleStart: () => _scaleStartSize = _robotSize,
                            onScaleUpdate: (scale) =>
                                _updatePetSize(_scaleStartSize * scale),
                            onScaleEnd: () =>
                                _updatePetSize(_robotSize, persist: true),
                          ),
                        ),
                    ],
                  );
                },
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _topFloatingBar({required bool desktop}) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final dark = theme.brightness == Brightness.dark;
    final buttonBg = dark ? const Color(0xff1a272f) : Colors.white;
    final shadowColor = Colors.black.withValues(alpha: dark ? 0.24 : 0.06);

    Widget circleButton({
      required String tooltip,
      required VoidCallback onTap,
      required Widget child,
    }) => Tooltip(
      message: tooltip,
      child: Material(
        color: buttonBg,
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
              color: buttonBg,
              boxShadow: [
                BoxShadow(
                  color: shadowColor,
                  blurRadius: 12,
                  offset: const Offset(0, 3),
                ),
              ],
            ),
            alignment: Alignment.center,
            child: child,
          ),
        ),
      ),
    );

    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 10, 16, 4),
      child: Row(
        children: [
          if (!desktop)
            circleButton(
              tooltip: '对话历史',
              onTap: () {
                _focus.unfocus();
                _scaffold.currentState?.openDrawer();
              },
              child: _TwoLineMenuIcon(color: colors.onSurface),
            )
          else
            const SizedBox(width: 44, height: 44),
          const Spacer(),
        ],
      ),
    );
  }

  Widget _sidebar({required bool inDrawer}) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final dark = theme.brightness == Brightness.dark;
    final bg = theme.scaffoldBackgroundColor;
    final pillBg = dark ? const Color(0xff1a272f) : Colors.white;
    final shadowColor = Colors.black.withValues(alpha: dark ? 0.28 : 0.08);
    final query = _search.text.trim().toLowerCase();

    void closeDrawer() {
      if (inDrawer) _scaffold.currentState?.closeDrawer();
    }

    final filtered = query.isEmpty
        ? _conversations
        : _conversations
              .where((item) => item.title.toLowerCase().contains(query))
              .toList();
    final pinnedConversations = filtered
        .where((item) => _pinnedIds.contains(item.id))
        .toList();
    final visiblePinned = _showAllPinned
        ? pinnedConversations
        : pinnedConversations.take(3).toList();
    final regularConversations = filtered
        .where((item) => !_pinnedIds.contains(item.id))
        .toList();

    Widget navRow({
      required IconData icon,
      required String label,
      required VoidCallback onTap,
      Widget? trailing,
    }) => InkWell(
      borderRadius: BorderRadius.circular(14),
      onTap: onTap,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 11),
        child: Row(
          children: [
            Icon(icon, size: 22, color: colors.onSurface),
            const SizedBox(width: 14),
            Expanded(
              child: Text(
                label,
                style: theme.textTheme.titleMedium?.copyWith(
                  fontWeight: FontWeight.w500,
                  color: colors.onSurface,
                ),
              ),
            ),
            if (trailing != null) trailing,
          ],
        ),
      ),
    );

    Widget chatItemTile(ChatConversation item) {
      final selected = _conversation?.id == item.id;
      return InkWell(
        borderRadius: BorderRadius.circular(12),
        onTap: _busy
            ? null
            : () {
                closeDrawer();
                unawaited(_open(item));
              },
        onLongPress: _busy ? null : () => _showConversationMenu(item),
        child: Container(
          padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 11),
          decoration: BoxDecoration(
            color: selected
                ? colors.secondaryContainer.withValues(alpha: 0.7)
                : Colors.transparent,
            borderRadius: BorderRadius.circular(12),
          ),
          child: Row(
            children: [
              Expanded(
                child: Text(
                  item.title,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: theme.textTheme.bodyLarge?.copyWith(
                    color: colors.onSurface,
                    fontWeight: selected ? FontWeight.w600 : FontWeight.w400,
                  ),
                ),
              ),
              if (selected)
                InkWell(
                  borderRadius: BorderRadius.circular(12),
                  onTap: _busy ? null : () => _showConversationMenu(item),
                  child: Padding(
                    padding: const EdgeInsets.all(2),
                    child: Icon(
                      Icons.more_horiz_rounded,
                      size: 18,
                      color: colors.onSurfaceVariant,
                    ),
                  ),
                ),
            ],
          ),
        ),
      );
    }

    return SafeArea(
      child: Stack(
        children: [
          ListView(
            padding: const EdgeInsets.fromLTRB(16, 18, 16, 96),
            children: [
              if (_searching) ...[
                TextField(
                  controller: _search,
                  autofocus: true,
                  onChanged: (_) => setState(() {}),
                  decoration: InputDecoration(
                    hintText: '搜索聊天记录',
                    prefixIcon: const Icon(Icons.search_rounded, size: 20),
                    suffixIcon: IconButton(
                      tooltip: '关闭搜索',
                      icon: const Icon(Icons.close_rounded, size: 18),
                      onPressed: () => setState(() {
                        _search.clear();
                        _searching = false;
                      }),
                    ),
                    filled: true,
                    fillColor: pillBg,
                    contentPadding: const EdgeInsets.symmetric(vertical: 10),
                    border: OutlineInputBorder(
                      borderRadius: BorderRadius.circular(24),
                      borderSide: BorderSide.none,
                    ),
                  ),
                ),
                const SizedBox(height: 12),
              ],
              navRow(
                icon: Icons.home_outlined,
                label: '主页',
                onTap: () {
                  closeDrawer();
                  _navigateTo('/');
                },
              ),
              navRow(
                icon: Icons.pets_rounded,
                label: _characterId == 'dafeiyu' ? '召唤大肥鱼' : '召唤喵伴',
                onTap: () {
                  closeDrawer();
                  unawaited(_summonPetUnified());
                },
                trailing: TextButton(
                  style: TextButton.styleFrom(
                    visualDensity: VisualDensity.compact,
                    padding: const EdgeInsets.symmetric(horizontal: 8),
                  ),
                  onPressed: () {
                    final next = _characterId == 'dafeiyu'
                        ? 'miaoban'
                        : 'dafeiyu';
                    closeDrawer();
                    unawaited(_summonPetUnified(characterId: next));
                  },
                  child: Text(
                    _characterId == 'dafeiyu' ? '换喵伴' : '换大肥鱼',
                    style: theme.textTheme.labelMedium,
                  ),
                ),
              ),
              navRow(
                icon: Icons.grid_view_rounded,
                label: '更多',
                onTap: () {
                  closeDrawer();
                  _navigateTo('/more');
                },
                trailing: Icon(
                  Icons.chevron_right_rounded,
                  size: 20,
                  color: colors.onSurfaceVariant,
                ),
              ),
              const SizedBox(height: 18),
              Padding(
                padding: const EdgeInsets.symmetric(
                  horizontal: 10,
                  vertical: 6,
                ),
                child: Text(
                  '置顶',
                  style: theme.textTheme.labelMedium?.copyWith(
                    color: colors.onSurfaceVariant,
                    fontWeight: FontWeight.w500,
                  ),
                ),
              ),
              if (pinnedConversations.isNotEmpty) ...[
                ...visiblePinned.map(chatItemTile),
                if (pinnedConversations.length > 3)
                  InkWell(
                    borderRadius: BorderRadius.circular(12),
                    onTap: () =>
                        setState(() => _showAllPinned = !_showAllPinned),
                    child: Padding(
                      padding: const EdgeInsets.symmetric(
                        horizontal: 10,
                        vertical: 10,
                      ),
                      child: Text(
                        _showAllPinned ? '收起' : '查看全部',
                        style: theme.textTheme.bodyMedium?.copyWith(
                          color: colors.onSurfaceVariant,
                        ),
                      ),
                    ),
                  ),
              ] else
                Padding(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 10,
                    vertical: 8,
                  ),
                  child: Text(
                    '长按下方聊天可置顶',
                    style: theme.textTheme.bodyMedium?.copyWith(
                      color: colors.onSurfaceVariant,
                    ),
                  ),
                ),
              const SizedBox(height: 18),
              Padding(
                padding: const EdgeInsets.symmetric(
                  horizontal: 10,
                  vertical: 6,
                ),
                child: Text(
                  '聊天',
                  style: theme.textTheme.labelMedium?.copyWith(
                    color: colors.onSurfaceVariant,
                    fontWeight: FontWeight.w500,
                  ),
                ),
              ),
              if (regularConversations.isEmpty && !_loading)
                Padding(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 10,
                    vertical: 8,
                  ),
                  child: Text(
                    query.isEmpty ? '还没有保存的对话' : '没有匹配的对话',
                    style: theme.textTheme.bodyMedium?.copyWith(
                      color: colors.onSurfaceVariant,
                    ),
                  ),
                )
              else
                ...regularConversations.map(chatItemTile),
            ],
          ),
          // 底部柔和渐隐遮罩 + 悬浮操作栏（仿 GPT 手机端侧栏底部）
          Positioned(
            left: 0,
            right: 0,
            bottom: 0,
            child: IgnorePointer(
              ignoring: false,
              child: Container(
                padding: const EdgeInsets.fromLTRB(16, 28, 16, 14),
                decoration: BoxDecoration(
                  gradient: LinearGradient(
                    begin: Alignment.topCenter,
                    end: Alignment.bottomCenter,
                    colors: [
                      bg.withValues(alpha: 0),
                      bg.withValues(alpha: 0.92),
                      bg,
                    ],
                  ),
                ),
                child: Row(
                  children: [
                    Material(
                      color: colors.primary,
                      borderRadius: BorderRadius.circular(26),
                      elevation: 0,
                      child: InkWell(
                        borderRadius: BorderRadius.circular(26),
                        onTap: _busy || _storageFailed
                            ? null
                            : () {
                                closeDrawer();
                                _newChat();
                              },
                        child: Container(
                          height: 46,
                          padding: const EdgeInsets.symmetric(horizontal: 20),
                          decoration: BoxDecoration(
                            borderRadius: BorderRadius.circular(26),
                            boxShadow: [
                              BoxShadow(
                                color: colors.primary.withValues(alpha: 0.28),
                                blurRadius: 12,
                                offset: const Offset(0, 4),
                              ),
                            ],
                          ),
                          child: Row(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              Icon(
                                Icons.edit_square,
                                size: 18,
                                color: colors.onPrimary,
                              ),
                              const SizedBox(width: 8),
                              Text(
                                '新建',
                                style: theme.textTheme.titleSmall?.copyWith(
                                  color: colors.onPrimary,
                                  fontWeight: FontWeight.w600,
                                ),
                              ),
                            ],
                          ),
                        ),
                      ),
                    ),
                    const Spacer(),
                    Container(
                      height: 46,
                      padding: const EdgeInsets.symmetric(horizontal: 6),
                      decoration: BoxDecoration(
                        color: pillBg,
                        borderRadius: BorderRadius.circular(26),
                        boxShadow: [
                          BoxShadow(
                            color: shadowColor,
                            blurRadius: 12,
                            offset: const Offset(0, 3),
                          ),
                        ],
                      ),
                      child: Row(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          IconButton(
                            tooltip: '搜索对话',
                            icon: Icon(
                              Icons.search_rounded,
                              size: 21,
                              color: colors.onSurface,
                            ),
                            onPressed: () =>
                                setState(() => _searching = !_searching),
                          ),
                          IconButton(
                            tooltip: '设置',
                            icon: Icon(
                              Icons.settings_outlined,
                              size: 21,
                              color: colors.onSurface,
                            ),
                            onPressed: () {
                              closeDrawer();
                              _navigateTo('/device');
                            },
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _thread() {
    if (_loading) return const Center(child: CircularProgressIndicator());
    if (_storageFailed) {
      return Center(
        child: TextButton.icon(
          onPressed: _loadHistory,
          icon: const Icon(Icons.refresh),
          label: const Text('无法读取对话，点击重试'),
        ),
      );
    }
    if (_messages.isEmpty && !_sending && _sendError == null) {
      final now = DateTime.now();
      final greeting = now.hour < 11
          ? '早上好，喵伴'
          : now.hour < 18
          ? '下午好，喵伴'
          : '晚上好，喵伴';
      final subtitle = now.hour < 18 ? '今天在想些什么？' : '今晚在想些什么？';
      final theme = Theme.of(context);
      final colors = theme.colorScheme;
      return Center(
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 32),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Text(
                greeting,
                textAlign: TextAlign.center,
                style: theme.textTheme.headlineSmall?.copyWith(
                  fontWeight: FontWeight.w600,
                  color: colors.onSurface,
                ),
              ),
              const SizedBox(height: 8),
              Text(
                subtitle,
                textAlign: TextAlign.center,
                style: theme.textTheme.titleMedium?.copyWith(
                  fontWeight: FontWeight.w400,
                  color: colors.onSurfaceVariant,
                ),
              ),
            ],
          ),
        ),
      );
    }

    final unanswered =
        _messages.isNotEmpty && _messages.last.role == ChatRole.user;
    final showStatus = _sending || unanswered || _sendError != null;
    return Center(
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 760),
        child: ListView.builder(
          controller: _scroll,
          reverse: false,
          keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 12),
          itemCount: _messages.length + (showStatus ? 1 : 0),
          itemBuilder: (context, index) {
            if (showStatus && index == _messages.length) {
              return _status(canRetry: unanswered);
            }
            return _ChatBubble(message: _messages[index]);
          },
        ),
      ),
    );
  }

  Widget _status({required bool canRetry}) {
    if (_sending) {
      return const Padding(
        padding: EdgeInsets.symmetric(vertical: 12),
        child: Row(
          children: [
            SizedBox(
              width: 16,
              height: 16,
              child: CircularProgressIndicator(strokeWidth: 2),
            ),
            SizedBox(width: 10),
            Text('喵伴正在回应…'),
          ],
        ),
      );
    }
    return Align(
      alignment: Alignment.centerLeft,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            _sendError ?? '这条消息没有收到回复。',
            style: TextStyle(color: Theme.of(context).colorScheme.error),
          ),
          if (canRetry)
            TextButton.icon(
              onPressed: () => _send(retry: true),
              icon: const Icon(Icons.refresh_rounded),
              label: const Text('重试上一条'),
            ),
        ],
      ),
    );
  }

  Widget _composer() {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final dark = theme.brightness == Brightness.dark;
    final capsuleBg = dark ? const Color(0xff1a272f) : Colors.white;
    final shadowColor = Colors.black.withValues(alpha: dark ? 0.28 : 0.07);

    return Center(
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 760),
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 6, 16, 14),
          child: Container(
            padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
            decoration: BoxDecoration(
              color: capsuleBg,
              borderRadius: BorderRadius.circular(30),
              boxShadow: [
                BoxShadow(
                  color: shadowColor,
                  blurRadius: 16,
                  offset: const Offset(0, 4),
                ),
              ],
            ),
            child: ValueListenableBuilder<TextEditingValue>(
              valueListenable: _input,
              builder: (context, value, _) {
                final hasText = value.text.trim().isNotEmpty;
                return Row(
                  crossAxisAlignment: CrossAxisAlignment.end,
                  children: [
                    IconButton(
                      tooltip: '更多工具',
                      onPressed: _loading || _storageFailed
                          ? null
                          : _showQuickActionsSheet,
                      icon: Icon(
                        Icons.add_rounded,
                        size: 24,
                        color: colors.onSurface,
                      ),
                    ),
                    Expanded(
                      child: TextField(
                        controller: _input,
                        focusNode: _focus,
                        enabled: !_loading && !_storageFailed,
                        minLines: 1,
                        maxLines:
                            MediaQuery.viewInsetsOf(context).bottom > 0 &&
                                _robotVisible
                            ? 2
                            : 4,
                        maxLength: 2000,
                        textAlign: hasText ? TextAlign.start : TextAlign.center,
                        textCapitalization: TextCapitalization.sentences,
                        textInputAction: TextInputAction.newline,
                        decoration: InputDecoration(
                          hintText: '询问 喵伴',
                          hintStyle: theme.textTheme.bodyLarge?.copyWith(
                            color: colors.onSurfaceVariant,
                          ),
                          counterText: '',
                          filled: false,
                          border: InputBorder.none,
                          enabledBorder: InputBorder.none,
                          focusedBorder: InputBorder.none,
                          contentPadding: const EdgeInsets.symmetric(
                            horizontal: 4,
                            vertical: 12,
                          ),
                        ),
                      ),
                    ),
                    if (hasText)
                      Padding(
                        padding: const EdgeInsets.only(bottom: 2),
                        child: IconButton.filled(
                          tooltip: '发送消息',
                          style: IconButton.styleFrom(
                            minimumSize: const Size(38, 38),
                            padding: EdgeInsets.zero,
                          ),
                          onPressed: _busy || _storageFailed
                              ? null
                              : () => _send(),
                          icon: const Icon(
                            Icons.arrow_upward_rounded,
                            size: 20,
                          ),
                        ),
                      )
                    else
                      IconButton(
                        tooltip: '语音输入',
                        onPressed: _loading || _storageFailed
                            ? null
                            : () => _navigateTo('/assistant?record=1'),
                        icon: Icon(
                          Icons.mic_none_rounded,
                          size: 23,
                          color: colors.onSurface,
                        ),
                      ),
                  ],
                );
              },
            ),
          ),
        ),
      ),
    );
  }
}

class _TwoLineMenuIcon extends StatelessWidget {
  const _TwoLineMenuIcon({required this.color});

  final Color color;

  @override
  Widget build(BuildContext context) => SizedBox(
    width: 18,
    height: 14,
    child: Column(
      mainAxisAlignment: MainAxisAlignment.center,
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Container(
          width: 18,
          height: 2,
          decoration: BoxDecoration(
            color: color,
            borderRadius: BorderRadius.circular(2),
          ),
        ),
        const SizedBox(height: 5),
        Container(
          width: 12,
          height: 2,
          decoration: BoxDecoration(
            color: color,
            borderRadius: BorderRadius.circular(2),
          ),
        ),
      ],
    ),
  );
}

class _ChatBubble extends StatelessWidget {
  const _ChatBubble({required this.message});

  final ChatMessage message;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final fromUser = message.role == ChatRole.user;
    final text = SelectableText(
      message.text,
      style: theme.textTheme.bodyLarge?.copyWith(
        color: fromUser ? colors.onPrimaryContainer : colors.onSurface,
        height: 1.5,
      ),
    );
    return Padding(
      padding: const EdgeInsets.only(bottom: 16),
      child: fromUser
          ? Align(
              alignment: Alignment.centerRight,
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 540),
                child: DecoratedBox(
                  decoration: BoxDecoration(
                    color: colors.primaryContainer,
                    borderRadius: BorderRadius.circular(20),
                  ),
                  child: Padding(
                    padding: const EdgeInsets.all(13),
                    child: text,
                  ),
                ),
              ),
            )
          : Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Icon(Icons.pets_rounded, size: 19, color: colors.primary),
                    const SizedBox(width: 7),
                    Text('喵伴', style: theme.textTheme.titleSmall),
                  ],
                ),
                const SizedBox(height: 8),
                text,
                Wrap(
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    IconButton(
                      tooltip: '复制回复',
                      onPressed: () async {
                        await Clipboard.setData(
                          ClipboardData(text: message.text),
                        );
                        if (context.mounted) {
                          ScaffoldMessenger.of(context).showSnackBar(
                            const SnackBar(content: Text('已复制回复')),
                          );
                        }
                      },
                      icon: const Icon(Icons.content_copy_outlined, size: 17),
                    ),
                    if (message.jobId != null)
                      TextButton.icon(
                        onPressed: () => context.push('/agent-jobs'),
                        icon: const Icon(Icons.receipt_long_outlined, size: 18),
                        label: const Text('查看任务进度'),
                      ),
                  ],
                ),
              ],
            ),
    );
  }
}
