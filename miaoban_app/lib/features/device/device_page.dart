import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';

import '../../app/app_controller.dart';
import '../../core/models.dart';
import '../../core/widgets.dart';
import '../../services/backend_service.dart';
import '../../services/device_adapter.dart';
import '../../services/local_avatar_runtime.dart';
import '../../services/livetalking_client.dart';

class DevicePage extends StatefulWidget {
  const DevicePage({super.key});
  @override
  State<DevicePage> createState() => _DevicePageState();
}

class _DevicePageState extends State<DevicePage> {
  TextEditingController? _avatarRuntimeEndpoint;
  TextEditingController? _avatarRuntimeToken;
  TextEditingController? _liveTalkingEndpoint;
  String? _avatarEngine;
  bool _avatarRuntimeSaved = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final prefs = AppScope.of(context).prefs;
    final savedEndpoint = prefs.getString('avatar_runtime_endpoint')?.trim();
    final savedToken = prefs.getString('avatar_runtime_token')?.trim();
    final liveTalkingEndpoint = prefs.getString('livetalking_endpoint')?.trim();
    _avatarEngine ??= kDefaultLocalAvatarEngine == 'flashhead' ||
            prefs.getString('avatar_runtime_engine') == 'flashhead'
        ? 'flashhead'
        : 'musetalk';
    _avatarRuntimeEndpoint ??= TextEditingController(
      text: savedEndpoint?.isNotEmpty == true
          ? savedEndpoint
          : kDefaultLocalAvatarUrl,
    );
    _avatarRuntimeToken ??= TextEditingController(
      text: savedToken?.isNotEmpty == true
          ? savedToken
          : kDefaultLocalAvatarToken,
    );
    _liveTalkingEndpoint ??= TextEditingController(
      text: liveTalkingEndpoint ?? kDefaultLiveTalkingEndpoint,
    );
  }

  @override
  void dispose() {
    _avatarRuntimeEndpoint?.dispose();
    _avatarRuntimeToken?.dispose();
    _liveTalkingEndpoint?.dispose();
    super.dispose();
  }

  Future<void> clearServerData() async {
    final client = AppScope.of(context).ai;
    if (client == null) {
      toast(context, 'AI 服务暂不可用，暂时无法清空云端资料');
      return;
    }
    final phrase = TextEditingController();
    final approved = await showDialog<bool>(
      context: context,
      builder: (dialog) => StatefulBuilder(
        builder: (dialog, update) => AlertDialog(
          title: const Text('清空后端私人资料'),
          content: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Text(
                '将删除后端任务、报告、上传媒体和生成图。电脑里的手动备份不会删除，本机照片与待办也不会删除。请输入“清空”继续。',
              ),
              const SizedBox(height: 12),
              TextField(
                controller: phrase,
                onChanged: (_) => update(() {}),
                decoration: const InputDecoration(labelText: '输入“清空”'),
              ),
            ],
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(dialog, false),
              child: const Text('取消'),
            ),
            FilledButton(
              onPressed: phrase.text == '清空'
                  ? () => Navigator.pop(dialog, true)
                  : null,
              child: const Text('删除后端资料'),
            ),
          ],
        ),
      ),
    );
    phrase.dispose();
    if (approved != true) return;
    try {
      await client.clearPrivateData();
      if (mounted) toast(context, '云端私人资料已清空');
    } catch (e) {
      if (mounted) toast(context, BackendService.explain(e));
    }
  }

  @override
  Widget build(BuildContext context) {
    final app = AppScope.of(context);
    return Scaffold(
      appBar: AppBar(title: const Text('设备与设置')),
      body: PageBody(
        children: [
          const SectionTitle('当前设备'),
          Card(
            child: RadioGroup<DeviceMode>(
              groupValue: app.mode,
              onChanged: (m) {
                if (m != null) guarded(context, () => app.setMode(m));
              },
              child: const Column(
                children: [
                  RadioListTile(
                    value: DeviceMode.phone,
                    title: Text('手机模拟设备'),
                    subtitle: Text('使用手机镜头、麦克风与虚拟圆屏'),
                  ),
                  RadioListTile(
                    value: DeviceMode.necklace,
                    title: Text('ESP32-P4 项链'),
                    subtitle: Text('通信尚未实现 · 无真实设备连接'),
                  ),
                ],
              ),
            ),
          ),
          Card(
            child: Column(
              children: [
                ListTile(
                  leading: const Icon(Icons.link),
                  title: const Text('设备状态'),
                  subtitle: Text(
                    app.mode == DeviceMode.phone ? '本机采集可用（使用时申请权限）' : '未连接',
                  ),
                ),
                ListTile(
                  leading: const Icon(Icons.camera_alt_outlined),
                  title: const Text('摄像头'),
                  subtitle: Text(
                    app.mode == DeviceMode.phone
                        ? (app.camera.controller?.value.isInitialized == true
                              ? '已初始化'
                              : '未启用 · 进入拍摄页检测')
                        : '未知',
                  ),
                ),
                ListTile(
                  leading: const Icon(Icons.mic_none),
                  title: const Text('麦克风'),
                  subtitle: Text(app.audio.recording ? '录音中' : '未启用 · 录音时申请权限'),
                ),
                ListTile(
                  leading: const Icon(Icons.folder_outlined),
                  title: const Text('媒体占用'),
                  subtitle: Text('${sizeLabel(app.storageBytes)} · 应用私有目录'),
                ),
                if (app.mode == DeviceMode.necklace)
                  const ListTile(
                    title: Text('电量 / 固件版本'),
                    subtitle: Text('未知，等待真实硬件接入'),
                  ),
                ListTile(
                  leading: const Icon(Icons.watch_outlined),
                  title: const Text('模拟项链显示'),
                  trailing: const Icon(Icons.chevron_right),
                  onTap: () => context.push('/display'),
                ),
              ],
            ),
          ),
          const SectionTitle('外观'),
          Card(
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
              child: Row(
                children: [
                  const Icon(Icons.brightness_6_outlined),
                  const SizedBox(width: 14),
                  const Expanded(child: Text('显示模式')),
                  DropdownButton<ThemeMode>(
                    value: app.themeMode,
                    underline: const SizedBox.shrink(),
                    items: const [
                      DropdownMenuItem(
                        value: ThemeMode.system,
                        child: Text('跟随系统'),
                      ),
                      DropdownMenuItem(
                        value: ThemeMode.light,
                        child: Text('浅色'),
                      ),
                      DropdownMenuItem(
                        value: ThemeMode.dark,
                        child: Text('深色'),
                      ),
                    ],
                    onChanged: (m) {
                      if (m != null) app.theme(m);
                    },
                  ),
                ],
              ),
            ),
          ),
          const SectionTitle('任务'),
          Card(
            child: ListTile(
              leading: const Icon(Icons.hub_outlined),
              title: const Text('喵伴的小帮手'),
              subtitle: const Text('查看进度、结果、失败原因与取消任务'),
              trailing: const Icon(Icons.chevron_right),
              onTap: () => context.push('/agent-jobs'),
            ),
          ),
          const SectionTitle('电脑端数字人'),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text(
                    '服务电脑地址',
                    style: TextStyle(fontWeight: FontWeight.w700),
                  ),
                  const SizedBox(height: 6),
                  const Text(
                    'LiveTalking 使用电脑显卡生成实时口型画面。手机和电脑需能互相访问；跨网络连接需配置公网 WebRTC 中继。',
                    style: TextStyle(fontSize: 13),
                  ),
                  const SizedBox(height: 12),
                  DropdownButtonFormField<String>(
                    initialValue: _avatarEngine,
                    decoration: const InputDecoration(
                      labelText: '通话画面引擎',
                      border: OutlineInputBorder(),
                    ),
                    items: const [
                      DropdownMenuItem(value: 'musetalk', child: Text('原数字人')),
                      DropdownMenuItem(
                        value: 'flashhead', child: Text('FlashHead · 试验'),
                      ),
                    ],
                    onChanged: (value) {
                      if (value != null) setState(() => _avatarEngine = value);
                    },
                  ),
                  const SizedBox(height: 12),
                  TextField(
                    controller: _liveTalkingEndpoint,
                    keyboardType: TextInputType.url,
                    autocorrect: false,
                    decoration: const InputDecoration(
                      labelText: 'LiveTalking 服务地址',
                      hintText: 'http://电脑局域网地址:8010',
                      border: OutlineInputBorder(),
                      prefixIcon: Icon(Icons.videocam_outlined),
                    ),
                  ),
                  const SizedBox(height: 12),
                  TextField(
                    controller: _avatarRuntimeEndpoint,
                    keyboardType: TextInputType.url,
                    autocorrect: false,
                    decoration: const InputDecoration(
                      labelText: '视频数字人推理地址',
                      hintText: 'http://192.168.1.20:18080',
                      border: OutlineInputBorder(),
                      prefixIcon: Icon(Icons.face_retouching_natural_outlined),
                    ),
                  ),
                  const SizedBox(height: 8),
                  TextField(
                    controller: _avatarRuntimeToken,
                    obscureText: true,
                    autocorrect: false,
                    decoration: const InputDecoration(
                      labelText: '电脑推理服务令牌',
                      border: OutlineInputBorder(),
                      prefixIcon: Icon(Icons.key_outlined),
                    ),
                  ),
                  const SizedBox(height: 10),
                  SizedBox(
                    width: double.infinity,
                    child: FilledButton.icon(
                      onPressed: () async {
                        final localEndpoint = _avatarRuntimeEndpoint!.text
                            .trim();
                        final localUri = Uri.tryParse(localEndpoint);
                        if (localUri == null ||
                            !localUri.hasAuthority ||
                            !{'http', 'https'}.contains(localUri.scheme)) {
                          toast(
                            context,
                            '请输入有效地址，例如 http://192.168.1.20:18080',
                          );
                          return;
                        }
                        final prefs = AppScope.of(context).prefs;
                        final liveEndpoint = _liveTalkingEndpoint!.text.trim();
                        final liveUri = Uri.tryParse(liveEndpoint);
                        if (liveUri == null ||
                            !liveUri.hasAuthority ||
                            !{'http', 'https'}.contains(liveUri.scheme)) {
                          toast(context, '请输入有效 LiveTalking 地址，例如 http://192.168.1.20:8010');
                          return;
                        }
                        await prefs.setString(
                          'livetalking_endpoint',
                          liveEndpoint.replaceAll(RegExp(r'/+$'), ''),
                        );
                        await prefs.setString(
                          'avatar_runtime_endpoint',
                          localEndpoint.replaceAll(RegExp(r'/+$'), ''),
                        );
                        await prefs.setString(
                          'avatar_runtime_token',
                          _avatarRuntimeToken!.text.trim(),
                        );
                        await prefs.setString(
                          'avatar_runtime_engine',
                          _avatarEngine ?? 'musetalk',
                        );
                        if (mounted) setState(() => _avatarRuntimeSaved = true);
                      },
                      icon: Icon(
                        _avatarRuntimeSaved
                            ? Icons.check_circle_outline
                            : Icons.save_outlined,
                      ),
                      label: Text(
                        _avatarRuntimeSaved ? '电脑服务已保存' : '保存电脑数字人服务',
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ),
          const SectionTitle('数据与权限'),
          const InfoCard(
            '素材与任务默认保存在本机，不自动上传。删除应用会清除私有资料；重要图片可在详情页保存至系统相册。相机、麦克风与通知仅在使用对应功能时申请。',
          ),
          Card(
            child: Column(
              children: [
                ListTile(
                  leading: const Icon(Icons.history_toggle_off),
                  title: const Text('清除本机 AI 搜索记录'),
                  onTap: () async {
                    await app.prefs.remove('memory_questions');
                    if (context.mounted) toast(context, '搜索记录已清除');
                  },
                ),
                ListTile(
                  leading: const Icon(Icons.delete_sweep_outlined),
                  title: const Text('清空后端私人资料'),
                  subtitle: const Text('需要再次输入“清空”；不影响本机媒体与待办'),
                  onTap: clearServerData,
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
