import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../../core/models.dart';

class ExpressionService extends ChangeNotifier {
  final SharedPreferences prefs;
  ExpressionService(this.prefs);
  List<Expression> expressions = [];
  Map<String, String> mapping = {};
  String state = 'idle';
  String? previewId;
  Timer? _timer;
  static const states = {
    'idle': '日常陪伴',
    'video': '录像专注',
    'listening': '认真倾听',
    'photo': '拍照成功',
    'saved': '保存完成',
    'thinking': '处理中',
    'error': '遇到问题',
  };
  Future<void> load() async {
    final j = jsonDecode(
      await rootBundle.loadString('assets/emotes/catalog.json'),
    ) as Map<String, dynamic>;
    expressions = (j['expressions'] as List)
        .map((e) => Expression.fromJson(e as Map<String, dynamic>))
        .toList();
    final custom =
        jsonDecode(prefs.getString('custom_expressions') ?? '[]') as List;
    expressions.addAll(
      custom.map((e) => Expression.fromJson(e as Map<String, dynamic>)),
    );
    mapping = Map<String, String>.from(j['states'] as Map);
    final saved = Map<String, String>.from(
      jsonDecode(prefs.getString('expression_mapping') ?? '{}') as Map,
    );
    for (final e in saved.entries) {
      if (expressions.any((x) => x.id == e.value)) {
        mapping[e.key] = e.value;
      }
    }
  }

  Expression get current =>
      byId(previewId ?? mapping[state] ?? mapping['idle']!);
  Expression byId(String id) => expressions.firstWhere(
    (e) => e.id == id,
    orElse: () => expressions.first,
  );
  void setState(String value, {bool temporary = false}) {
    _timer?.cancel();
    previewId = null;
    state = value;
    notifyListeners();
    if (temporary) {
      _timer = Timer(const Duration(seconds: 4), () => setState('idle'));
    }
  }

  void preview(String id) {
    _timer?.cancel();
    previewId = id;
    notifyListeners();
  }

  Future<void> assign(String state, String id) async {
    mapping[state] = id;
    await prefs.setString('expression_mapping', jsonEncode(mapping));
    previewId = null;
    notifyListeners();
  }

  Future<void> add(Expression e) async {
    expressions.add(e);
    await prefs.setString(
      'custom_expressions',
      jsonEncode(
        expressions.where((e) => e.custom).map((e) => e.toJson()).toList(),
      ),
    );
    preview(e.id);
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }
}
