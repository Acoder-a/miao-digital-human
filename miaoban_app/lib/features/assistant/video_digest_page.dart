import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../app/app_controller.dart';
import '../../services/api/backend_service.dart';

/// 刷视频精华整理（抖音/快手/B站）+ AI 对你的画像 + 后台快捷录音管理。
class VideoDigestPage extends StatefulWidget {
  const VideoDigestPage({super.key, this.initialShareText});

  final String? initialShareText;

  @override
  State<VideoDigestPage> createState() => _VideoDigestPageState();
}

class _VideoDigestPageState extends State<VideoDigestPage> {
  static const _quickRecord = MethodChannel('cn.miaoban/quick_record');
  final _shareCtrl = TextEditingController();
  final _notesCtrl = TextEditingController();

  List<Map<String, dynamic>> _digests = [];
  Map<String, dynamic>? _persona;
  List<Map<String, dynamic>> _recordings = [];
  bool _recording = false;
  bool _volumeHotkey = true;
  bool _loading = true;
  bool _submitting = false;

  @override
  void initState() {
    super.initState();
    if (widget.initialShareText != null &&
        widget.initialShareText!.trim().isNotEmpty) {
      _shareCtrl.text = widget.initialShareText!.trim();
    }
    unawaited(_refreshAll());
  }

  @override
  void dispose() {
    _shareCtrl.dispose();
    _notesCtrl.dispose();
    super.dispose();
  }

  Future<void> _refreshAll() async {
    setState(() => _loading = true);
    await Future.wait([_loadNativeState(), _loadBackendData()]);
    if (mounted) setState(() => _loading = false);
  }

  Future<void> _loadNativeState() async {
    try {
      final status = await _quickRecord.invokeMapMethod<String, dynamic>(
        'status',
      );
      final list = await _quickRecord.invokeListMethod<dynamic>(
        'listRecordings',
      );
      final shared = await _quickRecord.invokeMethod<String>(
        'consumeSharedText',
      );
      if (!mounted) return;
      setState(() {
        _recording = status?['recording'] == true;
        _volumeHotkey = status?['volume_hotkey'] != false;
        _recordings = (list ?? const [])
            .whereType<Map>()
            .map((e) => Map<String, dynamic>.from(e))
            .toList();
        if (shared != null &&
            shared.trim().isNotEmpty &&
            _shareCtrl.text.trim().isEmpty) {
          _shareCtrl.text = shared.trim();
        }
      });
    } catch (_) {}
  }

  Future<void> _loadBackendData() async {
    final app = AppScope.of(context);
    final ai = await app.ensureAi();
    if (ai == null || !mounted) return;
    try {
      final results = await Future.wait([
        ai.listVideoDigests(),
        ai.personaProfile(),
      ]);
      if (!mounted) return;
      final digestsRaw = results[0]['digests'];
      setState(() {
        _digests = digestsRaw is List
            ? digestsRaw
                  .whereType<Map>()
                  .map((e) => Map<String, dynamic>.from(e))
                  .toList()
            : [];
        _persona = results[1];
      });
    } catch (_) {}
  }

  Future<void> _submitDigest() async {
    final raw = _shareCtrl.text.trim();
    if (raw.isEmpty || _submitting) return;
    setState(() => _submitting = true);
    try {
      final app = AppScope.of(context);
      final ai = await app.ensureAi();
      if (ai == null) throw StateError(app.aiUnavailableMessage);
      final created = await ai.createVideoDigest(
        rawText: raw,
        notes: _notesCtrl.text.trim(),
      );
      if (!mounted) return;
      _shareCtrl.clear();
      _notesCtrl.clear();
      setState(() => _digests = [created, ..._digests]);
      unawaited(_loadBackendData());
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('已提炼视频精华并更新你的兴趣画像')),
      );
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text(BackendService.explain(e))),
        );
      }
    } finally {
      if (mounted) setState(() => _submitting = false);
    }
  }

  Future<void> _toggleQuickRecord() async {
    try {
      await _quickRecord.invokeMethod('toggle');
      await Future<void>.delayed(const Duration(milliseconds: 250));
      await _loadNativeState();
    } catch (_) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('当前设备不支持后台快捷录音')),
        );
      }
    }
  }

  Future<void> _setVolumeHotkey(bool enabled) async {
    setState(() => _volumeHotkey = enabled);
    try {
      await _quickRecord.invokeMethod('setVolumeHotkey', {'enabled': enabled});
    } catch (_) {}
  }

  String _platformLabel(String p) => switch (p) {
    'bilibili' => 'B 站',
    'douyin' => '抖音',
    'kuaishou' => '快手',
    'xiaohongshu' => '小红书',
    _ => '视频',
  };

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colors = theme.colorScheme;
    final interests = (_persona?['interests'] as List? ?? const [])
        .whereType<Map>()
        .toList();
    final facts = (_persona?['facts'] as List? ?? const [])
        .whereType<Map>()
        .toList();

    return Scaffold(
      appBar: AppBar(
        title: const Text('视频精华 · 画像与快捷键'),
        actions: [
          IconButton(
            tooltip: '刷新',
            onPressed: _refreshAll,
            icon: const Icon(Icons.refresh_rounded),
          ),
        ],
      ),
      body: RefreshIndicator(
        onRefresh: _refreshAll,
        child: ListView(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 28),
          children: [
            // 1. 后台快捷录音控制卡
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        Icon(
                          _recording
                              ? Icons.radio_button_checked
                              : Icons.mic_none_rounded,
                          color: _recording ? colors.error : colors.primary,
                        ),
                        const SizedBox(width: 8),
                        Expanded(
                          child: Text(
                            '后台录音快捷键',
                            style: theme.textTheme.titleMedium?.copyWith(
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                        ),
                        FilledButton.tonalIcon(
                          onPressed: _toggleQuickRecord,
                          icon: Icon(
                            _recording
                                ? Icons.stop_rounded
                                : Icons.fiber_manual_record_rounded,
                            size: 18,
                          ),
                          label: Text(_recording ? '停止保存' : '立即开录'),
                        ),
                      ],
                    ),
                    const SizedBox(height: 8),
                    SwitchListTile.adaptive(
                      contentPadding: EdgeInsets.zero,
                      title: const Text('双击音量下键一键录音'),
                      subtitle: const Text('也可在系统下拉通知栏添加“快捷录音”磁贴，随时后台开录'),
                      value: _volumeHotkey,
                      onChanged: _setVolumeHotkey,
                    ),
                    if (_recordings.isNotEmpty) ...[
                      const Divider(height: 16),
                      Text(
                        '最近快捷录音（${_recordings.length} 条）',
                        style: theme.textTheme.labelMedium?.copyWith(
                          color: colors.onSurfaceVariant,
                        ),
                      ),
                      const SizedBox(height: 6),
                      ..._recordings.take(3).map(
                        (item) => Padding(
                          padding: const EdgeInsets.symmetric(vertical: 2),
                          child: Text(
                            '• ${item['name']}',
                            style: theme.textTheme.bodySmall,
                          ),
                        ),
                      ),
                    ],
                  ],
                ),
              ),
            ),
            const SizedBox(height: 10),

            // 2. 抖音 / 快手 / B站 高质量视频收录整理
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      '收录高质量视频（抖音 / 快手 / B 站）',
                      style: theme.textTheme.titleMedium?.copyWith(
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                    const SizedBox(height: 6),
                    Text(
                      '刷到干货视频可直接点系统“分享 → 喵伴”，或粘贴分享口令/链接，AI 会自动提炼要点并记住你的兴趣。',
                      style: theme.textTheme.bodySmall?.copyWith(
                        color: colors.onSurfaceVariant,
                      ),
                    ),
                    const SizedBox(height: 12),
                    TextField(
                      controller: _shareCtrl,
                      maxLines: 3,
                      minLines: 2,
                      decoration: const InputDecoration(
                        hintText: '粘贴抖音 / 快手 / B 站分享文案或链接…',
                      ),
                    ),
                    const SizedBox(height: 8),
                    TextField(
                      controller: _notesCtrl,
                      decoration: const InputDecoration(
                        hintText: '可选：补充一句你觉得最有用的地方',
                      ),
                    ),
                    const SizedBox(height: 12),
                    SizedBox(
                      width: double.infinity,
                      child: FilledButton.icon(
                        onPressed: _submitting ? null : _submitDigest,
                        icon: _submitting
                            ? const SizedBox.square(
                                dimension: 16,
                                child: CircularProgressIndicator(
                                  strokeWidth: 2,
                                ),
                              )
                            : const Icon(Icons.auto_awesome_rounded),
                        label: Text(_submitting ? '正在提炼精华…' : 'AI 提炼并归档'),
                      ),
                    ),
                  ],
                ),
              ),
            ),
            const SizedBox(height: 10),

            // 3. AI 对你的风格与兴趣画像
            if (_persona != null) ...[
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(16),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        'AI 对你的了解（越聊越像你）',
                        style: theme.textTheme.titleMedium?.copyWith(
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                      const SizedBox(height: 8),
                      Text(
                        '已学习 ${_persona!['turn_count'] ?? 0} 轮表达 · '
                        '节奏：${_persona!['rhythm'] ?? '自然松弛'} · '
                        '语气：${_persona!['vibe'] ?? '口语化'}',
                        style: theme.textTheme.bodyMedium,
                      ),
                      if (interests.isNotEmpty) ...[
                        const SizedBox(height: 10),
                        Wrap(
                          spacing: 8,
                          runSpacing: 6,
                          children: interests.take(8).map((item) {
                            return Chip(
                              label: Text('${item['topic']}'),
                              visualDensity: VisualDensity.compact,
                            );
                          }).toList(),
                        ),
                      ],
                      if (facts.isNotEmpty) ...[
                        const SizedBox(height: 10),
                        ...facts.take(6).map((fact) {
                          return ListTile(
                            dense: true,
                            contentPadding: EdgeInsets.zero,
                            title: Text('${fact['content']}'),
                            trailing: IconButton(
                              tooltip: '忘记这条',
                              icon: const Icon(Icons.close_rounded, size: 18),
                              onPressed: () async {
                                final ai = await AppScope.of(context).ensureAi();
                                if (ai == null) return;
                                await ai.deletePersonaFact(fact['id'] as int);
                                unawaited(_loadBackendData());
                              },
                            ),
                          );
                        }),
                      ],
                    ],
                  ),
                ),
              ),
              const SizedBox(height: 10),
            ],

            // 4. 已整理的高质量视频卡片列表
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 8, horizontal: 4),
              child: Text(
                '已整理的高质量视频（${_digests.length}）',
                style: theme.textTheme.titleSmall?.copyWith(
                  color: colors.onSurfaceVariant,
                ),
              ),
            ),
            if (_loading && _digests.isEmpty)
              const Padding(
                padding: EdgeInsets.all(24),
                child: Center(child: CircularProgressIndicator()),
              )
            else if (_digests.isEmpty)
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(20),
                  child: Text(
                    '还没有收录视频。刷抖音/快手/B 站看到干货时，直接分享或粘贴到这里，AI 会帮你整理成知识卡片。',
                    style: theme.textTheme.bodyMedium?.copyWith(
                      color: colors.onSurfaceVariant,
                    ),
                  ),
                ),
              )
            else
              ..._digests.map((item) {
                final points = (item['key_points'] as List? ?? const [])
                    .map((e) => e.toString())
                    .toList();
                final tags = (item['tags'] as List? ?? const [])
                    .map((e) => e.toString())
                    .toList();
                return Card(
                  child: Padding(
                    padding: const EdgeInsets.all(16),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Row(
                          children: [
                            Container(
                              padding: const EdgeInsets.symmetric(
                                horizontal: 8,
                                vertical: 3,
                              ),
                              decoration: BoxDecoration(
                                color: colors.primaryContainer,
                                borderRadius: BorderRadius.circular(8),
                              ),
                              child: Text(
                                '${_platformLabel('${item['platform']}')} · ${item['quality_score'] ?? 8}分',
                                style: theme.textTheme.labelSmall?.copyWith(
                                  color: colors.onPrimaryContainer,
                                ),
                              ),
                            ),
                            const Spacer(),
                            IconButton(
                              tooltip: '删除',
                              icon: const Icon(
                                Icons.delete_outline_rounded,
                                size: 19,
                              ),
                              onPressed: () async {
                                final ai = await AppScope.of(context).ensureAi();
                                if (ai == null) return;
                                await ai.deleteVideoDigest('${item['id']}');
                                setState(
                                  () => _digests.removeWhere(
                                    (d) => d['id'] == item['id'],
                                  ),
                                );
                              },
                            ),
                          ],
                        ),
                        const SizedBox(height: 6),
                        Text(
                          '${item['title'] ?? ''}',
                          style: theme.textTheme.titleMedium?.copyWith(
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                        const SizedBox(height: 6),
                        Text(
                          '${item['summary'] ?? ''}',
                          style: theme.textTheme.bodyMedium,
                        ),
                        if (points.isNotEmpty) ...[
                          const SizedBox(height: 8),
                          ...points.map(
                            (pt) => Padding(
                              padding: const EdgeInsets.only(bottom: 4),
                              child: Text(
                                '• $pt',
                                style: theme.textTheme.bodySmall?.copyWith(
                                  color: colors.onSurfaceVariant,
                                ),
                              ),
                            ),
                          ),
                        ],
                        if (tags.isNotEmpty) ...[
                          const SizedBox(height: 8),
                          Wrap(
                            spacing: 6,
                            runSpacing: 4,
                            children: tags
                                .map(
                                  (t) => Chip(
                                    label: Text('#$t'),
                                    visualDensity: VisualDensity.compact,
                                  ),
                                )
                                .toList(),
                          ),
                        ],
                      ],
                    ),
                  ),
                );
              }),
          ],
        ),
      ),
    );
  }
}
