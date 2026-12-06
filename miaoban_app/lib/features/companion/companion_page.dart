import 'dart:async';
import 'dart:io';

import 'package:file_picker/file_picker.dart';
import 'package:camera/camera.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:go_router/go_router.dart';
import 'package:image_picker/image_picker.dart';
import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';
import 'package:video_player/video_player.dart';

import '../../services/media/audio_service.dart';

import '../../app/app_controller.dart';
import '../../services/api/backend_service.dart';
import '../../services/realtime/livetalking_client.dart';
import 'realtime_companion_call_page.dart';

class CompanionPage extends StatefulWidget {
  const CompanionPage({super.key});

  @override
  State<CompanionPage> createState() => _CompanionPageState();
}

class _CompanionPageState extends State<CompanionPage> {
  BackendService? service;
  Map<String, dynamic>? capabilities;
  List<Map<String, dynamic>> profiles = [];
  bool loading = true;
  String? error;
  String defaultVoice = 'longanlingxin_v3.1';
  Timer? profileRefresh;
  bool refreshingProfiles = false;
  bool savingPersonality = false;
  final Map<String, String> avatarTaskStates = {};
  final Map<String, int> avatarTaskProgress = {};

  Future<void> _selectPersonality(String id) async {
    if (savingPersonality || service == null) return;
    setState(() => savingPersonality = true);
    try {
      await service!.setCompanionPersonality(id);
      if (mounted) setState(() => capabilities?['personality'] = id);
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(BackendService.explain(e))));
      }
    } finally {
      if (mounted) setState(() => savingPersonality = false);
    }
  }

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => _load());
    profileRefresh = Timer.periodic(const Duration(seconds: 6), (_) async {
      if (!mounted ||
          refreshingProfiles ||
          service == null ||
          !profiles.any(
            (e) =>
                e['avatar_state'] == 'pending' || e['clone_state'] == 'pending',
          )) {
        return;
      }
      refreshingProfiles = true;
      try {
        final updated = await service!.companionProfiles();
        if (mounted) setState(() => profiles = updated);
      } catch (_) {
        // 刷新失败时保留已有卡片，用户仍可手动重试。
      } finally {
        refreshingProfiles = false;
      }
    });
  }

  @override
  void dispose() {
    profileRefresh?.cancel();
    super.dispose();
  }

  Future<void> _load() async {
    if (!mounted) return;
    setState(() {
      loading = true;
      error = null;
    });
    try {
      final connection = await AppScope.of(context).ensureAi(force: true);
      if (connection == null) throw StateError('陪伴服务暂不可用，请检查网络后重试');
      final result = await Future.wait<dynamic>([
        connection.companionCapabilities(),
        connection.companionProfiles(),
      ]);
      if (!mounted) return;
      setState(() {
        service = connection;
        capabilities = result[0] as Map<String, dynamic>;
        profiles = result[1] as List<Map<String, dynamic>>;
      });
    } catch (e) {
      if (mounted) setState(() => error = BackendService.explain(e));
    } finally {
      if (mounted) setState(() => loading = false);
    }
  }

  Future<void> _create() async {
    final result = await showModalBottomSheet<bool>(
      context: context,
      isScrollControlled: true,
      useSafeArea: true,
      builder: (_) => CreateCompanionProfileSheet(
        service: service!,
        capabilities: capabilities!,
      ),
    );
    if (result == true) await _load();
  }

  Future<void> _memories(Map<String, dynamic> profile) async {
    final id = profile['id'] as String;
    try {
      var items = await service!.companionMemories(id);
      if (!mounted) return;
      await showModalBottomSheet<void>(
        context: context,
        isScrollControlled: true,
        useSafeArea: true,
        builder: (sheetContext) => StatefulBuilder(
          builder: (context, update) => Padding(
            padding: const EdgeInsets.all(20),
            child: SizedBox(
              height: MediaQuery.sizeOf(context).height * 0.6,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    '${profile['name']}的通话记忆',
                    style: Theme.of(context).textTheme.titleLarge,
                  ),
                  const SizedBox(height: 8),
                  const Text('只在与这个人物通话时使用。删除后不再用于后续对话；删除人物可清除全部通话资料。'),
                  const SizedBox(height: 12),
                  Expanded(
                    child: items.isEmpty
                        ? const Center(child: Text('还没有留下通话记忆'))
                        : ListView.builder(
                            itemCount: items.length,
                            itemBuilder: (_, index) {
                              final item = items[index];
                              return Card(
                                child: ListTile(
                                  title: Text('${item['content']}'),
                                  trailing: IconButton(
                                    tooltip: '删除这条记忆',
                                    icon: const Icon(Icons.delete_outline),
                                    onPressed: () async {
                                      await service!.deleteCompanionMemory(
                                        id,
                                        item['id'] as String,
                                      );
                                      items = await service!.companionMemories(
                                        id,
                                      );
                                      update(() {});
                                    },
                                  ),
                                ),
                              );
                            },
                          ),
                  ),
                ],
              ),
            ),
          ),
        ),
      );
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(BackendService.explain(e))));
      }
    }
  }

  Future<void> _delete(Map<String, dynamic> profile) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('删除陪伴人物？'),
        content: const Text('此人物的声音、照片、动漫形象、通话和长期记忆都会删除。'),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('取消'),
          ),
          TextButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('删除'),
          ),
        ],
      ),
    );
    if (confirmed != true) return;
    try {
      final profileId = profile['id'] as String;
      await service!.deleteCompanionProfile(profileId);
      final documents = await getApplicationDocumentsDirectory();
      for (final extension in const ['.mp4', '.mov']) {
        try {
          await File(
            p.join(
              documents.path,
              'digital_human_videos',
              '$profileId$extension',
            ),
          ).delete();
        } on FileSystemException {
          // 删除档案时，本机副本可能已经被系统清理。
        }
      }
      await _load();
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(BackendService.explain(e))));
      }
    }
  }

  Future<void> _retryAvatar(Map<String, dynamic> profile) async {
    try {
      await service!.retryCompanionAvatar(profile['id'] as String);
      await _load();
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(BackendService.explain(e))));
      }
    }
  }

  Future<void> _prepareLiveTalkingAvatar(
    Map<String, dynamic> profile, {
    bool force = false,
  }) async {
    final profileId = '${profile['id']}';
    if (avatarTaskStates[profileId] == 'running') return;
    final prefs = AppScope.of(context).prefs;
    final endpoint =
        prefs.getString('livetalking_endpoint')?.trim().isNotEmpty == true
        ? prefs.getString('livetalking_endpoint')!.trim()
        : (kDefaultLiveTalkingEndpoint.isNotEmpty
              ? kDefaultLiveTalkingEndpoint
              : 'http://127.0.0.1:8010');
    final client = LiveTalkingClient(endpoint);
    setState(() {
      avatarTaskStates[profileId] = 'running';
      avatarTaskProgress[profileId] = 0;
    });
    try {
      await client.checkReachable();
      final ready = !force && await client.isAvatarReady(profileId);
      if (ready) {
        if (mounted) setState(() => avatarTaskStates[profileId] = 'completed');
        return;
      }
      var video = await LiveTalkingClient.savedVideo(profileId);
      if (video == null) {
        final temp = await getTemporaryDirectory();
        video = File(p.join(temp.path, 'miaoban-livetalking-$profileId.mp4'));
        await service!.downloadCompanionVideo(profileId, video.path);
      }
      await client.prepareAvatar(
        profileId,
        video,
        force: force,
        onProgress: (state, progress) {
          if (!mounted) return;
          setState(() {
            avatarTaskStates[profileId] = state;
            avatarTaskProgress[profileId] = progress;
          });
        },
      );
      if (mounted) {
        setState(() {
          avatarTaskStates[profileId] = 'completed';
          avatarTaskProgress[profileId] = 100;
        });
      }
    } catch (e) {
      if (mounted) setState(() => avatarTaskStates[profileId] = 'failed');
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('数字人生成失败：${BackendService.explain(e)}')),
        );
      }
    } finally {
      await client.dispose();
    }
  }

  Future<void> _previewPersonVideo(Map<String, dynamic> profile) async {
    final profileId = '${profile['id']}';
    VideoPlayerController? controller;
    try {
      var video = await LiveTalkingClient.savedVideo(profileId);
      if (video == null) {
        final temp = await getTemporaryDirectory();
        video = File(p.join(temp.path, 'miaoban-preview-$profileId.mp4'));
        await service!.downloadCompanionVideo(profileId, video.path);
      }
      final player = VideoPlayerController.file(video);
      controller = player;
      await player.initialize();
      await player.setLooping(true);
      await player.play();
      if (!mounted) return;
      await showDialog<void>(
        context: context,
        builder: (dialogContext) => AlertDialog(
          title: Text('${profile['name']} · 人物视频'),
          content: SizedBox(
            width: 360,
            child: AspectRatio(
              aspectRatio: player.value.aspectRatio,
              child: VideoPlayer(player),
            ),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(dialogContext),
              child: const Text('关闭'),
            ),
          ],
        ),
      );
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('人物视频无法预览：${BackendService.explain(e)}')),
        );
      }
    } finally {
      await controller?.dispose();
    }
  }

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final voices = (capabilities?['voices'] as List?)?.cast<Map>() ?? [];
    // 本机数字人无需等待无 GPU 云服务器的推理状态；创建后人物立即可见。
    final visibleProfiles = profiles;
    return Scaffold(
      appBar: AppBar(title: const Text('语音陪伴')),
      body: loading
          ? const Center(child: CircularProgressIndicator())
          : error != null
          ? Center(
              child: Padding(
                padding: const EdgeInsets.all(24),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    const Icon(Icons.cloud_off_outlined, size: 56),
                    const SizedBox(height: 12),
                    Text(error!, textAlign: TextAlign.center),
                    const SizedBox(height: 12),
                    FilledButton(onPressed: _load, child: const Text('重新连接')),
                  ],
                ),
              ),
            )
          : RefreshIndicator(
              onRefresh: _load,
              child: ListView(
                padding: const EdgeInsets.fromLTRB(20, 8, 20, 28),
                children: [
                  Container(
                    padding: const EdgeInsets.all(24),
                    decoration: BoxDecoration(
                      gradient: LinearGradient(
                        colors: [
                          colors.primaryContainer,
                          colors.tertiaryContainer,
                        ],
                      ),
                      borderRadius: BorderRadius.circular(28),
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        const CircleAvatar(
                          radius: 29,
                          child: Icon(Icons.pets_rounded, size: 30),
                        ),
                        const SizedBox(height: 16),
                        Text(
                          '和喵伴聊一会儿',
                          style: Theme.of(context).textTheme.headlineSmall
                              ?.copyWith(fontWeight: FontWeight.bold),
                        ),
                        const SizedBox(height: 6),
                        const Text('聊日常、倾诉心事，或者问一个问题。\n每次通话会接着上次聊过的话题。'),
                        if ((capabilities?['personalities'] as List? ?? [])
                            .isNotEmpty) ...[
                          const SizedBox(height: 18),
                          const Text(
                            '陪伴性格',
                            style: TextStyle(
                              fontSize: 18,
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                          const SizedBox(height: 6),
                          const Text(
                            '通话和桌宠聊天都会使用这个性格，音色仍可单独选择。性格会影响措辞、语气和问候方式。',
                          ),
                          const SizedBox(height: 8),
                          Wrap(
                            spacing: 7,
                            runSpacing: 7,
                            children: [
                              for (final character
                                  in capabilities!['personalities'] as List)
                                ChoiceChip(
                                  label: Text('${character['name']}'),
                                  selected:
                                      capabilities?['personality'] ==
                                      character['id'],
                                  onSelected: savingPersonality
                                      ? null
                                      : (_) => _selectPersonality(
                                          '${character['id']}',
                                        ),
                                ),
                            ],
                          ),
                          for (final character
                              in capabilities!['personalities'] as List)
                            if (capabilities?['personality'] == character['id'])
                              Padding(
                                padding: const EdgeInsets.only(top: 10),
                                child: Text(
                                  '${character['description']}\n小缺点：${character['flaw']}\n比如：“${character['example']}”',
                                ),
                              ),
                          if (savingPersonality)
                            const Padding(
                              padding: EdgeInsets.only(top: 6),
                              child: LinearProgressIndicator(),
                            ),
                        ],
                        const SizedBox(height: 14),
                        Row(
                          children: [
                            Icon(
                              Icons.record_voice_over_rounded,
                              size: 18,
                              color: colors.onPrimaryContainer,
                            ),
                            const SizedBox(width: 8),
                            const Expanded(child: Text('云端语音音色（接通后喵伴会先问候）')),
                          ],
                        ),
                        const SizedBox(height: 8),
                        Wrap(
                          spacing: 7,
                          runSpacing: 7,
                          children: [
                            for (final item in voices)
                              ChoiceChip(
                                label: Text('${item['name']}'),
                                selected: defaultVoice == item['id'],
                                onSelected: (_) => setState(
                                  () => defaultVoice = item['id'] as String,
                                ),
                              ),
                          ],
                        ),
                        const SizedBox(height: 18),
                        FilledButton.icon(
                          onPressed:
                              capabilities?['speech_ready'] == true &&
                                  capabilities?['chat_ready'] == true
                              ? () => context.push(
                                  '/companion/call/miaoban?voice=$defaultVoice',
                                )
                              : null,
                          icon: const Icon(Icons.call_rounded),
                          label: const Text('呼叫喵伴'),
                        ),
                        if (capabilities?['speech_ready'] != true ||
                            capabilities?['chat_ready'] != true)
                          const Padding(
                            padding: EdgeInsets.only(top: 8),
                            child: Text('语音或对话服务尚未就绪，暂时无法通话。'),
                          ),
                        TextButton.icon(
                          onPressed: () => context.push('/companion/studio'),
                          icon: const Icon(Icons.view_in_ar_outlined),
                          label: const Text('打开 3D 形象实验室'),
                        ),
                        TextButton.icon(
                          onPressed: () =>
                              _memories(const {'id': 'miaoban', 'name': '喵伴'}),
                          icon: const Icon(Icons.history_rounded),
                          label: const Text('查看喵伴记忆'),
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(height: 24),
                  Row(
                    children: [
                      Expanded(
                        child: Text(
                          '我的陪伴人物',
                          style: Theme.of(context).textTheme.titleLarge
                              ?.copyWith(fontWeight: FontWeight.bold),
                        ),
                      ),
                      TextButton.icon(
                        onPressed: _create,
                        icon: const Icon(Icons.person_add_alt_1_outlined),
                        label: const Text('创建人物'),
                      ),
                    ],
                  ),
                  const Text('每个人物有自己的形象、声音和通话记忆。真人声音与照片须经本人授权。'),
                  const SizedBox(height: 8),
                  if (profiles.isEmpty)
                    const Card(
                      child: Padding(
                        padding: EdgeInsets.all(24),
                        child: Text('还没有添加人物。可以先用喵伴的预设声音聊天。'),
                      ),
                    ),
                  for (final profile in visibleProfiles)
                    Card(
                      child: Padding(
                        padding: const EdgeInsets.symmetric(vertical: 8),
                        child: Column(
                          children: [
                            ListTile(
                              leading: _CompanionAvatar(
                                service: service!,
                                profile: profile,
                                radius: 25,
                              ),
                              title: Text('${profile['name']}'),
                              subtitle: Text(
                                '${profile['has_source_video'] == true ? switch (avatarTaskStates['${profile['id']}'] ?? 'idle') {
                                        'completed' => 'LiveTalking 人物已就绪 · ',
                                        'running' || 'pending' => '正在生成 LiveTalking 人物 · ${avatarTaskProgress['${profile['id']}'] ?? 0}% · ',
                                        'failed' => 'LiveTalking 生成失败 · ',
                                        _ => '已上传人物视频 · ',
                                      } : switch (profile['avatar_state']) {
                                        'ready' => '数字人形象已就绪',
                                        'pending' => '正在准备数字人画面',
                                        'failed' => '数字人形象生成失败，可重试',
                                        'unavailable' => '数字人形象服务未就绪',
                                        _ => '使用默认形象',
                                      }}${switch (profile['clone_state']) {
                                  'ready' => ' · 复刻声音已就绪',
                                  'pending' => ' · 正在复刻声音',
                                  'failed' => ' · 声音复刻未通过',
                                  _ => '',
                                }}',
                              ),
                              trailing: PopupMenuButton<String>(
                                onSelected: (value) => value == 'memory'
                                    ? _memories(profile)
                                    : _delete(profile),
                                itemBuilder: (_) => const [
                                  PopupMenuItem(
                                    value: 'memory',
                                    child: Text('查看通话记忆'),
                                  ),
                                  PopupMenuItem(
                                    value: 'delete',
                                    child: Text('删除人物'),
                                  ),
                                ],
                              ),
                            ),
                            if (profile['has_photo'] == true &&
                                profile['has_source_video'] != true &&
                                profile['avatar_state'] != 'ready' &&
                                capabilities?['avatar_ready'] == true)
                              Align(
                                alignment: Alignment.centerRight,
                                child: TextButton.icon(
                                  onPressed: () => _retryAvatar(profile),
                                  icon: const Icon(Icons.auto_awesome_outlined),
                                  label: Text(
                                    profile['avatar_state'] == 'pending'
                                        ? '重新开始生成'
                                        : '生成动漫形象',
                                  ),
                                ),
                              ),
                            if (profile['has_source_video'] == true)
                              Align(
                                alignment: Alignment.centerRight,
                                child: Wrap(
                                  spacing: 8,
                                  children: [
                                    TextButton.icon(
                                      onPressed: () =>
                                          _previewPersonVideo(profile),
                                      icon: const Icon(
                                        Icons.play_circle_outline,
                                      ),
                                      label: const Text('预览视频'),
                                    ),
                                    TextButton.icon(
                                      onPressed:
                                          avatarTaskStates['${profile['id']}'] ==
                                              'running'
                                          ? null
                                          : () => _prepareLiveTalkingAvatar(
                                              profile,
                                              force:
                                                  avatarTaskStates['${profile['id']}'] ==
                                                  'completed',
                                            ),
                                      icon: const Icon(Icons.refresh_rounded),
                                      label: Text(
                                        switch (avatarTaskStates['${profile['id']}'] ??
                                            'idle') {
                                          'completed' => '重新生成',
                                          'running' => '生成中…',
                                          'failed' => '重试生成',
                                          _ => '生成真人数字人',
                                        },
                                      ),
                                    ),
                                  ],
                                ),
                              ),
                            Align(
                              alignment: Alignment.centerRight,
                              child: Padding(
                                padding: const EdgeInsets.only(right: 16),
                                child: FilledButton.tonalIcon(
                                  onPressed:
                                      capabilities?['speech_ready'] == true &&
                                          capabilities?['chat_ready'] == true
                                      ? () => context.push(
                                          '/companion/call/${profile['id']}?voice=${Uri.encodeComponent('${profile['voice']}')}',
                                        )
                                      : null,
                                  icon: const Icon(Icons.call_outlined),
                                  label: const Text('拨打电话'),
                                ),
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
                  const SizedBox(height: 20),
                  const Text(
                    '对话会交给 AI 服务生成回复。记忆保存在你的账号内，可逐条删除。声音和形象由 AI 生成，不是真人实时接听。',
                  ),
                ],
              ),
            ),
    );
  }
}

class _CompanionAvatar extends StatelessWidget {
  final BackendService service;
  final Map<String, dynamic> profile;
  final double radius;
  const _CompanionAvatar({
    required this.service,
    required this.profile,
    required this.radius,
  });

  @override
  Widget build(BuildContext context) {
    return ClipOval(
      child: SizedBox.square(
        dimension: radius * 2,
        child: _CompanionImage(service: service, profile: profile),
      ),
    );
  }
}

class _CompanionImage extends StatefulWidget {
  final BackendService service;
  final Map<String, dynamic> profile;
  const _CompanionImage({required this.service, required this.profile});

  @override
  State<_CompanionImage> createState() => _CompanionImageState();
}

class _CompanionImageState extends State<_CompanionImage> {
  Future<Uint8List>? image;

  bool get hasImage =>
      widget.profile['has_photo'] == true ||
      widget.profile['avatar_state'] == 'ready';

  @override
  void initState() {
    super.initState();
    if (hasImage) {
      image = widget.service.companionAvatar(widget.profile['id'] as String);
    }
  }

  @override
  void didUpdateWidget(covariant _CompanionImage oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.profile['id'] != widget.profile['id'] ||
        oldWidget.profile['avatar_state'] != widget.profile['avatar_state'] ||
        oldWidget.service != widget.service) {
      image = hasImage
          ? widget.service.companionAvatar(widget.profile['id'] as String)
          : null;
    }
  }

  @override
  Widget build(BuildContext context) {
    final fallback = ColoredBox(
      color: Theme.of(context).colorScheme.primaryContainer,
      child: Center(
        child: Icon(
          Icons.face_retouching_natural_rounded,
          size: 48,
          color: Theme.of(context).colorScheme.primary,
        ),
      ),
    );
    if (image == null) return fallback;
    return FutureBuilder<Uint8List>(
      future: image,
      builder: (_, snapshot) => snapshot.hasData
          ? Image.memory(
              snapshot.data!,
              fit: BoxFit.cover,
              gaplessPlayback: true,
            )
          : fallback,
    );
  }
}

class CreateCompanionProfileSheet extends StatefulWidget {
  final BackendService service;
  final Map<String, dynamic> capabilities;
  const CreateCompanionProfileSheet({
    super.key,
    required this.service,
    required this.capabilities,
  });

  @override
  State<CreateCompanionProfileSheet> createState() =>
      _CreateCompanionProfileSheetState();
}

class _CreateCompanionProfileSheetState
    extends State<CreateCompanionProfileSheet> {
  final name = TextEditingController();
  late String voice;
  String? audioPath;
  String? photoPath;
  String? avatarVideoPath;
  bool consent = false;
  bool saving = false;
  String? error;
  final AudioService sampleRecorder = AudioService();

  @override
  void initState() {
    super.initState();
    final voiceIds = (widget.capabilities['voices'] as List? ?? const [])
        .whereType<Map>()
        .map((item) => '${item['id'] ?? ''}')
        .where((id) => id.isNotEmpty)
        .toSet();
    voice = voiceIds.contains('longanlingxin_v3.1')
        ? 'longanlingxin_v3.1'
        : voiceIds.isNotEmpty
        ? voiceIds.first
        : 'longanlingxin_v3.1';
  }

  @override
  void dispose() {
    name.dispose();
    sampleRecorder.dispose();
    super.dispose();
  }

  Future<void> _pickAudio() async {
    final picked = await FilePicker.pickFile(type: FileType.audio);
    if (picked == null) return;
    final path = picked.path;
    if (path == null) {
      if (mounted) setState(() => error = '无法读取所选声音文件，请先下载到本机后重试');
      return;
    }
    if (!const {
      '.m4a',
      '.mp3',
      '.wav',
    }.contains(p.extension(path).toLowerCase())) {
      if (mounted) setState(() => error = '请选择 M4A、MP3 或 WAV 声音文件');
      return;
    }
    if (mounted) {
      setState(() {
        audioPath = path;
        error = null;
      });
    }
  }

  Future<void> _pickPhoto() async {
    final picked = await ImagePicker().pickImage(source: ImageSource.gallery);
    if (picked != null) {
      setState(() {
        photoPath = picked.path;
        error = null;
      });
    }
  }

  Future<void> _pickAvatarVideo() async {
    final picked = await ImagePicker().pickVideo(
      source: ImageSource.gallery,
      maxDuration: const Duration(seconds: 30),
    );
    if (picked == null) return;
    final extension = p.extension(picked.path).toLowerCase();
    if (!const {'.mp4', '.mov'}.contains(extension)) {
      if (mounted) setState(() => error = '请选择 MP4 或 MOV 格式的正面人物视频');
      return;
    }
    if (mounted) {
      setState(() {
        avatarVideoPath = picked.path;
        error = null;
      });
    }
  }

  Future<void> _recordVideoWithPrompt(String speech, String motion) async {
    try {
      final path = await Navigator.of(context).push<String>(
        MaterialPageRoute(
          fullscreenDialog: true,
          builder: (_) => PromptedPortraitRecorder(
            speechPrompt: speech,
            motionPrompt: motion,
          ),
        ),
      );
      if (path != null && mounted) {
        setState(() {
          avatarVideoPath = path;
          error = null;
        });
      }
    } catch (exception) {
      if (mounted) setState(() => error = '无法打开应用内录影界面：$exception');
    }
  }

  Future<void> _recordVoiceSample() async {
    final phrase = _randomLine(_speechPrompts);
    var isRecording = false;
    var didSave = false;
    String? recordedPath;
    await showDialog<void>(
      context: context,
      builder: (dialogContext) => StatefulBuilder(
        builder: (context, update) => AlertDialog(
          title: const Text('录制声音样本'),
          content: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const Text('请用自然语气读完这段话，建议 10–20 秒：'),
              const SizedBox(height: 10),
              SelectableText(
                '“$phrase”',
                style: Theme.of(context).textTheme.titleMedium,
              ),
              const SizedBox(height: 12),
              Text(isRecording ? '正在录音…完成后点「结束并使用」' : '录音仅用于创建你授权的专属音色。'),
            ],
          ),
          actions: [
            TextButton(
              onPressed: isRecording
                  ? null
                  : () => Navigator.pop(dialogContext),
              child: const Text('取消'),
            ),
            FilledButton.icon(
              onPressed: () async {
                try {
                  if (!isRecording) {
                    await sampleRecorder.start();
                    update(() => isRecording = true);
                  } else {
                    recordedPath = await sampleRecorder.stop();
                    didSave = true;
                    update(() => isRecording = false);
                    if (mounted) {
                      setState(() {
                        audioPath = recordedPath;
                        error = null;
                      });
                    }
                    if (dialogContext.mounted) Navigator.pop(dialogContext);
                  }
                } catch (e) {
                  update(() => isRecording = false);
                  if (dialogContext.mounted) {
                    ScaffoldMessenger.of(dialogContext).showSnackBar(
                      SnackBar(content: Text(BackendService.explain(e))),
                    );
                  }
                }
              },
              icon: Icon(
                isRecording
                    ? Icons.stop_circle_outlined
                    : Icons.mic_none_rounded,
              ),
              label: Text(isRecording ? '结束并使用' : '开始录音'),
            ),
          ],
        ),
      ),
    );
    if (isRecording && !didSave) {
      try {
        await sampleRecorder.stop();
      } catch (_) {}
    }
  }

  Future<void> _showUploadOptions(String kind) async {
    var speechPrompt = _randomLine(_speechPrompts);
    var motionPrompt = _randomLine(_motionPrompts);
    final options = switch (kind) {
      'video' => <(String, IconData, Future<void> Function())>[
        ('从相册选视频', Icons.video_library_outlined, _pickAvatarVideo),
        (
          '跟着台词录视频',
          Icons.videocam_outlined,
          () => _recordVideoWithPrompt(speechPrompt, motionPrompt),
        ),
      ],
      'photo' => <(String, IconData, Future<void> Function())>[
        ('从相册选照片', Icons.photo_library_outlined, _pickPhoto),
        (
          '现在拍一张照片',
          Icons.photo_camera_outlined,
          () async {
            final picked = await ImagePicker().pickImage(
              source: ImageSource.camera,
            );
            if (picked != null && mounted) {
              setState(() {
                photoPath = picked.path;
                error = null;
              });
            }
          },
        ),
      ],
      _ => <(String, IconData, Future<void> Function())>[
        ('浏览手机音频文件', Icons.folder_open_outlined, _pickAudio),
        ('现在录制声音样本', Icons.mic_none_rounded, _recordVoiceSample),
      ],
    };
    await showModalBottomSheet<void>(
      context: context,
      useSafeArea: true,
      builder: (sheetContext) => StatefulBuilder(
        builder: (sheetContext, updateSheet) => Padding(
          padding: const EdgeInsets.fromLTRB(20, 16, 20, 24),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(switch (kind) {
                'video' => '添加人物视频',
                'photo' => '添加人物照片',
                _ => '添加声音样本',
              }, style: Theme.of(context).textTheme.titleLarge),
              const SizedBox(height: 8),
              Text(switch (kind) {
                'video' =>
                  '视频用来提供人物外观、头部动作并驱动口型；视频里的声音不用于克隆，请另传声音样本。建议单人正脸、5–30 秒。',
                'photo' => '照片只作为人物封面和外观参考，不含声音或动作。',
                _ => '音频只用于克隆说话音色，不会生成视频或动作。请选择 10–20 秒清晰人声。',
              }),
              const SizedBox(height: 12),
              for (final option in options)
                ListTile(
                  leading: Icon(option.$2),
                  title: Text(option.$1),
                  onTap: () async {
                    Navigator.pop(sheetContext);
                    await option.$3();
                  },
                ),
              if (kind == 'video' || kind == 'audio') ...[
                const SizedBox(height: 8),
                Text(
                  kind == 'video'
                      ? '试拍台词：$speechPrompt\n动作提示：$motionPrompt'
                      : '录制时可以读：$speechPrompt',
                  style: Theme.of(context).textTheme.bodyMedium,
                ),
                const SizedBox(height: 8),
                OutlinedButton.icon(
                  onPressed: () => updateSheet(() {
                    speechPrompt = _randomLine(_speechPrompts);
                    motionPrompt = _randomLine(_motionPrompts);
                  }),
                  icon: const Icon(Icons.shuffle),
                  label: Text(kind == 'video' ? '换一组台词和动作' : '换一段台词'),
                ),
              ],
            ],
          ),
        ),
      ),
    );
  }

  static const _speechPrompts = [
    '你好呀，今天想和你聊聊最近发生的一件小事。',
    '我最近有点累，不过还是想找个人说说话。',
    '今天遇到一件开心的事，我想第一时间告诉你。',
    '如果现在能去旅行，我最想去一个有海的地方。',
  ];
  static const _motionPrompts = [
    '先看镜头微笑，再轻轻点头，然后小幅度向左、向右转头。',
    '自然眨眼，轻轻点头；说到开心处微笑，最后抬手挥一下。',
    '保持在镜头中央，缓慢转头回看镜头，再轻轻挥手打招呼。',
    '先微笑，再轻轻歪头，慢慢点头，最后回到正面自然说话。',
  ];

  String _randomLine(List<String> lines) =>
      lines[DateTime.now().millisecondsSinceEpoch % lines.length];

  Future<void> _save() async {
    if (name.text.trim().isEmpty) {
      setState(() => error = '请给这个人物起个称呼');
      return;
    }
    if ((audioPath != null || photoPath != null || avatarVideoPath != null) &&
        !consent) {
      setState(() => error = '请先确认已获得声音、照片和视频中人物的本人授权');
      return;
    }
    setState(() {
      saving = true;
      error = null;
    });
    try {
      final profile = await widget.service.createCompanionProfile(
        name: name.text.trim(),
        voice: voice,
        audioPath: audioPath,
        photoPath: photoPath,
        avatarVideoPath: avatarVideoPath,
        consent: consent,
      );
      // 手机上保留一份用户刚授权的视频，便于同一手机把素材转给家中 GPU 电脑，
      // 不必为了本机推理再从云端下载，也避免依赖服务器增加新接口。
      if (avatarVideoPath != null) {
        final documents = await getApplicationDocumentsDirectory();
        final directory = Directory(
          p.join(documents.path, 'digital_human_videos'),
        );
        await directory.create(recursive: true);
        final profileId = '${profile['id']}';
        final extension = p.extension(avatarVideoPath!).toLowerCase() == '.mov'
            ? '.mov'
            : '.mp4';
        await File(avatarVideoPath!)
            .copy(p.join(directory.path, '$profileId$extension'));
      }
      if (mounted) Navigator.pop(context, true);
    } catch (e) {
      if (mounted) setState(() => error = BackendService.explain(e));
    } finally {
      if (mounted) setState(() => saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final voicesById = <String, Map>{};
    for (final item
        in (widget.capabilities['voices'] as List? ?? const [])
            .whereType<Map>()) {
      final id = '${item['id'] ?? ''}';
      if (id.isNotEmpty) voicesById.putIfAbsent(id, () => item);
    }
    final voices = voicesById.values.toList(growable: false);
    if (voices.isNotEmpty && !voicesById.containsKey(voice)) {
      voice = '${voices.first['id']}';
    }
    return Padding(
      padding: EdgeInsets.fromLTRB(
        20,
        20,
        20,
        MediaQuery.viewInsetsOf(context).bottom + 20,
      ),
      child: ConstrainedBox(
        constraints: BoxConstraints(
          maxHeight: MediaQuery.sizeOf(context).height * .86,
        ),
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('创建数字人', style: Theme.of(context).textTheme.titleLarge),
              const SizedBox(height: 16),
              const Text('怎么称呼 TA'),
              const SizedBox(height: 7),
              TextField(
                controller: name,
                maxLength: 30,
                decoration: const InputDecoration(
                  labelText: null,
                  hintText: '例如：小林',
                  contentPadding: EdgeInsets.symmetric(
                    horizontal: 16,
                    vertical: 17,
                  ),
                ),
              ),
              const SizedBox(height: 8),
              if (audioPath == null) ...[
                const Text('预设声音'),
                const SizedBox(height: 7),
                DropdownButtonFormField<String>(
                  initialValue: voice,
                  decoration: const InputDecoration(
                    labelText: null,
                    contentPadding: EdgeInsets.symmetric(
                      horizontal: 16,
                      vertical: 17,
                    ),
                  ),
                  items: [
                    for (final v in voices)
                      DropdownMenuItem(
                        value: v['id'] as String,
                        child: Text(v['name'] as String),
                      ),
                  ],
                  onChanged: (value) => setState(() => voice = value ?? voice),
                ),
              ] else ...[
                Container(
                  width: double.infinity,
                  padding: const EdgeInsets.all(14),
                  decoration: BoxDecoration(
                    color: Theme.of(context).colorScheme.secondaryContainer,
                    borderRadius: BorderRadius.circular(14),
                  ),
                  child: Row(
                    children: [
                      const Icon(Icons.record_voice_over_outlined),
                      const SizedBox(width: 10),
                      Expanded(
                        child: Text(
                          '已选择声音样本：${p.basename(audioPath!)}\n将使用样本音色，预设声音已隐藏。',
                        ),
                      ),
                      IconButton(
                        tooltip: '移除声音样本',
                        onPressed: () => setState(() => audioPath = null),
                        icon: const Icon(Icons.close),
                      ),
                    ],
                  ),
                ),
              ],
              const SizedBox(height: 12),
              OutlinedButton.icon(
                onPressed: widget.capabilities['clone_ready'] == true
                    ? () => _showUploadOptions('audio')
                    : null,
                icon: const Icon(Icons.audio_file_outlined),
                label: Text(
                  audioPath == null
                      ? '上传本人声音样本（建议 10–20 秒）'
                      : p.basename(audioPath!),
                ),
              ),
              if (widget.capabilities['clone_ready'] != true)
                const Text('当前服务暂未提供音色克隆，仍可使用预设声音。'),
              const SizedBox(height: 8),
              OutlinedButton.icon(
                onPressed: () => _showUploadOptions('photo'),
                icon: const Icon(Icons.add_photo_alternate_outlined),
                label: Text(
                  photoPath == null ? '上传正面人物照（可选封面）' : p.basename(photoPath!),
                ),
              ),
              const SizedBox(height: 8),
              OutlinedButton.icon(
                onPressed: () => _showUploadOptions('video'),
                icon: const Icon(Icons.video_library_outlined),
                label: Text(
                  avatarVideoPath == null
                      ? '上传正面人物短视频（创建可说话的数字人）'
                      : p.basename(avatarVideoPath!),
                ),
              ),
              const SizedBox(height: 6),
              if (avatarVideoPath != null)
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(12),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        const Text(
                          '试拍台词与动作提示',
                          style: TextStyle(fontWeight: FontWeight.bold),
                        ),
                        const SizedBox(height: 6),
                        Text(_randomLine(_speechPrompts)),
                        const SizedBox(height: 6),
                        Text(_randomLine(_motionPrompts)),
                        Align(
                          alignment: Alignment.centerRight,
                          child: TextButton.icon(
                            onPressed: () => setState(() {}),
                            icon: const Icon(Icons.shuffle),
                            label: const Text('换一组'),
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              const Text(
                '人物视频可有声或无声，用于外观和动作参考；视频原声不用于克隆声音。',
                style: TextStyle(fontSize: 12),
              ),
              const SizedBox(height: 8),
              const Text(
                '需要本人音色时，请单独上传清晰的声音样本；未上传时使用所选预设声音。',
                style: TextStyle(fontSize: 12),
              ),
              CheckboxListTile(
                contentPadding: EdgeInsets.zero,
                value: consent,
                onChanged: (value) => setState(() => consent = value ?? false),
                title: const Text('我已获得声音、照片或视频中人物授权'),
                subtitle: const Text(
                  '声音样本会用于创建专属音色；照片和人物视频会安全上传并关联到该档案。仅上传本人或已获明确授权的素材。删除人物会同时删除这些素材与专属音色。',
                ),
              ),
              if (error != null)
                Text(
                  error!,
                  style: TextStyle(color: Theme.of(context).colorScheme.error),
                ),
              const SizedBox(height: 8),
              SizedBox(
                width: double.infinity,
                child: FilledButton(
                  onPressed: saving ? null : _save,
                  child: Text(saving ? '正在创建…' : '创建数字人'),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// 拍摄人物素材时把台词和动作提示叠在实时预览上，方便边看边录。
class PromptedPortraitRecorder extends StatefulWidget {
  final String speechPrompt;
  final String motionPrompt;

  const PromptedPortraitRecorder({
    super.key,
    required this.speechPrompt,
    required this.motionPrompt,
  });

  @override
  State<PromptedPortraitRecorder> createState() =>
      _PromptedPortraitRecorderState();
}

class _PromptedPortraitRecorderState extends State<PromptedPortraitRecorder> {
  CameraController? camera;
  bool initializing = true;
  bool recording = false;
  String? error;
  Timer? timer;
  final elapsed = Stopwatch();
  String get _elapsedLabel {
    final seconds = elapsed.elapsed.inSeconds;
    return '${(seconds ~/ 60).toString().padLeft(2, '0')}:'
        '${(seconds % 60).toString().padLeft(2, '0')}';
  }

  @override
  void initState() {
    super.initState();
    _initialize();
  }

  Future<void> _initialize() async {
    try {
      final cameras = await availableCameras();
      if (cameras.isEmpty) throw StateError('没有可用的摄像头');
      final selected = cameras.firstWhere(
        (item) => item.lensDirection == CameraLensDirection.front,
        orElse: () => cameras.first,
      );
      final controller = CameraController(
        selected,
        ResolutionPreset.veryHigh,
        enableAudio: true,
        fps: 30,
      );
      await controller.initialize();
      await controller.lockCaptureOrientation(DeviceOrientation.portraitUp);
      if (!mounted) {
        await controller.dispose();
        return;
      }
      camera = controller;
    } catch (exception) {
      error = '摄像头无法启动：$exception';
    } finally {
      if (mounted) setState(() => initializing = false);
    }
  }

  Future<void> _toggleRecording() async {
    final controller = camera;
    if (controller == null || initializing) return;
    try {
      if (!recording) {
        await controller.startVideoRecording();
        elapsed
          ..reset()
          ..start();
        setState(() => recording = true);
        timer = Timer.periodic(const Duration(seconds: 1), (_) {
          if (!mounted) return;
          if (elapsed.elapsed >= const Duration(seconds: 30)) {
            _stopAndReturn();
          } else {
            setState(() {});
          }
        });
        return;
      }
      if (elapsed.elapsed < const Duration(seconds: 5)) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(const SnackBar(content: Text('为保证人物预处理效果，请至少录制 5 秒')));
        return;
      }
      await _stopAndReturn();
    } catch (exception) {
      if (mounted) setState(() => error = '视频录制失败：$exception');
    }
  }

  Future<void> _stopAndReturn() async {
    final controller = camera;
    if (controller == null || !recording) return;
    timer?.cancel();
    elapsed.stop();
    final clip = await controller.stopVideoRecording();
    if (!mounted) return;
    setState(() => recording = false);
    Navigator.pop(context, clip.path);
  }

  @override
  void dispose() {
    timer?.cancel();
    elapsed.stop();
    camera?.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final controller = camera;
    return Scaffold(
      backgroundColor: Colors.black,
      body: Stack(
        fit: StackFit.expand,
        children: [
          if (controller?.value.isInitialized == true)
            Center(child: CameraPreview(controller!))
          else if (initializing)
            const Center(child: CircularProgressIndicator())
          else
            Center(
              child: Padding(
                padding: const EdgeInsets.all(24),
                child: Text(
                  error ?? '摄像头不可用',
                  style: const TextStyle(color: Colors.white),
                ),
              ),
            ),
          SafeArea(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Row(
                  children: [
                    IconButton(
                      onPressed: recording
                          ? null
                          : () => Navigator.pop(context),
                      color: Colors.white,
                      icon: const Icon(Icons.close),
                    ),
                    const Expanded(
                      child: Text(
                        '人物试拍 · 看着台词录',
                        style: TextStyle(
                          color: Colors.white,
                          fontSize: 18,
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                    ),
                    if (recording)
                      Padding(
                        padding: const EdgeInsets.only(right: 18),
                        child: Text(
                          '● $_elapsedLabel',
                          style: const TextStyle(
                            color: Colors.redAccent,
                            fontSize: 16,
                          ),
                        ),
                      ),
                  ],
                ),
                const Spacer(),
                Container(
                  margin: const EdgeInsets.all(16),
                  padding: const EdgeInsets.all(16),
                  decoration: BoxDecoration(
                    color: const Color(0xE8202A39),
                    borderRadius: BorderRadius.circular(20),
                    border: Border.all(
                      color: Colors.white.withValues(alpha: .18),
                    ),
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      const Text(
                        '试拍台词',
                        style: TextStyle(
                          color: Color(0xFF8DE3D7),
                          fontWeight: FontWeight.bold,
                        ),
                      ),
                      const SizedBox(height: 6),
                      Text(
                        widget.speechPrompt,
                        style: const TextStyle(
                          color: Colors.white,
                          fontSize: 19,
                          height: 1.4,
                        ),
                      ),
                      const SizedBox(height: 12),
                      const Text(
                        '动作提示',
                        style: TextStyle(
                          color: Color(0xFF8DE3D7),
                          fontWeight: FontWeight.bold,
                        ),
                      ),
                      const SizedBox(height: 6),
                      Text(
                        widget.motionPrompt,
                        style: const TextStyle(
                          color: Colors.white,
                          fontSize: 16,
                          height: 1.35,
                        ),
                      ),
                      const SizedBox(height: 8),
                      const Text(
                        '保持正脸和上半身在画面里，录制 5–30 秒。视频声音不会用于音色克隆。',
                        style: TextStyle(color: Colors.white70, fontSize: 12),
                      ),
                    ],
                  ),
                ),
                Padding(
                  padding: const EdgeInsets.only(bottom: 28, top: 4),
                  child: Center(
                    child: FilledButton.icon(
                      onPressed: controller?.value.isInitialized == true
                          ? _toggleRecording
                          : null,
                      style: FilledButton.styleFrom(
                        backgroundColor: recording
                            ? Colors.redAccent
                            : const Color(0xFF1C7893),
                        padding: const EdgeInsets.symmetric(
                          horizontal: 26,
                          vertical: 14,
                        ),
                      ),
                      icon: Icon(
                        recording
                            ? Icons.stop_circle_outlined
                            : Icons.fiber_manual_record,
                      ),
                      label: Text(recording ? '停止并使用' : '开始录制'),
                    ),
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class CompanionCallPage extends StatelessWidget {
  final String profileId;
  final String voice;
  const CompanionCallPage({
    super.key,
    required this.profileId,
    this.voice = 'longanlingxin_v3.1',
  });

  @override
  Widget build(BuildContext context) {
    // 所有角色继续使用喵伴 Agent 对话；人物视频口型由用户电脑上的推理服务生成。
    return RealtimeCompanionCallPage(profileId: profileId, voice: voice);
  }
}
