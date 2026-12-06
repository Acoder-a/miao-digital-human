import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:go_router/go_router.dart';
import 'package:path_provider/path_provider.dart';
import 'package:share_plus/share_plus.dart';
import 'package:url_launcher/url_launcher.dart';
import 'package:webview_flutter/webview_flutter.dart';

import '../../app/app_controller.dart';
import '../../services/api/travel_service.dart';

const _ink = Color(0xff345f78);
const _muted = Color(0xff647987);
const _preferences = ['美食', '自然风光', '人文历史', '拍照打卡', '亲子', '轻松休闲', '省钱优先'];
const _mode = {'walking': '步行', 'transit': '公共交通', 'driving': '驾车 / 打车参考'};

String _money(dynamic value) => value is num
    ? value.toStringAsFixed(value == value.roundToDouble() ? 0 : 2)
    : '—';

InputDecoration _budgetInput(String hint, String suffix) => InputDecoration(
  hintText: hint,
  prefixText: '¥ ',
  suffixText: suffix,
  filled: true,
  fillColor: const Color(0xfff4f9fc),
  contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 16),
  border: OutlineInputBorder(
    borderRadius: BorderRadius.circular(16),
    borderSide: const BorderSide(color: Color(0xffd7e4ed)),
  ),
  enabledBorder: OutlineInputBorder(
    borderRadius: BorderRadius.circular(16),
    borderSide: const BorderSide(color: Color(0xffd7e4ed)),
  ),
  focusedBorder: OutlineInputBorder(
    borderRadius: BorderRadius.circular(16),
    borderSide: const BorderSide(color: _ink, width: 1.5),
  ),
);

InputDecoration _travelFieldDecoration(String hint) => InputDecoration(
  hintText: hint,
  filled: true,
  fillColor: const Color(0xfff7fafc),
  contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 15),
  counterText: '',
  border: OutlineInputBorder(
    borderRadius: BorderRadius.circular(14),
    borderSide: const BorderSide(color: Color(0xffd7e1e8)),
  ),
  enabledBorder: OutlineInputBorder(
    borderRadius: BorderRadius.circular(14),
    borderSide: const BorderSide(color: Color(0xffd7e1e8)),
  ),
  focusedBorder: OutlineInputBorder(
    borderRadius: BorderRadius.circular(14),
    borderSide: const BorderSide(color: _ink, width: 1.5),
  ),
  errorBorder: OutlineInputBorder(
    borderRadius: BorderRadius.circular(14),
    borderSide: const BorderSide(color: Color(0xffc95f58)),
  ),
  focusedErrorBorder: OutlineInputBorder(
    borderRadius: BorderRadius.circular(14),
    borderSide: const BorderSide(color: Color(0xffc95f58), width: 1.5),
  ),
);

Widget _travelFieldLabel(String text) => Padding(
  padding: const EdgeInsets.only(left: 2, bottom: 7),
  child: Text(
    text,
    style: const TextStyle(
      fontSize: 14,
      fontWeight: FontWeight.w600,
      color: _ink,
    ),
  ),
);

/// 将地图参考方案与购票入口放在同一张卡内；空状态只给一次简洁说明。
Widget _transportCard(Map transport, Map requirements) {
  final options = _maps(transport['options']);
  final mode = transport['mode']?.toString() ?? '智能选择';
  return _sheet(
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            const Icon(Icons.flight_takeoff_rounded, color: _ink),
            const SizedBox(width: 10),
            const Expanded(
              child: Text(
                '出发交通',
                style: TextStyle(
                  fontSize: 21,
                  fontWeight: FontWeight.bold,
                  color: _ink,
                ),
              ),
            ),
            Text(mode, style: const TextStyle(color: _muted)),
          ],
        ),
        const SizedBox(height: 16),
        Text(
          '${transport['origin'] ?? '出发地未填写'}  →  ${transport['destination'] ?? requirements['destination'] ?? ''}',
          style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w700),
        ),
        const SizedBox(height: 6),
        Text(
          '${transport['departure_date'] ?? requirements['start_date'] ?? ''} · ${requirements['people'] ?? 1} 人 · 单程参考',
          style: const TextStyle(color: _muted),
        ),
        const SizedBox(height: 16),
        if (transport['one_way_total'] is num)
          Padding(
            padding: const EdgeInsets.only(bottom: 14),
            child: Text(
              '${requirements['people'] ?? 1} 人单程参考合计 ¥${_money(transport['one_way_total'])}，返程与当地费用另计。',
              style: const TextStyle(
                color: _ink,
                fontWeight: FontWeight.w600,
                height: 1.5,
              ),
            ),
          ),
        if (options.isEmpty)
          Container(
            width: double.infinity,
            padding: const EdgeInsets.all(16),
            decoration: BoxDecoration(
              color: const Color(0xffedf5fa),
              borderRadius: BorderRadius.circular(16),
            ),
            child: const Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  '暂未取得出行方案',
                  style: TextStyle(fontWeight: FontWeight.bold, color: _ink),
                ),
                SizedBox(height: 6),
                Text(
                  '可以先查看目的地行程，再到购票平台确认班次与价格。',
                  style: TextStyle(color: _muted, height: 1.5),
                ),
              ],
            ),
          ),
        ...options.take(5).map((option) {
          final allSegments = _maps(option['segments']);
          final major = allSegments
              .where((s) => ['flight', 'train', 'coach'].contains(s['mode']))
              .toList();
          final segments = major.isNotEmpty ? major : allSegments;
          return Container(
            margin: const EdgeInsets.only(bottom: 12),
            padding: const EdgeInsets.all(16),
            decoration: BoxDecoration(
              color: const Color(0xfff4f9fc),
              borderRadius: BorderRadius.circular(18),
              border: Border.all(color: const Color(0xffdce8f0)),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Wrap(
                  spacing: 8,
                  runSpacing: 6,
                  children: [
                    Text(
                      option['value_rank'] == 1 ? '查询结果中参考价较低' : '备选方案',
                      style: const TextStyle(fontSize: 12, color: _muted),
                    ),
                    Text(
                      option['price'] == null
                          ? '参考价待确认'
                          : '¥${_money(option['price'])} / 人',
                      style: const TextStyle(
                        fontSize: 22,
                        fontWeight: FontWeight.bold,
                        color: _ink,
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 10),
                ...segments.map(
                  (s) => Padding(
                    padding: const EdgeInsets.only(bottom: 10),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          [s['airlines'], s['name']]
                              .where((v) => v != null && '$v'.isNotEmpty)
                              .join(' · '),
                          style: const TextStyle(fontWeight: FontWeight.w700),
                        ),
                        const SizedBox(height: 6),
                        Text(
                          '${s['departure_station'] ?? s['start_info']?['start_name'] ?? '起点'} → ${s['arrive_station'] ?? s['end_info']?['end_name'] ?? '终点'}',
                        ),
                        const SizedBox(height: 4),
                        Text(
                          '${s['departure_time'] ?? '时间待确认'} → ${s['arrive_time'] ?? '时间待确认'}',
                          style: const TextStyle(color: _muted, fontSize: 13),
                        ),
                      ],
                    ),
                  ),
                ),
              ],
            ),
          );
        }),
        const SizedBox(height: 8),
        FilledButton.tonalIcon(
          onPressed: () async {
            await launchUrl(
              Uri.parse(
                mode == '高铁/火车'
                    ? 'https://www.12306.cn/'
                    : 'https://m.ctrip.com/html5/flight/pages/first',
              ),
              mode: LaunchMode.externalApplication,
            );
          },
          icon: const Icon(Icons.open_in_new, size: 18),
          label: Text(mode == '高铁/火车' ? '到 12306 查实时车票' : '查实时机票'),
        ),
        const SizedBox(height: 10),
        const Text(
          '地图方案供规划参考，票价与余票以购票时为准。托运行李额度需向航空公司确认。',
          style: TextStyle(color: _muted, fontSize: 12, height: 1.5),
        ),
      ],
    ),
  );
}

/// 旅行页面继承主应用主题，与其他功能页保持相同的配色、按钮和输入框。
class TravelTheme extends StatelessWidget {
  const TravelTheme({super.key, required this.child});
  final Widget child;
  @override
  Widget build(BuildContext context) => child;
}

List<Map<String, dynamic>> _maps(dynamic values) => values is List
    ? values.whereType<Map>().map((v) => Map<String, dynamic>.from(v)).toList()
    : [];

String _metric(Map r) =>
    '${((r['distance_m'] as num) / 1000).toStringAsFixed(1)} km · '
    '约 ${((r['duration_s'] as num) / 60).round()} 分钟';

/// 所有旅行页共用连接生命周期；退出时取消未完成的 HTTP 请求。
mixin _TravelConnection<T extends StatefulWidget> on State<T> {
  TravelService? service;
  String? error;
  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (service == null) {
      final app = AppScope.of(context);
      final backend = app.ai;
      if (backend == null) {
        error = app.aiUnavailableMessage;
      } else {
        service = TravelService(backend);
        error = null;
        connected();
      }
    }
  }

  void connected() {}
  Future<void> attempt(Future<void> Function() operation) async {
    try {
      await operation();
    } catch (e) {
      if (mounted) setState(() => error = travelError(e));
    }
  }

  void notice(String message) {
    if (mounted) {
      ScaffoldMessenger.of(context)
          .showSnackBar(SnackBar(content: Text(message)));
    }
  }

  @override
  void dispose() {
    service?.close();
    super.dispose();
  }
}

Widget _note(String text, {bool warning = false}) => Container(
  width: double.infinity,
  margin: const EdgeInsets.symmetric(vertical: 6),
  padding: const EdgeInsets.all(14),
  decoration: BoxDecoration(
    color: warning ? const Color(0xffffece8) : const Color(0xffe8f3f9),
    borderRadius: BorderRadius.circular(16),
  ),
  child: Text(text, style: const TextStyle(height: 1.5, color: _ink)),
);

Widget _sheet({required Widget child}) => Container(
  margin: const EdgeInsets.only(bottom: 16),
  padding: const EdgeInsets.all(18),
  decoration: BoxDecoration(
    color: Colors.white,
    borderRadius: BorderRadius.circular(22),
    border: Border.all(color: const Color(0xffe0e5dc)),
  ),
  child: child,
);

Future<void> _openMap(Map poi) async {
  final uri = Uri.tryParse(poi['map_url']?.toString() ?? '');
  // 外部 URL 只允许百度地图；服务端返回值不能打开任意自定义协议。
  if (uri == null || uri.scheme != 'https' || uri.host != 'api.map.baidu.com') {
    throw Exception('此地点缺少有效地图链接');
  }
  if (!await launchUrl(uri, mode: LaunchMode.externalApplication)) {
    throw Exception('未能打开地图，请检查浏览器或地图应用');
  }
}

/// “喵伴旅行”的独立首页。这里仅负责呈现模块入口和最近行程，
/// 具体的需求填写、行程详情与地图继续使用各自的独立页面。
class TravelHubPage extends StatefulWidget {
  const TravelHubPage({super.key});

  @override
  State<TravelHubPage> createState() => _TravelHubPageState();
}

class _TravelHubPageState extends State<TravelHubPage>
    with _TravelConnection<TravelHubPage> {
  bool loading = true;
  List<Map<String, dynamic>> recent = const [];
  Map<String, dynamic> capabilities = const {};

  @override
  void connected() => load();

  Future<void> load() async {
    if (service == null) return;
    setState(() {
      loading = true;
      error = null;
    });
    await attempt(() async {
      final results = await Future.wait([
        service!.get('/capabilities'),
        service!.get('/plans'),
      ]);
      if (!mounted) return;
      final plans = _maps(results[1]['items']);
      setState(() {
        capabilities = results[0];
        recent = plans.take(3).toList();
      });
    });
    if (mounted) setState(() => loading = false);
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: const Text('喵伴旅行'),
      actions: [
        IconButton(
          tooltip: '旅行手账',
          onPressed: () => context.push('/travel/history'),
          icon: const Icon(Icons.auto_stories_outlined),
        ),
      ],
    ),
    body: RefreshIndicator(
      onRefresh: load,
      child: ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        padding: const EdgeInsets.fromLTRB(18, 8, 18, 36),
        children: [
          const _TravelHero(),
          const SizedBox(height: 16),
          Row(
            children: [
              Expanded(
                child: FilledButton.icon(
                  onPressed: () => context.push('/travel/new'),
                  icon: const Icon(Icons.route_outlined),
                  label: const Text('规划新旅行'),
                  style: FilledButton.styleFrom(
                    padding: const EdgeInsets.symmetric(vertical: 16),
                  ),
                ),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: OutlinedButton.icon(
                  onPressed: () => context.push('/travel/history'),
                  icon: const Icon(Icons.menu_book_outlined),
                  label: const Text('旅行手账'),
                  style: OutlinedButton.styleFrom(
                    padding: const EdgeInsets.symmetric(vertical: 16),
                  ),
                ),
              ),
            ],
          ),
          if (loading && service != null) ...[
            const SizedBox(height: 14),
            const LinearProgressIndicator(),
          ],
          if (error != null) _note(error!, warning: true),
          const SizedBox(height: 22),
          Text(
            '一段话，变成可出发的计划',
            style: Theme.of(context).textTheme.titleLarge
                ?.copyWith(color: _ink, fontWeight: FontWeight.w800),
          ),
          const SizedBox(height: 12),
          const Row(
            children: [
              Expanded(
                child: _TravelCapability(
                  icon: Icons.place_outlined,
                  title: '真实地点',
                  detail: '景点、餐厅与住宿',
                ),
              ),
              SizedBox(width: 10),
              Expanded(
                child: _TravelCapability(
                  icon: Icons.directions_outlined,
                  title: '真实路线',
                  detail: '距离与交通建议',
                ),
              ),
              SizedBox(width: 10),
              Expanded(
                child: _TravelCapability(
                  icon: Icons.palette_outlined,
                  title: '漫画手账',
                  detail: '保存旅途与回忆',
                ),
              ),
            ],
          ),
          const SizedBox(height: 24),
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Text(
                '最近的旅行',
                style: Theme.of(context).textTheme.titleLarge
                    ?.copyWith(color: _ink, fontWeight: FontWeight.w800),
              ),
              TextButton(
                onPressed: () => context.push('/travel/history'),
                child: const Text('查看全部'),
              ),
            ],
          ),
          if (!loading && error == null && recent.isEmpty)
            _sheet(
              child: const Row(
                children: [
                  Icon(Icons.luggage_outlined, color: _muted),
                  SizedBox(width: 12),
                  Expanded(child: Text('还没有旅行手账，先和喵伴计划一次出发吧。')),
                ],
              ),
            )
          else
            ...recent.map((plan) {
              final request = plan['request'] is Map
                  ? Map<String, dynamic>.from(plan['request'] as Map)
                  : <String, dynamic>{};
              final id = plan['id']?.toString() ?? '';
              final state = plan['state']?.toString() ?? '规划中';
              return Card(
                margin: const EdgeInsets.only(bottom: 10),
                child: ListTile(
                  leading: const CircleAvatar(
                    backgroundColor: Color(0xffe4eee8),
                    child: Icon(Icons.flight_takeoff, color: _ink),
                  ),
                  title: Text(request['destination']?.toString() ?? '未命名旅行'),
                  subtitle: Text(
                    '${request['days'] ?? '-'} 天 · ${request['people'] ?? '-'} 人 · $state',
                  ),
                  trailing: const Icon(Icons.chevron_right),
                  onTap: id.isEmpty
                      ? null
                      : () => context.push('/travel/plan/$id'),
                ),
              );
            }),
          if (capabilities.isNotEmpty)
            _note(
              capabilities['maps_configured'] == true
                  ? '出发吧！喵伴会把地点和路线的来源写进计划里。'
                  : '地图暂时无法使用，请稍后再试。',
            ),
        ],
      ),
    ),
  );
}

class _TravelHero extends StatelessWidget {
  const _TravelHero();

  @override
  Widget build(BuildContext context) => Container(
    height: 238,
    clipBehavior: Clip.antiAlias,
    decoration: BoxDecoration(
      gradient: const LinearGradient(
        colors: [Color(0xffdceefa), Color(0xfff4f7fc)],
        begin: Alignment.topLeft,
        end: Alignment.bottomRight,
      ),
      borderRadius: BorderRadius.circular(30),
    ),
    child: Stack(
      children: [
        const Positioned.fill(
          child: CustomPaint(painter: _TravelRoutePainter()),
        ),
        Positioned(
          left: 22,
          top: 24,
          right: 120,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                '下一站，\n我们一起去',
                style: Theme.of(context).textTheme.headlineMedium?.copyWith(
                  height: 1.18,
                  color: _ink,
                  fontWeight: FontWeight.w900,
                ),
              ),
              const SizedBox(height: 12),
              const Text(
                '告诉喵伴时间、预算和喜欢的事，\n把想法整理成一份可执行行程。',
                style: TextStyle(color: _muted, height: 1.5),
              ),
            ],
          ),
        ),
        Positioned(
          right: 24,
          bottom: 28,
          child: Container(
            width: 104,
            height: 104,
            decoration: BoxDecoration(
              shape: BoxShape.circle,
              color: Colors.black,
              border: Border.all(color: Colors.white, width: 5),
            ),
            child: ClipOval(
              child: Image.asset('assets/emotes/smile.gif', fit: BoxFit.cover),
            ),
          ),
        ),
      ],
    ),
  );
}

class _TravelRoutePainter extends CustomPainter {
  const _TravelRoutePainter();

  @override
  void paint(Canvas canvas, Size size) {
    final path = Path()
      ..moveTo(size.width * .10, size.height * .82)
      ..cubicTo(
        size.width * .33,
        size.height * .58,
        size.width * .57,
        size.height * .95,
        size.width * .90,
        size.height * .20,
      );
    canvas.drawPath(
      path,
      Paint()
        ..color = _ink.withValues(alpha: .32)
        ..style = PaintingStyle.stroke
        ..strokeWidth = 2.5
        ..strokeCap = StrokeCap.round,
    );
    canvas.drawCircle(
      Offset(size.width * .1, size.height * .82),
      6,
      Paint()..color = const Color(0xffe78f68),
    );
    canvas.drawCircle(
      Offset(size.width * .9, size.height * .2),
      7,
      Paint()..color = _ink,
    );
  }

  @override
  bool shouldRepaint(covariant CustomPainter oldDelegate) => false;
}

class _TravelCapability extends StatelessWidget {
  const _TravelCapability({
    required this.icon,
    required this.title,
    required this.detail,
  });
  final IconData icon;
  final String title;
  final String detail;

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 14),
    decoration: BoxDecoration(
      color: Colors.white,
      borderRadius: BorderRadius.circular(18),
      border: Border.all(color: const Color(0xffe0e5dc)),
    ),
    child: Column(
      children: [
        Icon(icon, color: _ink),
        const SizedBox(height: 8),
        Text(
          title,
          style: const TextStyle(fontWeight: FontWeight.w700, color: _ink),
        ),
        const SizedBox(height: 3),
        Text(
          detail,
          textAlign: TextAlign.center,
          style: const TextStyle(fontSize: 11, color: _muted),
        ),
      ],
    ),
  );
}

class TravelHomePage extends StatefulWidget {
  const TravelHomePage({super.key, this.initial});
  final Map<String, dynamic>? initial;
  @override
  State<TravelHomePage> createState() => _TravelHomePageState();
}

class _TravelHomePageState extends State<TravelHomePage>
    with _TravelConnection<TravelHomePage> {
  final form = GlobalKey<FormState>();
  final text = TextEditingController();
  final origin = TextEditingController();
  final destination = TextEditingController();
  final budget = TextEditingController();
  final hotelBudget = TextEditingController();
  final chosen = <String>{};
  int days = 3, people = 1;
  String transportMode = '智能选择';
  DateTime date = DateTime.now().add(const Duration(days: 1));
  bool busy = false;

  @override
  void initState() {
    super.initState();
    if (widget.initial != null) fill(widget.initial!);
  }

  void fill(Map data) {
    origin.text = data['origin']?.toString() ?? '';
    destination.text = data['destination']?.toString() ?? '';
    transportMode = data['transport_mode']?.toString() ?? '智能选择';
    budget.text = data['budget']?.toString() ?? '';
    hotelBudget.text = data['hotel_budget']?.toString() ?? '';
    days = ((data['days'] as num?)?.toInt() ?? 3).clamp(1, 7).toInt();
    people = ((data['people'] as num?)?.toInt() ?? 1).clamp(1, 20).toInt();
    date = DateTime.tryParse(data['start_date']?.toString() ?? '') ?? date;
    chosen
      ..clear()
      ..addAll((data['preferences'] as List? ?? []).map((e) => e.toString()));
  }

  Future<void> extract() async {
    if (service == null || text.text.trim().isEmpty) return;
    setState(() {
      busy = true;
      error = null;
    });
    await attempt(() async {
      final data = await service!.post('/requirements', {
        'text': text.text.trim(),
      });
      if (mounted) setState(() => fill(data));
    });
    if (mounted) setState(() => busy = false);
  }

  Future<void> submit() async {
    if (service == null || !(form.currentState?.validate() ?? false)) return;
    setState(() {
      busy = true;
      error = null;
    });
    await attempt(() async {
      // 提取后以可编辑表单为准，不再次发送旧文本覆盖用户修改。
      final result = await service!.post('/plans', {
        'origin': origin.text.trim().isEmpty ? null : origin.text.trim(),
        'destination': destination.text.trim(),
        'start_date': date.toIso8601String().split('T')[0],
        'days': days,
        'people': people,
        'budget': double.parse(budget.text.trim()),
        'hotel_budget': double.tryParse(hotelBudget.text.trim()),
        'transport_mode': transportMode,
        'preferences': chosen.toList(),
      });
      if (mounted) context.push('/travel/plan/${result['id']}');
    });
    if (mounted) setState(() => busy = false);
  }

  @override
  void dispose() {
    for (final c in [text, origin, destination, budget, hotelBudget]) {
      c.dispose();
    }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: const Text('创建旅行计划'),
      actions: [
        IconButton(
          tooltip: '历史行程',
          onPressed: () => context.push('/travel/history'),
          icon: const Icon(Icons.history),
        ),
      ],
    ),
    body: Form(
      key: form,
      child: ListView(
        padding: const EdgeInsets.all(20),
        children: [
          Row(
            children: [
              ClipOval(
                child: Image.asset(
                  'assets/emotes/smile.gif',
                  width: 64,
                  height: 64,
                ),
              ),
              const SizedBox(width: 16),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      '下一站，一起出发。',
                      style: Theme.of(context).textTheme.headlineSmall
                          ?.copyWith(color: _ink, fontWeight: FontWeight.bold),
                    ),
                    const Text(
                      '真实路线 · 慢慢逛 · 留下旅行手账',
                      style: TextStyle(color: _muted),
                    ),
                  ],
                ),
              ),
            ],
          ),
          const SizedBox(height: 24),
          _sheet(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text(
                  '把想去的地方告诉喵伴',
                  style: TextStyle(fontWeight: FontWeight.bold, fontSize: 18),
                ),
                TextField(
                  controller: text,
                  minLines: 2,
                  maxLines: 4,
                  maxLength: 3000,
                  decoration: const InputDecoration(
                    hintText: '比如：下周去成都玩三天，两个人预算 2000 元，喜欢美食和自然风光',
                  ),
                ),
                Align(
                  alignment: Alignment.centerRight,
                  child: TextButton.icon(
                    onPressed: busy || service == null ? null : extract,
                    icon: const Icon(Icons.auto_awesome),
                    label: const Text('提取到表单，再确认'),
                  ),
                ),
              ],
            ),
          ),
          _sheet(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                _travelFieldLabel('出发地 · 国内城市'),
                TextFormField(
                  controller: origin,
                  maxLength: 80,
                  decoration: _travelFieldDecoration('例如：石家庄、北京'),
                  validator: (v) => v == null || v.trim().isEmpty
                      ? '请填写出发城市，喵伴才能计算往返交通预算'
                      : null,
                ),
                const SizedBox(height: 16),
                _travelFieldLabel('目的地 · 国内城市'),
                TextFormField(
                  controller: destination,
                  maxLength: 80,
                  decoration: _travelFieldDecoration('例如：三亚、杭州'),
                  validator: (v) =>
                      v == null || v.trim().isEmpty ? '请填写目的地' : null,
                ),
                const SizedBox(height: 12),
                Container(
                  decoration: BoxDecoration(
                    color: const Color(0xfff7fafc),
                    borderRadius: BorderRadius.circular(14),
                    border: Border.all(color: const Color(0xffd7e1e8)),
                  ),
                  child: ListTile(
                    contentPadding: const EdgeInsets.symmetric(horizontal: 14),
                    leading: const Icon(Icons.calendar_month, color: _ink),
                    title: const Text('出发日期'),
                    subtitle: Text(date.toIso8601String().split('T')[0]),
                    trailing: const Icon(Icons.chevron_right),
                    onTap: busy
                        ? null
                        : () async {
                            final today = DateUtils.dateOnly(DateTime.now());
                            final selected = await showDatePicker(
                              context: context,
                              initialDate: date.isBefore(today) ? today : date,
                              firstDate: today,
                              lastDate: DateTime(today.year + 3),
                            );
                            if (selected != null && mounted) {
                              setState(() => date = selected);
                            }
                          },
                  ),
                ),
                const SizedBox(height: 12),
                Row(
                  children: [
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          _travelFieldLabel('旅行天数'),
                          DropdownButtonFormField<int>(
                            initialValue: days,
                            key: ValueKey('days$days'),
                            isExpanded: true,
                            decoration: _travelFieldDecoration('选择天数'),
                            items: List.generate(
                              7,
                              (i) => DropdownMenuItem(
                                value: i + 1,
                                child: Text('${i + 1} 天'),
                              ),
                            ),
                            onChanged: busy
                                ? null
                                : (v) => setState(() => days = v!),
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(width: 16),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          _travelFieldLabel('同行人数'),
                          DropdownButtonFormField<int>(
                            initialValue: people,
                            key: ValueKey('people$people'),
                            isExpanded: true,
                            decoration: _travelFieldDecoration('选择人数'),
                            items: List.generate(
                              20,
                              (i) => DropdownMenuItem(
                                value: i + 1,
                                child: Text('${i + 1} 人'),
                              ),
                            ),
                            onChanged: busy
                                ? null
                                : (v) => setState(() => people = v!),
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 12),
                Align(
                  alignment: Alignment.centerLeft,
                  child: Text(
                    '优先出行方式',
                    style: Theme.of(context).textTheme.titleSmall,
                  ),
                ),
                const SizedBox(height: 6),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: ['智能选择', '飞机', '高铁/火车', '自驾']
                      .map(
                        (mode) => ChoiceChip(
                          label: Text(mode),
                          selected: transportMode == mode,
                          onSelected: busy
                              ? null
                              : (_) => setState(() => transportMode = mode),
                        ),
                      )
                      .toList(),
                ),
                const SizedBox(height: 24),
                const Align(
                  alignment: Alignment.centerLeft,
                  child: Text(
                    '旅行总预算',
                    style: TextStyle(
                      fontSize: 17,
                      fontWeight: FontWeight.w700,
                      color: _ink,
                    ),
                  ),
                ),
                const SizedBox(height: 6),
                const Align(
                  alignment: Alignment.centerLeft,
                  child: Text(
                    '所有同行人的交通、住宿、餐饮和游玩费用',
                    style: TextStyle(fontSize: 12, color: _muted),
                  ),
                ),
                const SizedBox(height: 10),
                TextFormField(
                  controller: budget,
                  keyboardType: const TextInputType.numberWithOptions(
                    decimal: true,
                  ),
                  style: const TextStyle(
                    fontSize: 24,
                    fontWeight: FontWeight.w700,
                    color: _ink,
                  ),
                  decoration: _budgetInput('例如 5000', '元 / 全员'),
                  validator: (v) {
                    final n = double.tryParse(v ?? '');
                    return n == null || !n.isFinite || n <= 0 || n > 1000000
                        ? '请填写有效预算'
                        : null;
                  },
                ),
                const SizedBox(height: 20),
                const Align(
                  alignment: Alignment.centerLeft,
                  child: Text(
                    '住宿偏好预算',
                    style: TextStyle(
                      fontSize: 15,
                      fontWeight: FontWeight.w600,
                      color: _ink,
                    ),
                  ),
                ),
                const SizedBox(height: 6),
                const Align(
                  alignment: Alignment.centerLeft,
                  child: Text(
                    '选填，包含在旅行总预算内',
                    style: TextStyle(fontSize: 12, color: _muted),
                  ),
                ),
                const SizedBox(height: 10),
                TextFormField(
                  controller: hotelBudget,
                  keyboardType: const TextInputType.numberWithOptions(
                    decimal: true,
                  ),
                  decoration: _budgetInput('不限', '元 / 间 / 晚'),
                  validator: (v) {
                    if (v == null || v.isEmpty) return null;
                    final n = double.tryParse(v);
                    return n == null || !n.isFinite || n <= 0 || n > 100000
                        ? '请填写有效住宿预算'
                        : null;
                  },
                ),
              ],
            ),
          ),
          const Text(
            '这次，想怎么逛？',
            style: TextStyle(
              color: _ink,
              fontSize: 18,
              fontWeight: FontWeight.bold,
            ),
          ),
          const SizedBox(height: 10),
          Wrap(
            spacing: 8,
            runSpacing: 6,
            children: _preferences
                .map(
                  (p) => FilterChip(
                    label: Text(p),
                    selected: chosen.contains(p),
                    onSelected: busy
                        ? null
                        : (v) => setState(
                            () => v ? chosen.add(p) : chosen.remove(p),
                          ),
                  ),
                )
                .toList(),
          ),
          _note(
            '预算包含往返交通预留。请填写出发地；当前可查询地图路线，机票/高铁班次、实时票价和免费托运行李需接入票务数据后才能准确提供。',
          ),
          if (error != null) _note(error!, warning: true),
          if (busy)
            const Padding(
              padding: EdgeInsets.all(12),
              child: LinearProgressIndicator(),
            ),
          const SizedBox(height: 20),
        ],
      ),
    ),
    bottomNavigationBar: SafeArea(
      top: false,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(20, 10, 20, 16),
        child: FilledButton.icon(
          onPressed: busy || service == null ? null : submit,
          icon: const Icon(Icons.explore_outlined),
          label: Text(busy ? '正在处理，请稍候…' : '让喵伴规划'),
        ),
      ),
    ),
  );
}

class TravelHistoryPage extends StatefulWidget {
  const TravelHistoryPage({super.key});
  @override
  State<TravelHistoryPage> createState() => _TravelHistoryPageState();
}

class _TravelHistoryPageState extends State<TravelHistoryPage>
    with _TravelConnection<TravelHistoryPage> {
  List<Map<String, dynamic>> plans = [];
  bool busy = true;
  @override
  void connected() {
    load();
  }

  Future<void> load() async {
    if (service == null) return;
    setState(() {
      busy = true;
      error = null;
    });
    await attempt(() async {
      final data = await service!.get('/plans');
      if (mounted) setState(() => plans = _maps(data['items']));
    });
    if (mounted) setState(() => busy = false);
  }

  Future<void> remove(String id) async {
    final yes = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('删除此旅行计划？'),
        content: const Text('行程与生成的路线图会一并删除。'),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(c, false),
            child: const Text('保留'),
          ),
          TextButton(
            onPressed: () => Navigator.pop(c, true),
            child: const Text('删除'),
          ),
        ],
      ),
    );
    if (yes == true && mounted) {
      await attempt(() async {
        await service!.delete(id);
        await load();
      });
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: const Text('我的旅行手账'),
      actions: [IconButton(onPressed: load, icon: const Icon(Icons.refresh))],
    ),
    body: RefreshIndicator(
      onRefresh: load,
      child: ListView(
        padding: const EdgeInsets.all(20),
        children: [
          if (busy && service != null) const LinearProgressIndicator(),
          if (error != null) _note(error!, warning: true),
          if (!busy && error == null && plans.isEmpty)
            _note('还没有旅行计划。选一个想去的城市，让喵伴陪你开始。'),
          ...plans.map((p) {
            final r = p['requirements'] as Map? ?? p['request'] as Map? ?? {};
            return _sheet(
              child: ListTile(
                contentPadding: EdgeInsets.zero,
                leading: const Icon(Icons.map_outlined, color: _ink),
                title: Text(r['destination']?.toString() ?? '旅行规划'),
                subtitle: Text(
                  '${r['days'] ?? ""} 天 · ${p['stage']}\n${p['updated_at']}',
                ),
                trailing: IconButton(
                  onPressed: () => remove(p['id'] as String),
                  icon: const Icon(Icons.delete_outline),
                ),
                onTap: () async {
                  await context.push('/travel/plan/${p['id']}');
                  if (mounted) load();
                },
              ),
            );
          }),
        ],
      ),
    ),
  );
}

class TravelDetailPage extends StatefulWidget {
  const TravelDetailPage({super.key, required this.id});
  final String id;
  @override
  State<TravelDetailPage> createState() => _TravelDetailPageState();
}

class _TravelDetailPageState extends State<TravelDetailPage>
    with _TravelConnection<TravelDetailPage>, WidgetsBindingObserver {
  Map<String, dynamic>? plan;
  Timer? timer;
  bool fetching = false, action = false;
  int selected = 0;
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void connected() {
    load();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    timer?.cancel();
    if (state == AppLifecycleState.resumed) load();
  }

  Future<void> load() async {
    if (fetching || service == null || !mounted) return;
    fetching = true;
    timer?.cancel();
    await attempt(() async {
      final value = await service!.get('/plans/${widget.id}');
      if (mounted) {
        setState(() {
          plan = value;
          error = null;
        });
      }
    });
    fetching = false;
    if (mounted &&
        plan != null &&
        !['completed', 'failed', 'cancelled'].contains(plan!['state']) &&
        error == null) {
      timer = Timer(const Duration(seconds: 3), load);
    }
  }

  Future<void> command(String name) async {
    if (action || service == null) return;
    setState(() => action = true);
    await attempt(() async {
      final value = await service!.post('/plans/${widget.id}/$name');
      if (!mounted) return;
      if (name == 'retry') {
        context.pushReplacement('/travel/plan/${value['id']}');
      } else {
        await load();
      }
    });
    if (mounted) setState(() => action = false);
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    timer?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final p = plan;
    final days = _maps(p?['days']);
    final r = p?['requirements'] as Map? ?? {};
    final done =
        p != null && ['completed', 'failed', 'cancelled'].contains(p['state']);
    final failed = p?['state'] == 'failed';
    final cancelled = p?['state'] == 'cancelled';
    // 历史任务也按最终状态显示，避免旧后端留下“失败但仍在搜索”的标题。
    final stageTitle = failed
        ? '规划暂未完成'
        : cancelled
        ? '本次规划已取消'
        : p?['stage']?.toString() ?? '规划中';
    final day = days.isEmpty
        ? null
        : days[selected.clamp(0, days.length - 1).toInt()];
    return Scaffold(
      appBar: AppBar(
        title: Text('${r['destination'] ?? "喵伴"} · 旅行手账'),
        actions: [IconButton(onPressed: load, icon: const Icon(Icons.refresh))],
      ),
      body: ListView(
        padding: const EdgeInsets.all(20),
        children: [
          if (error != null) _note(error!, warning: true),
          if (p == null && error == null)
            const Center(child: CircularProgressIndicator()),
          if (p != null) ...[
            _sheet(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      ClipOval(
                        child: Image.asset(
                          failed
                              ? 'assets/emotes/sad.gif'
                              : done
                              ? 'assets/emotes/smile.gif'
                              : 'assets/emotes/ponder.gif',
                          width: 48,
                          height: 48,
                        ),
                      ),
                      const SizedBox(width: 12),
                      Expanded(
                        child: Text(
                          stageTitle,
                          style: const TextStyle(
                            fontSize: 21,
                            fontWeight: FontWeight.bold,
                            color: _ink,
                          ),
                        ),
                      ),
                    ],
                  ),
                  if (!done) ...[
                    const SizedBox(height: 14),
                    const LinearProgressIndicator(),
                    const SizedBox(height: 8),
                    const Text('阶段来自真实后台任务，可离开页面后从历史继续查看。'),
                    TextButton(
                      onPressed: action ? null : () => command('cancel'),
                      child: const Text('取消规划'),
                    ),
                  ],
                  if (p['summary'] != null)
                    Padding(
                      padding: const EdgeInsets.symmetric(vertical: 16),
                      child: Text(
                        p['summary'] as String,
                        style: const TextStyle(
                          fontSize: 14,
                          height: 1.6,
                          color: _muted,
                        ),
                      ),
                    ),
                  if (r.isNotEmpty)
                    Wrap(
                      spacing: 8,
                      runSpacing: 8,
                      children: [
                        for (final label in [
                          '${r['start_date']}',
                          '${r['days']} 天 · ${r['people']} 人',
                          '总预算 ¥${_money(r['budget'])}',
                        ])
                          Container(
                            padding: const EdgeInsets.symmetric(
                              horizontal: 10,
                              vertical: 6,
                            ),
                            decoration: BoxDecoration(
                              color: const Color(0xffedf5fa),
                              borderRadius: BorderRadius.circular(10),
                            ),
                            child: Text(
                              label,
                              style: const TextStyle(
                                color: _ink,
                                fontSize: 12,
                                fontWeight: FontWeight.w600,
                              ),
                            ),
                          ),
                      ],
                    ),
                ],
              ),
            ),
            if (p['error'] != null) _note(p['error'].toString(), warning: true),
            if (failed)
              _note(
                '中断环节：${p['failed_stage'] ?? p['stage'] ?? '旅行规划'}。修复后点击“重新生成”可创建新行程；已有记录会保留。',
              ),
            ...((p['warnings'] as List?) ?? [])
                .where(
                  (w) =>
                      !w.toString().contains('跨城交通') &&
                      !w.toString().contains('跨城火车'),
                )
                .map(
                  (w) => _note(
                    w.toString(),
                    warning: !w.toString().contains('天气预报未覆盖'),
                  ),
                ),
            if (p['transport'] is Map) _transportCard(p['transport'] as Map, r),
            if (done && p['transport'] is Map)
              Align(
                alignment: Alignment.centerRight,
                child: TextButton.icon(
                  onPressed: action ? null : () => command('transport/refresh'),
                  icon: action
                      ? const SizedBox(
                          width: 16,
                          height: 16,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : const Icon(Icons.refresh, size: 18),
                  label: const Text('刷新航班与交通'),
                ),
              ),
            if (done)
              Wrap(
                spacing: 8,
                children: [
                  OutlinedButton.icon(
                    onPressed: action ? null : () => command('retry'),
                    icon: const Icon(Icons.refresh),
                    label: const Text('重新生成'),
                  ),
                  OutlinedButton.icon(
                    onPressed: () => context.push(
                      '/travel/new',
                      extra: r.isNotEmpty
                          ? Map<String, dynamic>.from(r)
                          : p['request'],
                    ),
                    icon: const Icon(Icons.edit_outlined),
                    label: const Text('修改参数'),
                  ),
                ],
              ),
            if (days.isNotEmpty) ...[
              const SizedBox(height: 12),
              Wrap(
                spacing: 8,
                children: List.generate(
                  days.length,
                  (i) => ChoiceChip(
                    label: Text('Day ${i + 1}'),
                    selected: selected == i,
                    onSelected: (_) => setState(() => selected = i),
                  ),
                ),
              ),
              const SizedBox(height: 14),
            ],
            if (day != null) ...[
              if (_maps(day['stops']).isEmpty) _note('当日暂无已核验地点，可作为自由活动日。'),
              ..._maps(day['stops']).asMap().entries.expand((entry) {
                final poi = entry.value;
                final legs = _maps(day['legs']);
                return <Widget>[
                  _sheet(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          '${poi['suggested_time']}   ${entry.key + 1}. ${poi['name']}',
                          style: const TextStyle(
                            fontSize: 18,
                            color: _ink,
                            fontWeight: FontWeight.bold,
                          ),
                        ),
                        const SizedBox(height: 8),
                        Text('${poi['address']}'),
                        Text('建议停留 ${poi['stay_minutes']} 分钟'),
                        Text('开放时间：${poi['opening_hours'] ?? "未提供，请向场馆确认"}'),
                        if (poi['hours_note'] != null)
                          Text(
                            poi['hours_note'].toString(),
                            style: const TextStyle(color: _muted, fontSize: 12),
                          ),
                        TextButton.icon(
                          onPressed: () => attempt(() => _openMap(poi)),
                          icon: const Icon(Icons.navigation_outlined),
                          label: const Text('查看地点 / 导航'),
                        ),
                      ],
                    ),
                  ),
                  if (entry.key < legs.length) _leg(legs[entry.key]),
                ];
              }),
              ...((day['notes'] as List?) ?? []).map(
                (n) => _note(n.toString()),
              ),
              FilledButton.icon(
                onPressed: () => context.push(
                  '/travel/plan/${widget.id}/map?day=${day['day']}',
                ),
                icon: const Icon(Icons.map),
                label: const Text('打开路线地图与旅行手账'),
              ),
            ],
            const SizedBox(height: 22),
            const Text(
              '住在方便的地方',
              style: TextStyle(
                fontSize: 21,
                fontWeight: FontWeight.bold,
                color: _ink,
              ),
            ),
            if (p['state'] == 'completed' && _maps(p['hotels']).isEmpty)
              _note('暂无可用酒店候选，住宿仍需另行安排。'),
            ..._maps(p['hotels']).map(
              (h) => _sheet(
                child: ExpansionTile(
                  tilePadding: EdgeInsets.zero,
                  title: Text(h['name'].toString()),
                  subtitle: Text(h['address'].toString()),
                  children: [
                    _note(h['price_note'].toString()),
                    if (h['budget_per_night'] != null)
                      Text('你的每间每晚预算：¥${h['budget_per_night']}（待核实匹配）'),
                    ..._maps(h['commutes']).map(
                      (c) => ListTile(
                        title: Text('Day ${c['day']} → ${c['destination']}'),
                        subtitle: Text(
                          c['route'] is Map
                              ? '驾车参考 ${_metric(c['route'] as Map)}'
                              : '未取得路线，不能估算通勤',
                        ),
                      ),
                    ),
                    ..._maps(h['surroundings']).map(
                      (s) => ListTile(
                        dense: true,
                        title: Text('周边 · ${s['name']}'),
                        onTap: () => attempt(() => _openMap(s)),
                      ),
                    ),
                    TextButton(
                      onPressed: () => attempt(() => _openMap(h)),
                      child: const Text('查看酒店位置'),
                    ),
                  ],
                ),
              ),
            ),
            if (p['budget'] is Map)
              _sheet(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Text(
                      '预算备忘',
                      style: TextStyle(
                        fontSize: 20,
                        color: _ink,
                        fontWeight: FontWeight.bold,
                      ),
                    ),
                    Text('平均每日全员额度：¥${p['budget']['per_day']}'),
                    if (p['transport'] is Map &&
                        p['transport']['round_trip_estimate'] != null)
                      Text(
                        '往返大交通地图票价参考：¥${p['transport']['round_trip_estimate']}（全员估算，尚需确认余票）',
                      ),
                    if (p['budget']['transport_reserve'] != null)
                      Text(
                        '往返大交通预留：¥${p['budget']['transport_reserve']}（每人约 ¥${p['budget']['transport_reserve_per_person']}，不是实时报价）',
                      ),
                    ...((p['budget']['allocation'] as Map?) ?? {}).entries.map(
                      (e) => Text('${e.key}：¥${e.value}（建议）'),
                    ),
                    _note(p['budget']['note'].toString()),
                  ],
                ),
              ),
            if (p['weather'] is Map) _weather(p['weather'] as Map),
            _sheet(
              child: ExpansionTile(
                title: const Text('执行记录与数据来源'),
                children: [
                  ..._maps(p['stages']).map(
                    (s) => ListTile(
                      dense: true,
                      title: Text(s['title'].toString()),
                      subtitle: Text(s['at'].toString()),
                    ),
                  ),
                  ..._maps(p['audit']).map(
                    (a) => ListTile(
                      dense: true,
                      leading: Icon(
                        a['success'] == true
                            ? Icons.check_circle_outline
                            : Icons.error_outline,
                      ),
                      title: Text(a['tool'].toString()),
                      subtitle: Text(
                        '${a['source']} · ${a['duration_ms']} ms\n${a['at']}',
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ],
        ],
      ),
    );
  }

  Widget _leg(Map leg) => _sheet(
    child: ExpansionTile(
      tilePadding: EdgeInsets.zero,
      leading: const Icon(Icons.route, color: _ink),
      title: Text(
        '${_mode[leg['recommended']['mode']]} · ${_metric(leg['recommended'] as Map)}',
      ),
      subtitle: Text(leg['reason'].toString()),
      children: [
        ..._maps(leg['alternatives']).map(
          (r) => ListTile(
            title: Text('${_mode[r['mode']]} · ${_metric(r)}'),
            subtitle: Text(
              [
                ...(r['instructions'] as List? ?? []),
                if (r['price'] != null) '地图返回票价：${r['price']} 元（出行时确认）',
                '${r['source']} · ${r['fetched_at']}',
              ].join('\n'),
            ),
          ),
        ),
        ..._maps(leg['unavailable'])
            .map((u) => Text('${_mode[u['mode']]}：${u['reason']}')),
        _note(leg['taxi_note'].toString()),
      ],
    ),
  );
  Widget _weather(Map weather) => _sheet(
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const Text(
          '天气备忘',
          style: TextStyle(
            fontSize: 20,
            color: _ink,
            fontWeight: FontWeight.bold,
          ),
        ),
        ..._maps((weather['data'] as Map?)?['forecasts']).map(
          (f) => Text(
            '${f['date']}  ${f['text_day'] ?? ""}  ${f['low'] ?? "?"}～${f['high'] ?? "?"}℃',
          ),
        ),
        _note(weather['note'].toString()),
        Text(
          '${weather['source']} · ${weather['fetched_at']}',
          style: const TextStyle(fontSize: 12),
        ),
      ],
    ),
  );
}

class TravelMapPage extends StatefulWidget {
  const TravelMapPage({super.key, required this.id, this.day = 1});
  final String id;
  final int day;
  @override
  State<TravelMapPage> createState() => _TravelMapPageState();
}

class _TravelMapPageState extends State<TravelMapPage>
    with _TravelConnection<TravelMapPage> {
  Map<String, dynamic>? plan;
  Uint8List? bytes;
  late int selected = widget.day;
  bool practical = false, loading = false, exporting = false;
  WebViewController? web;
  Map<String, dynamic>? poi;
  int revision = 0;
  String? webError;
  @override
  void connected() {
    load();
  }

  Future<void> load() async {
    if (service == null) return;
    final generation = ++revision;
    setState(() {
      loading = true;
      error = null;
      bytes = null;
    });
    try {
      final p = await service!.get('/plans/${widget.id}');
      final days = _maps(p['days']);
      final day = days.where((d) => d['day'] == selected).firstOrNull;
      final image = day?['map'] != null
          ? await service!.image(widget.id, selected)
          : null;
      if (!mounted || generation != revision) return;
      setState(() {
        plan = p;
        bytes = image;
      });
      final stops = _maps(day?['stops']);
      if (stops.isNotEmpty) {
        selectPoi(stops.first);
      } else {
        setState(() {
          poi = null;
          web = null;
        });
      }
    } catch (e) {
      if (mounted && generation == revision) {
        setState(() => error = travelError(e));
      }
    } finally {
      if (mounted && generation == revision) setState(() => loading = false);
    }
  }

  void selectPoi(Map<String, dynamic> value) {
    final uri = Uri.tryParse(value['map_url']?.toString() ?? '');
    if (uri == null ||
        uri.scheme != 'https' ||
        uri.host != 'api.map.baidu.com') {
      return;
    }
    final controller = WebViewController()
      ..setJavaScriptMode(JavaScriptMode.unrestricted)
      ..setNavigationDelegate(
        NavigationDelegate(
          onNavigationRequest: (request) {
            final u = Uri.tryParse(request.url);
            return u != null &&
                    u.scheme == 'https' &&
                    (u.host == 'baidu.com' || u.host.endsWith('.baidu.com'))
                ? NavigationDecision.navigate
                : NavigationDecision.prevent;
          },
          onWebResourceError: (e) {
            if (mounted && e.isForMainFrame == true) {
              setState(() => webError = '百度地图页面暂不可用，可点击下方按钮在浏览器打开');
            }
          },
        ),
      );
    setState(() {
      poi = value;
      web = controller;
      webError = null;
    });
    attempt(() => controller.loadRequest(uri));
  }

  Future<void> export(bool share) async {
    if (bytes == null || exporting) return;
    setState(() => exporting = true);
    await attempt(() async {
      final folder = await getTemporaryDirectory();
      final file = File('${folder.path}/miaotravel-${widget.id}-$selected.png');
      await file.writeAsBytes(bytes!);
      if (share) {
        await SharePlus.instance.share(
          ShareParams(files: [XFile(file.path)], text: '喵伴旅行 · 我的旅行路线手账'),
        );
      } else {
        await const MethodChannel('cn.miaoban/device')
            .invokeMethod('exportImage', {'path': file.path});
        notice('已保存到系统相册 Pictures/Miaoban');
      }
    });
    if (mounted) setState(() => exporting = false);
  }

  @override
  Widget build(BuildContext context) {
    final days = _maps(plan?['days']);
    final day = days.where((d) => d['day'] == selected).firstOrNull;
    final stops = _maps(day?['stops']);
    return Scaffold(
      appBar: AppBar(
        title: const Text('旅行地图'),
        actions: [IconButton(onPressed: load, icon: const Icon(Icons.refresh))],
      ),
      body: Column(
        children: [
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16),
            child: Row(
              children: [
                Expanded(
                  child: Text(
                    '${plan?['requirements']?['destination'] ?? ""} · Day $selected',
                    style: const TextStyle(
                      fontWeight: FontWeight.bold,
                      color: _ink,
                    ),
                  ),
                ),
                ChoiceChip(
                  label: const Text('手账图'),
                  selected: !practical,
                  onSelected: (_) => setState(() => practical = false),
                ),
                const SizedBox(width: 8),
                ChoiceChip(
                  label: const Text('实用地图'),
                  selected: practical,
                  onSelected: (_) => setState(() => practical = true),
                ),
              ],
            ),
          ),
          if (loading) const LinearProgressIndicator(),
          if (error != null)
            Padding(
              padding: const EdgeInsets.all(12),
              child: _note(error!, warning: true),
            ),
          if (practical && webError != null) _note(webError!, warning: true),
          Expanded(
            child: practical
                ? web == null
                      ? const Center(child: Text('暂无可展示地点'))
                      : WebViewWidget(key: ValueKey(web), controller: web!)
                : bytes == null
                ? const Center(child: Text('当日手账图尚未生成，请查看行程中的提示'))
                : InteractiveViewer(
                    minScale: 0.6,
                    maxScale: 5,
                    child: Center(
                      child: Image.memory(bytes!, fit: BoxFit.contain),
                    ),
                  ),
          ),
          SafeArea(
            top: false,
            child: Container(
              padding: const EdgeInsets.all(12),
              color: Colors.white,
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  SingleChildScrollView(
                    scrollDirection: Axis.horizontal,
                    child: Row(
                      children: days
                          .map(
                            (d) => Padding(
                              padding: const EdgeInsets.only(right: 8),
                              child: ChoiceChip(
                                label: Text('Day ${d['day']}'),
                                selected: selected == d['day'],
                                onSelected: loading
                                    ? null
                                    : (_) {
                                        setState(
                                          () => selected = d['day'] as int,
                                        );
                                        load();
                                      },
                              ),
                            ),
                          )
                          .toList(),
                    ),
                  ),
                  if (practical)
                    SingleChildScrollView(
                      scrollDirection: Axis.horizontal,
                      child: Row(
                        children: stops
                            .map(
                              (p) => TextButton(
                                onPressed: () => selectPoi(p),
                                child: Text(
                                  '${stops.indexOf(p) + 1}. ${p['name']}',
                                ),
                              ),
                            )
                            .toList(),
                      ),
                    ),
                  if (practical && poi != null)
                    Text(
                      '${poi!['name']} · ${poi!['address']}',
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                    ),
                  const Text(
                    '手账图为路线示意；实用地图由百度地图提供。',
                    style: TextStyle(color: _muted, fontSize: 12),
                  ),
                  Wrap(
                    spacing: 12,
                    children: [
                      TextButton.icon(
                        onPressed: poi == null
                            ? null
                            : () => attempt(() => _openMap(poi!)),
                        icon: const Icon(Icons.navigation_outlined),
                        label: const Text('导航'),
                      ),
                      TextButton.icon(
                        onPressed: bytes == null || exporting
                            ? null
                            : () => export(false),
                        icon: const Icon(Icons.download_outlined),
                        label: const Text('保存图片'),
                      ),
                      TextButton.icon(
                        onPressed: bytes == null || exporting
                            ? null
                            : () => export(true),
                        icon: const Icon(Icons.share_outlined),
                        label: const Text('分享'),
                      ),
                    ],
                  ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}
