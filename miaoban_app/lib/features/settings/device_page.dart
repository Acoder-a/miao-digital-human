import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';

import '../../app/app_controller.dart';
import '../../core/models.dart';
import '../../core/widgets.dart';
import '../../services/api/backend_service.dart';

class DevicePage extends StatefulWidget {
  const DevicePage({super.key});
  @override
  State<DevicePage> createState() => _DevicePageState();
}

class _DevicePageState extends State<DevicePage> {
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
                '将删除后端任务、报告、上传媒体和生成图。本机照片与待办不会删除。请输入“清空”继续。',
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
      appBar: AppBar(title: const Text('设置')),
      body: PageBody(
        children: [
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
          const SectionTitle('功能与存储'),
          Card(
            child: Column(
              children: [
                ListTile(
                  leading: const Icon(Icons.ondemand_video_outlined),
                  title: const Text('视频精华 · 画像与快捷键'),
                  subtitle: const Text('管理后台录音快捷键、AI 画像与收藏视频'),
                  trailing: const Icon(Icons.chevron_right),
                  onTap: () => context.push('/videos'),
                ),
                ListTile(
                  leading: const Icon(Icons.hub_outlined),
                  title: const Text('任务中心'),
                  subtitle: const Text('查看进度、结果、失败原因与取消任务'),
                  trailing: const Icon(Icons.chevron_right),
                  onTap: () => context.push('/agent-jobs'),
                ),
                ListTile(
                  leading: const Icon(Icons.folder_outlined),
                  title: const Text('本机媒体占用'),
                  subtitle: Text('${sizeLabel(app.storageBytes)} · 应用私有目录'),
                ),
              ],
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
