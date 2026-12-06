import 'dart:async';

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
  final _focus = FocusNode();
  final _scroll = ScrollController();
  late final _history = CompanionChatHistory(
    widget.app.db.db,
    accountId: widget.account,
  );

  List<ChatConversation> _conversations = [];
  List<ChatMessage> _messages = [];
  ChatConversation? _conversation;
  bool _loading = true;
  bool _sending = false;
  bool _robotVisible = false;
  bool _storageFailed = false;
  String? _sendError;

  bool get _sameAccount =>
      widget.app.isAuthenticated && widget.app.username == widget.account;
  bool get _active => mounted && _sameAccount;
  bool get _busy => _loading || _sending;

  @override
  void initState() {
    super.initState();
    unawaited(_loadHistory());
  }

  @override
  void dispose() {
    _input.dispose();
    _focus.dispose();
    _scroll.dispose();
    super.dispose();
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
    if (_active && _scroll.hasClients) _scroll.jumpTo(0);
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

  @override
  Widget build(BuildContext context) {
    final width = MediaQuery.sizeOf(context).width;
    final desktop = width >= 820;
    final robotBesideChat = width >= 1120;
    final robot = _robotVisible
        ? CompanionRobotPanel(
            onClose: () => setState(() => _robotVisible = false),
            thinking: _sending,
          )
        : null;
    return Scaffold(
      key: _scaffold,
      drawer: desktop ? null : Drawer(child: _sidebar(inDrawer: true)),
      appBar: AppBar(
        leading: IconButton(
          tooltip: '返回首页',
          icon: const BackButtonIcon(),
          onPressed: () {
            if (context.canPop()) {
              context.pop();
            } else {
              context.go('/');
            }
          },
        ),
        title: const Text('和喵伴对话', overflow: TextOverflow.ellipsis),
        actions: [
          if (!desktop)
            IconButton(
              tooltip: '对话历史',
              icon: const Icon(Icons.history_rounded),
              onPressed: () {
                _focus.unfocus();
                _scaffold.currentState?.openDrawer();
              },
            ),
          Padding(
            padding: const EdgeInsets.only(right: 6),
            child: TextButton.icon(
              onPressed: () {
                if (!_robotVisible) _focus.unfocus();
                setState(() => _robotVisible = !_robotVisible);
              },
              icon: Icon(_robotVisible ? Icons.expand_less : Icons.view_in_ar),
              label: Text(_robotVisible ? '收起喵伴' : '召唤喵伴'),
            ),
          ),
        ],
      ),
      body: SafeArea(
        top: false,
        child: Row(
          children: [
            if (desktop) ...[
              SizedBox(width: 244, child: _sidebar(inDrawer: false)),
              const VerticalDivider(width: 1),
            ],
            Expanded(
              child: LayoutBuilder(
                builder: (context, constraints) => Column(
                  children: [
                    if (robot != null && !robotBesideChat)
                      Offstage(
                        offstage: constraints.maxHeight < 390,
                        child: robot,
                      ),
                    Expanded(child: _thread()),
                    _composer(),
                  ],
                ),
              ),
            ),
            if (robot != null && robotBesideChat) ...[
              const VerticalDivider(width: 1),
              SizedBox(
                width: 304,
                child: Align(alignment: Alignment.topCenter, child: robot),
              ),
            ],
          ],
        ),
      ),
    );
  }

  Widget _sidebar({required bool inDrawer}) {
    void closeDrawer() {
      if (inDrawer) _scaffold.currentState?.closeDrawer();
    }

    return SafeArea(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(14, 16, 14, 12),
            child: OutlinedButton.icon(
              onPressed: _busy || _storageFailed
                  ? null
                  : () {
                      closeDrawer();
                      _newChat();
                    },
              icon: const Icon(Icons.edit_square),
              label: const Text('新对话'),
            ),
          ),
          const Padding(
            padding: EdgeInsets.fromLTRB(18, 4, 18, 8),
            child: Text('对话历史'),
          ),
          if (_conversations.isEmpty && !_loading)
            const Padding(
              padding: EdgeInsets.symmetric(horizontal: 18, vertical: 8),
              child: Text('还没有保存的对话'),
            ),
          Expanded(
            child: ListView.builder(
              padding: const EdgeInsets.symmetric(horizontal: 8),
              itemCount: _conversations.length,
              itemBuilder: (context, index) {
                final item = _conversations[index];
                return ListTile(
                  dense: true,
                  shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(14),
                  ),
                  selected: _conversation?.id == item.id,
                  selectedTileColor: Theme.of(context)
                      .colorScheme
                      .secondaryContainer,
                  title: Text(
                    item.title,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                  ),
                  subtitle: Text(
                    MaterialLocalizations.of(context)
                        .formatShortDate(item.updatedAt.toLocal()),
                  ),
                  onTap: _busy
                      ? null
                      : () {
                          closeDrawer();
                          unawaited(_open(item));
                        },
                  trailing: PopupMenuButton<String>(
                    enabled: !_busy,
                    tooltip: '更多对话操作',
                    onSelected: (_) => unawaited(_delete(item)),
                    itemBuilder: (_) => const [
                      PopupMenuItem(value: 'delete', child: Text('删除对话')),
                    ],
                  ),
                );
              },
            ),
          ),
          ListTile(
            leading: const Icon(Icons.receipt_long_outlined),
            title: const Text('任务中心'),
            onTap: () {
              closeDrawer();
              context.push('/agent-jobs');
            },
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
      return Center(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(24),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              CircleAvatar(
                radius: 28,
                backgroundColor: Theme.of(context).colorScheme.primaryContainer,
                foregroundColor: Theme.of(context)
                    .colorScheme
                    .onPrimaryContainer,
                child: const Icon(Icons.pets_rounded, size: 28),
              ),
              const SizedBox(height: 18),
              Text(
                '今天想聊些什么？',
                style: Theme.of(context).textTheme.headlineSmall,
              ),
              const SizedBox(height: 14),
              ActionChip(
                label: const Text('帮我想想毕设演示怎么开场'),
                onPressed: () {
                  const prompt = '帮我想想毕设演示怎么开场。';
                  _input.value = TextEditingValue(
                    text: prompt,
                    selection: TextSelection.collapsed(offset: prompt.length),
                  );
                  _focus.requestFocus();
                },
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
          reverse: true,
          keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
          padding: const EdgeInsets.fromLTRB(16, 16, 16, 12),
          itemCount: _messages.length + (showStatus ? 1 : 0),
          itemBuilder: (context, index) {
            if (showStatus && index == 0) {
              return _status(canRetry: unanswered);
            }
            final offset = index - (showStatus ? 1 : 0);
            return _ChatBubble(
              message: _messages[_messages.length - 1 - offset],
            );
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

  Widget _composer() => Center(
    child: ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: 760),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(12, 8, 12, 12),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.end,
          children: [
            Expanded(
              child: TextField(
                controller: _input,
                focusNode: _focus,
                enabled: !_loading && !_storageFailed,
                minLines: 1,
                maxLines:
                    MediaQuery.viewInsetsOf(context).bottom > 0 && _robotVisible
                    ? 2
                    : 4,
                maxLength: 2000,
                textCapitalization: TextCapitalization.sentences,
                textInputAction: TextInputAction.newline,
                decoration: const InputDecoration(
                  hintText: '发消息给喵伴',
                  counterText: '',
                ),
              ),
            ),
            const SizedBox(width: 8),
            ValueListenableBuilder<TextEditingValue>(
              valueListenable: _input,
              builder: (context, value, _) => IconButton.filled(
                tooltip: '发送消息',
                onPressed: _busy || _storageFailed || value.text.trim().isEmpty
                    ? null
                    : () => _send(),
                icon: const Icon(Icons.arrow_upward_rounded),
              ),
            ),
          ],
        ),
      ),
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
