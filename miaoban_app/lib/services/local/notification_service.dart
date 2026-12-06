import 'package:flutter/services.dart';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:timezone/data/latest.dart' as tzdata;
import 'package:timezone/timezone.dart' as tz;

import '../../core/models.dart';

class NotificationService {
  final plugin = FlutterLocalNotificationsPlugin();
  String? startupWarning;
  void Function()? onTap;
  bool openedFromNotification = false;
  Future<void> init() async {
    tzdata.initializeTimeZones();
    // 单次提醒对应确定时刻；使用 UTC 避免厂商返回不标准时区别名。
    try {
      final zone = await const MethodChannel('cn.miaoban/device')
          .invokeMethod<String>('timezone');
      tz.setLocalLocation(tz.getLocation(zone ?? 'UTC'));
    } catch (_) {
      tz.setLocalLocation(tz.UTC);
    }
    await plugin.initialize(
      settings: const InitializationSettings(
        android: AndroidInitializationSettings('ic_notification'),
      ),
      onDidReceiveNotificationResponse: (_) => onTap?.call(),
    );
    openedFromNotification =
        (await plugin.getNotificationAppLaunchDetails())
            ?.didNotificationLaunchApp ??
        false;
  }

  Future<bool> requestPermission() async =>
      await plugin
          .resolvePlatformSpecificImplementation<
            AndroidFlutterLocalNotificationsPlugin
          >()
          ?.requestNotificationsPermission() ??
      false;
  Future<void> schedule(Todo t) async {
    if (t.dueAt == null || !t.dueAt!.isAfter(DateTime.now())) {
      throw StateError('提醒时间必须在未来');
    }
    await plugin.zonedSchedule(
      id: t.id!,
      title: '喵伴提醒你',
      body: t.title,
      scheduledDate: tz.TZDateTime.from(t.dueAt!, tz.local),
      notificationDetails: const NotificationDetails(
        android: AndroidNotificationDetails(
          'miaoban_tasks',
          '待办提醒',
          channelDescription: '你主动设置的任务提醒',
          importance: Importance.high,
          priority: Priority.high,
        ),
      ),
      androidScheduleMode: AndroidScheduleMode.inexactAllowWhileIdle,
      payload: 'task:${t.id}',
    );
  }

  Future<void> cancel(int id) => plugin.cancel(id: id);
}
