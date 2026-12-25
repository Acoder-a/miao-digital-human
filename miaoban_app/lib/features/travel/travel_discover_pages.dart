import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'package:webview_flutter/webview_flutter.dart';

import '../../app/app_controller.dart';
import '../../services/api/travel_service.dart';

class _TravelPalette {
  const _TravelPalette({
    required this.dark,
    required this.bg,
    required this.surface,
    required this.surfaceAlt,
    required this.border,
    required this.ink,
    required this.text,
    required this.muted,
  });

  final bool dark;
  final Color bg;
  final Color surface;
  final Color surfaceAlt;
  final Color border;
  final Color ink;
  final Color text;
  final Color muted;

  factory _TravelPalette.of(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    if (isDark) {
      return const _TravelPalette(
        dark: true,
        bg: Color(0xff0d151c),
        surface: Color(0xff16212b),
        surfaceAlt: Color(0xff1e2d3a),
        border: Color(0xff273847),
        ink: Color(0xff7ec8ee),
        text: Color(0xffeaf2f8),
        muted: Color(0xff94a8b8),
      );
    }
    return const _TravelPalette(
      dark: false,
      bg: Color(0xfff5f9fc),
      surface: Colors.white,
      surfaceAlt: Color(0xffedf5fa),
      border: Color(0xffdce8f0),
      ink: Color(0xff345f78),
      text: Color(0xff0f172a),
      muted: Color(0xff647987),
    );
  }
}

List<Map<String, dynamic>> _asMaps(dynamic raw) =>
    (raw as List? ?? const [])
        .whereType<Map>()
        .map((e) => Map<String, dynamic>.from(e))
        .toList();

String _coverAsset(Map<String, dynamic> spot) {
  final raw = spot['cover_asset']?.toString() ?? '';
  if (raw.startsWith('assets/travel_maps/')) return raw;
  final theme = spot['cover_theme']?.toString() ?? 'urban';
  return 'assets/travel_maps/map-$theme.jpg';
}

/// 为景点详情页生成多路线 + 多交通模式 + 实景漫画/卫星切换 + 实时天气 + 沿路漫游的 Leaflet 导览 HTML。
String buildSpotComicMapHtml({
  required String spotName,
  required List<double> center,
  required int zoom,
  required List<Map<String, dynamic>> nodes,
  required Map<String, dynamic>? activeRoute,
  required Map<String, dynamic>? routeMcp,
  required Map<String, dynamic>? weather,
  required String travelMode,
  required String mapStyle,
}) {
  final payload = jsonEncode({
    'spotName': spotName,
    'center': center,
    'zoom': zoom,
    'nodes': nodes,
    'activeRoute': activeRoute,
    'routeMcp': routeMcp,
    'weather': weather,
    'travelMode': travelMode,
    'mapStyle': mapStyle,
  });

  return '''<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no" />
  <link rel="stylesheet" href="https://cdn.staticfile.net/leaflet/1.9.4/leaflet.min.css" />
  <script src="https://cdn.staticfile.net/leaflet/1.9.4/leaflet.min.js"></script>
  <style>
    * { box-sizing: border-box; margin: 0; padding: 0; }
    html, body, #map { width: 100%; height: 100%; overflow: hidden; font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", sans-serif; }
    .style-comic .leaflet-tile-pane {
      filter: saturate(1.45) contrast(1.06) brightness(1.03) hue-rotate(-5deg);
    }
    .hud-top { position: fixed; top: 8px; left: 8px; right: 8px; z-index: 800; display: flex; flex-direction: column; gap: 6px; pointer-events: none; }
    .cartouche { align-self: flex-start; pointer-events: auto; background: rgba(255,255,255,0.95); border: 1.5px solid #dbeafe; border-radius: 13px; padding: 7px 11px; box-shadow: 0 5px 14px rgba(15,23,42,0.14); }
    .cartouche-tag { font-size: 10px; color: #2563eb; font-weight: 700; }
    .cartouche-title { font-size: 14px; font-weight: 800; color: #0f172a; margin-top: 1px; }
    .weather-pill { align-self: flex-start; pointer-events: auto; background: rgba(15,23,42,0.85); color: #fff; border-radius: 11px; padding: 6px 10px; font-size: 11.5px; line-height: 1.4; box-shadow: 0 4px 12px rgba(15,23,42,0.22); }
    .comic-marker-wrap { background: transparent; border: none; }
    .comic-pin { display: flex; flex-direction: column; align-items: center; transform: translateY(-6px); }
    .comic-pin-head { display: inline-flex; align-items: center; gap: 3px; padding: 3px 8px; border-radius: 999px; color: #fff; font-weight: 800; font-size: 11.5px; border: 2px solid #fff; box-shadow: 0 3px 10px rgba(15,23,42,0.28); }
    .comic-pin.is-selected .comic-pin-head { transform: scale(1.14); box-shadow: 0 5px 15px rgba(37,99,235,0.45); }
    .comic-pin-tail { width: 0; height: 0; border-left: 5px solid transparent; border-right: 5px solid transparent; border-top: 6px solid #7c3aed; margin-top: -1px; }
    .comic-pin-label { margin-top: 2px; background: rgba(255,255,255,0.95); color: #0f172a; padding: 2px 6px; border-radius: 7px; font-size: 10.5px; font-weight: 700; white-space: nowrap; max-width: 126px; overflow: hidden; text-overflow: ellipsis; box-shadow: 0 2px 6px rgba(15,23,42,0.16); }
    .comic-pin-label.active { background: #2563eb; color: #fff; }
    .shuttle-div-icon { background: transparent; border: none; }
    .shuttle-ball { width: 28px; height: 28px; border-radius: 50%; border: 2px solid #fff; display: flex; align-items: center; justify-content: center; font-size: 14px; box-shadow: 0 4px 12px rgba(15,23,42,0.34); }
    .node-card { position: fixed; left: 8px; right: 8px; bottom: 8px; z-index: 900; background: rgba(255,255,255,0.97); border-radius: 15px; padding: 11px 13px; border: 1px solid #e2e8f0; box-shadow: 0 10px 24px rgba(15,23,42,0.22); display: none; }
    .node-card.show { display: block; }
    .nc-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 8px; }
    .nc-badges { display: flex; gap: 5px; flex-wrap: wrap; margin-bottom: 4px; }
    .nc-badge { font-size: 10.5px; font-weight: 700; padding: 2px 7px; border-radius: 999px; background: #eff6ff; color: #1d4ed8; }
    .nc-badge.must { background: #fef2f2; color: #dc2626; }
    .nc-title { font-size: 15px; font-weight: 800; color: #0f172a; }
    .nc-close { border: none; background: #f1f5f9; color: #475569; width: 24px; height: 24px; border-radius: 50%; font-size: 15px; cursor: pointer; }
    .nc-desc { font-size: 12px; color: #475569; margin-top: 4px; line-height: 1.45; }
    .nc-tip { margin-top: 7px; background: #fefce8; border: 1px solid #fef08a; border-radius: 9px; padding: 6px 9px; font-size: 11.5px; color: #854d0e; line-height: 1.45; }
    .nc-next { margin-top: 7px; display: flex; justify-content: space-between; align-items: center; gap: 8px; font-size: 11.5px; color: #0f172a; background: #f8fafc; padding: 6px 9px; border-radius: 9px; }
    .nc-next button { border: none; background: #2563eb; color: #fff; border-radius: 999px; padding: 4px 10px; font-size: 11.5px; font-weight: 700; cursor: pointer; }
  </style>
</head>
<body class="style-${mapStyle == 'satellite' ? 'satellite' : 'comic'}">
  <div id="map"></div>
  <div class="hud-top">
    <div class="cartouche">
      <div class="cartouche-tag" id="hudTag">真实地理坐标 · 实景导览</div>
      <div class="cartouche-title" id="hudTitle"></div>
    </div>
    <div class="weather-pill" id="weatherPill" style="display:none"></div>
  </div>
  <div class="node-card" id="nodeCard"></div>
  <script>
    const DATA = $payload;
    const ROUTE_COLOR = (DATA.activeRoute && DATA.activeRoute.color) || '#8b5cf6';
    let mapStyle = DATA.mapStyle || 'comic';
    let travelMode = DATA.travelMode || 'walking';
    const stops = (DATA.activeRoute && DATA.activeRoute.stops) || DATA.nodes.map(n => n.id);
    let selectedId = stops.length ? stops[0] : (DATA.nodes.length ? DATA.nodes[0].id : null);
    let baseLayers = [];
    let overlayLayer = null;
    let routeLatLngs = [];
    let shuttleMarker = null;
    let shuttleProgress = 0;
    let cruiseTimer = null;
    let cruiseIndex = 0;

    function fmtKm(m) {
      const n = Number(m || 0);
      if (n <= 0) return '';
      return n < 1000 ? (n + 'm') : ((n / 1000).toFixed(1) + 'km');
    }
    function modeLabel(m) { return m === 'driving' ? '驾车' : (m === 'riding' ? '骑行' : '步行'); }
    function modeEmoji(m) { return m === 'driving' ? '🚗' : (m === 'riding' ? '🚲' : '🚌'); }
    function iconForType(t) {
      const mp = { palace:'🏛️', pagoda:'🗼', pavilion:'⛩️', stage:'🎭', gate:'🚪', metro:'🚇', cablecar:'🎢', lake:'🌊', food:'🍜', nature:'⛰️', viewpoint:'📸' };
      return mp[t] || '📍';
    }
    function nodeById(id) { return DATA.nodes.find(n => n.id === id) || null; }
    function legBetween(a, b) { return (DATA.routeMcp && DATA.routeMcp.legs || []).find(l => l.from_id === a && l.to_id === b) || null; }

    const map = L.map('map', { center: DATA.center || [32.06, 118.85], zoom: DATA.zoom || 15, zoomControl: false, attributionControl: false });
    L.control.zoom({ position: 'bottomright' }).addTo(map);
    overlayLayer = L.layerGroup().addTo(map);

    function applyTiles(style) {
      mapStyle = style;
      document.body.className = 'style-' + style;
      for (const tl of baseLayers) map.removeLayer(tl);
      baseLayers = [];
      if (style === 'satellite') {
        const sat = L.tileLayer('https://webst0{s}.is.autonavi.com/appmaptile?style=6&x={x}&y={y}&z={z}', { subdomains: ['1','2','3','4'], maxZoom: 18, minZoom: 10 }).addTo(map);
        const lbl = L.tileLayer('https://webst0{s}.is.autonavi.com/appmaptile?style=8&x={x}&y={y}&z={z}', { subdomains: ['1','2','3','4'], maxZoom: 18, minZoom: 10 }).addTo(map);
        baseLayers = [sat, lbl];
      } else {
        const vec = L.tileLayer('https://webrd0{s}.is.autonavi.com/appmaptile?lang=zh_cn&size=1&scale=2&style=8&x={x}&y={y}&z={z}', { subdomains: ['1','2','3','4'], maxZoom: 18, minZoom: 10 }).addTo(map);
        baseLayers = [vec];
      }
    }

    function renderCard() {
      const box = document.getElementById('nodeCard');
      const node = nodeById(selectedId);
      if (!node) { box.classList.remove('show'); return; }
      const stepIdx = stops.indexOf(node.id);
      const nextId = stepIdx >= 0 && stepIdx + 1 < stops.length ? stops[stepIdx + 1] : null;
      const nextNode = nextId ? nodeById(nextId) : null;
      const leg = nextNode ? legBetween(node.id, nextNode.id) : null;
      box.innerHTML = `
        <div class="nc-head">
          <div>
            <div class="nc-badges">
              \${stepIdx >= 0 ? '<span class="nc-badge">路线第 ' + (stepIdx + 1) + ' 站</span>' : ''}
              \${node.is_must ? '<span class="nc-badge must">必打卡</span>' : ''}
              <span class="nc-badge">停留约 \${node.stay_min || 40} 分钟</span>
            </div>
            <div class="nc-title">\${node.name}</div>
          </div>
          <button class="nc-close" onclick="closeCard()">×</button>
        </div>
        <div class="nc-desc">\${node.desc || node.highlight || ''}</div>
        \${node.photo_tip ? '<div class="nc-tip">📸 拍照与游玩贴士：' + node.photo_tip + '</div>' : ''}
        \${nextNode ? `<div class="nc-next">
          <span>下一站：<b>\${nextNode.name}</b>\${leg && leg.distance_m ? '（' + modeLabel(travelMode) + ' ' + fmtKm(leg.distance_m) + ' · 约 ' + leg.duration_min + ' 分）' : ''}</span>
          <button onclick="focusNode('\${nextNode.id}')">前往 →</button>
        </div>` : ''}
      `;
      box.classList.add('show');
    }

    window.closeCard = function() { selectedId = null; document.getElementById('nodeCard').classList.remove('show'); renderOverlays(); };
    window.focusNode = function(id) {
      const n = nodeById(id);
      if (!n) return;
      selectedId = id;
      renderOverlays();
      renderCard();
      map.flyTo([n.lat, n.lng], Math.max(map.getZoom(), 16), { duration: 0.65 });
    };
    window.setMapStyle = function(style) { applyTiles(style); };
    window.fitAll = function() {
      if (cruiseTimer) { clearInterval(cruiseTimer); cruiseTimer = null; }
      const pts = routeLatLngs.length >= 2 ? routeLatLngs : DATA.nodes.map(n => [n.lat, n.lng]);
      if (pts.length >= 2) map.fitBounds(L.latLngBounds(pts), { padding: [60, 60], maxZoom: 16 });
      else if (DATA.center) map.setView(DATA.center, DATA.zoom || 15);
    };
    window.toggleCruise = function(enable) {
      if (cruiseTimer) { clearInterval(cruiseTimer); cruiseTimer = null; }
      if (!enable || !stops.length) return;
      cruiseIndex = 0;
      window.focusNode(stops[0]);
      cruiseTimer = setInterval(() => {
        cruiseIndex = (cruiseIndex + 1) % stops.length;
        window.focusNode(stops[cruiseIndex]);
      }, 3200);
    };

    function renderOverlays() {
      overlayLayer.clearLayers();
      shuttleMarker = null;
      const mcpPath = DATA.routeMcp && DATA.routeMcp.path;
      routeLatLngs = (Array.isArray(mcpPath) && mcpPath.length >= 2)
        ? mcpPath
        : stops.map(id => nodeById(id)).filter(n => n && n.lat && n.lng).map(n => [n.lat, n.lng]);

      if (routeLatLngs.length >= 2) {
        L.polyline(routeLatLngs, { color: '#ffffff', weight: 10, opacity: 0.92, lineCap: 'round' }).addTo(overlayLayer);
        L.polyline(routeLatLngs, { color: ROUTE_COLOR, weight: 5.5, opacity: 0.96, lineCap: 'round' }).addTo(overlayLayer);
        L.polyline(routeLatLngs, { color: '#ffffff', weight: 2, opacity: 0.85, dashArray: '9 9' }).addTo(overlayLayer);
        shuttleMarker = L.marker(routeLatLngs[0], {
          interactive: false, zIndexOffset: 650,
          icon: L.divIcon({
            className: 'shuttle-div-icon',
            html: '<div class="shuttle-ball" style="background:' + ROUTE_COLOR + '">' + modeEmoji(travelMode) + '</div>',
            iconSize: [28, 28], iconAnchor: [14, 14]
          })
        }).addTo(overlayLayer);
      }

      for (const n of DATA.nodes) {
        if (!n.lat || !n.lng) continue;
        const step = stops.indexOf(n.id) + 1;
        const isSel = n.id === selectedId;
        const bg = isSel ? '#2563eb' : (step > 0 ? ROUTE_COLOR : '#ef4444');
        const html = `
          <div class="comic-pin \${isSel ? 'is-selected' : ''}">
            <div class="comic-pin-head" style="background:\${bg}">\${step > 0 ? '<span>' + step + '</span>' : ''}<span>\${iconForType(n.type)}</span></div>
            <div class="comic-pin-tail" style="border-top-color:\${bg}"></div>
            <div class="comic-pin-label \${isSel ? 'active' : ''}">\${n.name}</div>
          </div>`;
        const mk = L.marker([n.lat, n.lng], {
          zIndexOffset: isSel ? 900 : (step > 0 ? 500 : 300),
          icon: L.divIcon({ className: 'comic-marker-wrap', html, iconSize: [132, 60], iconAnchor: [66, 40] })
        }).addTo(overlayLayer);
        mk.on('click', () => window.focusNode(n.id));
      }
    }

    function animateShuttle() {
      if (shuttleMarker && routeLatLngs.length >= 2) {
        shuttleProgress = (shuttleProgress + 0.0022) % 1;
        const f = shuttleProgress * (routeLatLngs.length - 1);
        const i = Math.min(routeLatLngs.length - 2, Math.floor(f));
        const t = f - i;
        const a = routeLatLngs[i], b = routeLatLngs[i + 1];
        shuttleMarker.setLatLng([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]);
      }
      requestAnimationFrame(animateShuttle);
    }

    document.getElementById('hudTitle').textContent = DATA.spotName || '景区实景导览';
    document.getElementById('hudTag').textContent = (DATA.routeMcp && DATA.routeMcp.mcp_verified)
      ? (modeLabel(travelMode) + '真实路网 · 全程 ' + fmtKm(DATA.routeMcp.total_distance_m) + ' · 约 ' + DATA.routeMcp.total_duration_min + ' 分钟')
      : ((DATA.activeRoute && DATA.activeRoute.name) ? DATA.activeRoute.name : '真实地理坐标 · 实景导览');

    const w = DATA.weather;
    if (w && w.temp !== undefined && w.temp !== null) {
      const wp = document.getElementById('weatherPill');
      wp.style.display = 'block';
      const fStr = (w.forecasts || []).slice(0, 3).map((f, i) => (i === 0 ? '今天' : (f.week || '')) + ' ' + (f.text_day || '') + ' ' + f.low + '~' + f.high + '°').join(' · ');
      wp.innerHTML = '<div>🌤️ <b>' + w.temp + '°C</b> ' + (w.text || '') + ' · 体感 ' + (w.feels_like ?? w.temp) + '°C · 湿度 ' + (w.rh ?? '-') + '%</div>' + (fStr ? '<div style="opacity:.86;font-size:10.5px;margin-top:2px">' + fStr + '</div>' : '');
    }

    applyTiles(mapStyle);
    renderOverlays();
    renderCard();
    window.fitAll();
    animateShuttle();
  </script>
</body>
</html>''';
}

/// 智慧旅行发现、口碑榜单、AI规划与个人旅行空间 4 Tab 闭环主页。
class TravelSmartHubPage extends StatefulWidget {
  const TravelSmartHubPage({super.key});

  @override
  State<TravelSmartHubPage> createState() => _TravelSmartHubPageState();
}

class _TravelSmartHubPageState extends State<TravelSmartHubPage>
    with SingleTickerProviderStateMixin {
  late final TabController _tabs = TabController(length: 4, vsync: this);
  TravelService? _service;
  final _searchCtrl = TextEditingController();
  bool _loading = true;
  String? _error;

  // 发现探索
  List<String> _cities = const [];
  List<String> _categories = const [];
  int _totalSpots = 0;
  String _selectedCity = '';
  String _selectedCategory = '';
  List<Map<String, dynamic>> _spots = const [];

  // 口碑榜单
  final String _rankCity = '';
  String _rankCategory = '';
  List<Map<String, dynamic>> _rankings = const [];

  // 个人旅行空间 & 最近行程
  List<Map<String, dynamic>> _favorites = const [];
  List<Map<String, dynamic>> _checkins = const [];
  List<Map<String, dynamic>> _plans = const [];
  Map<String, dynamic> _stats = const {};

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => _connect());
  }

  Future<void> _connect() async {
    final c = AppScope.of(context);
    final ai = c.ai ?? await c.ensureAi();
    if (!mounted) return;
    if (ai == null) {
      setState(() {
        _loading = false;
        _error = 'AI 旅行服务暂未连接，请检查网络或重启后端后下拉刷新';
      });
      return;
    }
    _service = TravelService(ai);
    await _loadAll();
  }

  Future<void> _loadAll() async {
    if (_service == null) return;
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final res = await Future.wait([
        _service!.get('/spots/filters'),
        _service!.get(_spotsQuery()),
        _service!.get(_rankQuery()),
        _service!.get('/me/space'),
      ]);
      if (!mounted) return;
      setState(() {
        _cities = (res[0]['cities'] as List? ?? const []).map((e) => '$e').toList();
        _categories = (res[0]['categories'] as List? ?? const []).map((e) => '$e').toList();
        _totalSpots = (res[0]['total'] as num?)?.toInt() ?? 0;
        _spots = _asMaps(res[1]['items']);
        _rankings = _asMaps(res[2]['items']);
        _favorites = _asMaps(res[3]['favorites']);
        _checkins = _asMaps(res[3]['checkins']);
        _plans = _asMaps(res[3]['plans']);
        _stats = res[3]['stats'] is Map ? Map<String, dynamic>.from(res[3]['stats'] as Map) : const {};
      });
    } catch (e) {
      if (mounted) setState(() => _error = travelError(e));
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  String _spotsQuery() {
    final q = <String, String>{'page': '1', 'page_size': '40'};
    if (_searchCtrl.text.trim().isNotEmpty) q['keyword'] = _searchCtrl.text.trim();
    if (_selectedCity.isNotEmpty) q['city'] = _selectedCity;
    if (_selectedCategory.isNotEmpty) q['category'] = _selectedCategory;
    return '/spots?${Uri(queryParameters: q).query}';
  }

  String _rankQuery() {
    final q = <String, String>{'limit': '20'};
    if (_rankCity.isNotEmpty) q['city'] = _rankCity;
    if (_rankCategory.isNotEmpty) q['category'] = _rankCategory;
    return '/rankings?${Uri(queryParameters: q).query}';
  }

  Future<void> _reloadSpots() async {
    if (_service == null) return;
    setState(() => _loading = true);
    try {
      final res = await _service!.get(_spotsQuery());
      if (mounted) setState(() => _spots = _asMaps(res['items']));
    } catch (e) {
      if (mounted) setState(() => _error = travelError(e));
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _reloadRankings() async {
    if (_service == null) return;
    setState(() => _loading = true);
    try {
      final res = await _service!.get(_rankQuery());
      if (mounted) setState(() => _rankings = _asMaps(res['items']));
    } catch (e) {
      if (mounted) setState(() => _error = travelError(e));
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _toggleFav(int spotId) async {
    if (_service == null) return;
    try {
      final res = await _service!.post('/spots/$spotId/favorite');
      final fav = res['is_favorited'] == true;
      final cnt = res['favorite_count'];
      if (!mounted) return;
      setState(() {
        for (final list in [_spots, _rankings]) {
          for (final s in list) {
            if (s['id'] == spotId) {
              s['is_favorited'] = fav;
              if (cnt != null) s['favorite_count'] = cnt;
            }
          }
        }
      });
      // 刷新个人空间收藏
      final space = await _service!.get('/me/space');
      if (mounted) {
        setState(() {
          _favorites = _asMaps(space['favorites']);
          _stats = space['stats'] is Map ? Map<String, dynamic>.from(space['stats'] as Map) : _stats;
        });
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(travelError(e))));
      }
    }
  }

  @override
  void dispose() {
    _tabs.dispose();
    _searchCtrl.dispose();
    _service?.close();
    super.dispose();
  }

  Widget _spotCover(Map<String, dynamic> s, {required double height}) {
    final c = AppScope.of(context);
    final base = c.ai?.client.options.baseUrl ?? '';
    final token = c.backendToken;
    final coverUrl = s['cover_url']?.toString() ?? '/api/v1/travel/spots/${s['id']}/cover';
    final fallback = Image.asset(
      _coverAsset(s),
      fit: BoxFit.cover,
      errorBuilder: (_, _, _) => Container(color: const Color(0xffdfeef7)),
    );
    if (base.isEmpty) {
      return SizedBox(height: height, width: double.infinity, child: fallback);
    }
    return SizedBox(
      height: height,
      width: double.infinity,
      child: Image.network(
        '$base$coverUrl',
        headers: token.isEmpty ? null : {'Authorization': 'Bearer $token'},
        fit: BoxFit.cover,
        loadingBuilder: (ctx, child, progress) {
          if (progress == null) return child;
          return Container(
            color: const Color(0xffeaf3f8),
            alignment: Alignment.center,
            child: const SizedBox(
              width: 22,
              height: 22,
              child: CircularProgressIndicator(strokeWidth: 2),
            ),
          );
        },
        errorBuilder: (_, _, _) => fallback,
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final pal = _TravelPalette.of(context);
    return Scaffold(
      backgroundColor: pal.bg,
      appBar: AppBar(
        foregroundColor: pal.text,
        backgroundColor: pal.surface,
        surfaceTintColor: pal.surface,
        title: Text(
          '喵伴智慧旅行',
          style: TextStyle(color: pal.text, fontWeight: FontWeight.w800),
        ),
        actions: [
          IconButton(
            tooltip: '新建 AI 行程',
            onPressed: () => context.push('/travel/new'),
            icon: const Icon(Icons.add_location_alt_outlined),
          ),
          IconButton(
            tooltip: '刷新',
            onPressed: _loadAll,
            icon: const Icon(Icons.refresh),
          ),
        ],
        bottom: TabBar(
          controller: _tabs,
          labelColor: pal.ink,
          unselectedLabelColor: pal.muted,
          indicatorColor: pal.ink,
          tabs: const [
            Tab(icon: Icon(Icons.explore_outlined, size: 19), text: '发现'),
            Tab(icon: Icon(Icons.emoji_events_outlined, size: 19), text: '榜单'),
            Tab(icon: Icon(Icons.auto_awesome_outlined, size: 19), text: 'AI规划'),
            Tab(icon: Icon(Icons.person_pin_circle_outlined, size: 19), text: '空间'),
          ],
        ),
      ),
      body: Column(
        children: [
          if (_loading) const LinearProgressIndicator(minHeight: 2),
          if (_error != null)
            Container(
              width: double.infinity,
              margin: const EdgeInsets.fromLTRB(14, 10, 14, 0),
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: pal.dark ? const Color(0xff3a1f24) : const Color(0xffffece8),
                borderRadius: BorderRadius.circular(14),
              ),
              child: Text(_error!, style: TextStyle(color: pal.text)),
            ),
          Expanded(
            child: TabBarView(
              controller: _tabs,
              children: [
                _buildDiscoverTab(pal),
                _buildRankingTab(pal),
                _buildPlannerTab(pal),
                _buildSpaceTab(pal),
              ],
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildDiscoverTab(_TravelPalette pal) {
    return RefreshIndicator(
      onRefresh: _loadAll,
      child: ListView(
        padding: const EdgeInsets.fromLTRB(14, 12, 14, 28),
        children: [
          // 顶部发现横幅
          Container(
            padding: const EdgeInsets.all(16),
            decoration: BoxDecoration(
              gradient: const LinearGradient(
                colors: [Color(0xff2d5f7c), Color(0xff4a88aa)],
              ),
              borderRadius: BorderRadius.circular(20),
            ),
            child: Row(
              children: [
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        '探索全国 $_totalSpots+ 热门实景景区',
                        style: const TextStyle(
                          color: Colors.white,
                          fontSize: 17,
                          fontWeight: FontWeight.w800,
                        ),
                      ),
                      const SizedBox(height: 4),
                      Text(
                        '覆盖 ${_cities.length} 座热门城市 · 实景漫画/卫星路网 · 实时天气联动',
                        style: const TextStyle(color: Colors.white70, fontSize: 12),
                      ),
                    ],
                  ),
                ),
                FilledButton(
                  style: FilledButton.styleFrom(
                    backgroundColor: Colors.white,
                    foregroundColor: const Color(0xff2d5f7c),
                  ),
                  onPressed: () => context.push('/travel/new'),
                  child: const Text('AI规划'),
                ),
              ],
            ),
          ),
          const SizedBox(height: 12),
          // 搜索框
          TextField(
            controller: _searchCtrl,
            textInputAction: TextInputAction.search,
            onSubmitted: (_) => _reloadSpots(),
            style: TextStyle(color: pal.text),
            decoration: InputDecoration(
              hintText: '搜索景点、城市或玩法（如 钟山 / 迪士尼 / 西湖）',
              hintStyle: TextStyle(color: pal.muted),
              prefixIcon: Icon(Icons.search, color: pal.muted),
              suffixIcon: _searchCtrl.text.isNotEmpty
                  ? IconButton(
                      icon: Icon(Icons.clear, color: pal.muted),
                      onPressed: () {
                        _searchCtrl.clear();
                        _reloadSpots();
                      },
                    )
                  : IconButton(
                      icon: Icon(Icons.arrow_forward, color: pal.ink),
                      onPressed: _reloadSpots,
                    ),
              filled: true,
              fillColor: pal.surface,
              contentPadding: const EdgeInsets.symmetric(vertical: 12),
              border: OutlineInputBorder(
                borderRadius: BorderRadius.circular(14),
                borderSide: BorderSide(color: pal.border),
              ),
              enabledBorder: OutlineInputBorder(
                borderRadius: BorderRadius.circular(14),
                borderSide: BorderSide(color: pal.border),
              ),
            ),
          ),
          const SizedBox(height: 10),
          // 分类筛选
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: Row(
              children: [
                Padding(
                  padding: const EdgeInsets.only(right: 6),
                  child: ChoiceChip(
                    label: const Text('全部分类'),
                    selected: _selectedCategory.isEmpty,
                    onSelected: (_) {
                      setState(() => _selectedCategory = '');
                      _reloadSpots();
                    },
                  ),
                ),
                for (final cat in _categories)
                  Padding(
                    padding: const EdgeInsets.only(right: 6),
                    child: ChoiceChip(
                      label: Text(cat),
                      selected: _selectedCategory == cat,
                      onSelected: (_) {
                        setState(() => _selectedCategory = cat);
                        _reloadSpots();
                      },
                    ),
                  ),
              ],
            ),
          ),
          const SizedBox(height: 6),
          // 城市筛选
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: Row(
              children: [
                Padding(
                  padding: const EdgeInsets.only(right: 6),
                  child: FilterChip(
                    label: const Text('全部城市'),
                    selected: _selectedCity.isEmpty,
                    onSelected: (_) {
                      setState(() => _selectedCity = '');
                      _reloadSpots();
                    },
                  ),
                ),
                for (final city in _cities.take(18))
                  Padding(
                    padding: const EdgeInsets.only(right: 6),
                    child: FilterChip(
                      label: Text(city),
                      selected: _selectedCity == city,
                      onSelected: (_) {
                        setState(() => _selectedCity = _selectedCity == city ? '' : city);
                        _reloadSpots();
                      },
                    ),
                  ),
              ],
            ),
          ),
          const SizedBox(height: 12),
          if (_spots.isEmpty && !_loading)
            const Padding(
              padding: EdgeInsets.all(24),
              child: Center(child: Text('暂无匹配景点，换个关键词或城市试试')),
            ),
          ..._spots.map((s) => _spotCard(s, pal)),
        ],
      ),
    );
  }

  Widget _spotCard(Map<String, dynamic> s, _TravelPalette pal) {
    final price = (s['ticket_price'] as num?)?.toDouble() ?? 0;
    final isFav = s['is_favorited'] == true;
    return GestureDetector(
      onTap: () => context.push('/travel/spot/${s['id']}'),
      child: Container(
        margin: const EdgeInsets.only(bottom: 14),
        decoration: BoxDecoration(
          color: pal.surface,
          borderRadius: BorderRadius.circular(18),
          border: Border.all(color: pal.border),
          boxShadow: [
            BoxShadow(
              color: pal.dark ? const Color(0x28000000) : const Color(0x0a000000),
              blurRadius: 10,
              offset: const Offset(0, 4),
            ),
          ],
        ),
        clipBehavior: Clip.antiAlias,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Stack(
              children: [
                _spotCover(s, height: 158),
                Positioned(
                  left: 10,
                  top: 10,
                  child: Wrap(
                    spacing: 6,
                    children: [
                      _pill('${s['city']}', const Color(0xcc0f172a), Colors.white),
                      _pill('${s['category']}', const Color(0xd9ffffff), const Color(0xff345f78)),
                    ],
                  ),
                ),
                Positioned(
                  right: 10,
                  top: 10,
                  child: GestureDetector(
                    onTap: () => _toggleFav((s['id'] as num).toInt()),
                    child: Container(
                      padding: const EdgeInsets.all(7),
                      decoration: BoxDecoration(
                        color: pal.dark ? const Color(0xd916212b) : const Color(0xe6ffffff),
                        shape: BoxShape.circle,
                      ),
                      child: Icon(
                        isFav ? Icons.favorite : Icons.favorite_border,
                        color: isFav ? const Color(0xffef4444) : pal.muted,
                        size: 19,
                      ),
                    ),
                  ),
                ),
                Positioned(
                  right: 10,
                  bottom: 10,
                  child: _pill(
                    price <= 0 ? '免费开放' : '门票 ¥${price.round()}',
                    price <= 0 ? const Color(0xd9047857) : const Color(0xd91d4ed8),
                    Colors.white,
                  ),
                ),
              ],
            ),
            Padding(
              padding: const EdgeInsets.all(14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Expanded(
                        child: Text(
                          '${s['name']}',
                          style: TextStyle(
                            fontSize: 17,
                            fontWeight: FontWeight.w800,
                            color: pal.text,
                          ),
                        ),
                      ),
                      const Icon(Icons.star_rounded, color: Color(0xfff59e0b), size: 18),
                      Text(
                        ' ${s['rating']}',
                        style: TextStyle(fontWeight: FontWeight.w700, color: pal.ink),
                      ),
                    ],
                  ),
                  const SizedBox(height: 6),
                  Text(
                    '${s['ai_recommend_reason'] ?? s['description'] ?? ''}',
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(color: pal.muted, fontSize: 13, height: 1.45),
                  ),
                  const SizedBox(height: 8),
                  Row(
                    children: [
                      Text(
                        '热度 ${s['hot_score']} · 开放 ${s['open_hours']}',
                        style: TextStyle(fontSize: 11.5, color: pal.muted),
                      ),
                      const Spacer(),
                      Text(
                        '实景导览 & 攻略 →',
                        style: TextStyle(
                          fontSize: 12,
                          fontWeight: FontWeight.w700,
                          color: pal.ink,
                        ),
                      ),
                    ],
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildRankingTab(_TravelPalette pal) {
    final top3 = _rankings.take(3).toList();
    final rest = _rankings.skip(3).toList();
    return RefreshIndicator(
      onRefresh: _reloadRankings,
      child: ListView(
        padding: const EdgeInsets.fromLTRB(14, 12, 14, 28),
        children: [
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: Row(
              children: [
                Padding(
                  padding: const EdgeInsets.only(right: 6),
                  child: ChoiceChip(
                    label: const Text('全国总榜'),
                    selected: _rankCategory.isEmpty,
                    onSelected: (_) {
                      setState(() => _rankCategory = '');
                      _reloadRankings();
                    },
                  ),
                ),
                for (final cat in _categories)
                  Padding(
                    padding: const EdgeInsets.only(right: 6),
                    child: ChoiceChip(
                      label: Text(cat),
                      selected: _rankCategory == cat,
                      onSelected: (_) {
                        setState(() => _rankCategory = cat);
                        _reloadRankings();
                      },
                    ),
                  ),
              ],
            ),
          ),
          const SizedBox(height: 14),
          if (top3.length >= 3)
            Row(
              crossAxisAlignment: CrossAxisAlignment.end,
              children: [
                Expanded(child: _podiumCard(top3[1], 2, const Color(0xff64748b), 124, pal)),
                const SizedBox(width: 8),
                Expanded(child: _podiumCard(top3[0], 1, const Color(0xffd97706), 148, pal)),
                const SizedBox(width: 8),
                Expanded(child: _podiumCard(top3[2], 3, const Color(0xffb45309), 116, pal)),
              ],
            ),
          const SizedBox(height: 16),
          ...rest.map(
            (s) => Card(
              color: pal.surface,
              margin: const EdgeInsets.only(bottom: 10),
              shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(14),
                side: BorderSide(color: pal.border),
              ),
              child: ListTile(
                onTap: () => context.push('/travel/spot/${s['id']}'),
                leading: CircleAvatar(
                  backgroundColor: pal.surfaceAlt,
                  child: Text(
                    '${s['rank']}',
                    style: TextStyle(fontWeight: FontWeight.w800, color: pal.ink),
                  ),
                ),
                title: Text(
                  '${s['name']}',
                  style: TextStyle(fontWeight: FontWeight.w700, color: pal.text),
                ),
                subtitle: Text(
                  '${s['city']} · ${s['category']} · 评分 ${s['rating']}',
                  style: TextStyle(color: pal.muted),
                ),
                trailing: Text(
                  '🔥 ${s['hot_score']}',
                  style: const TextStyle(fontWeight: FontWeight.w700, color: Color(0xffea580c)),
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _podiumCard(Map<String, dynamic> s, int rank, Color badgeColor, double height, _TravelPalette pal) {
    final medals = {1: '🥇 TOP 1', 2: '🥈 TOP 2', 3: '🥉 TOP 3'};
    return GestureDetector(
      onTap: () => context.push('/travel/spot/${s['id']}'),
      child: Container(
        decoration: BoxDecoration(
          color: pal.surface,
          borderRadius: BorderRadius.circular(16),
          border: Border.all(
            color: rank == 1 ? const Color(0xfff59e0b) : pal.border,
            width: rank == 1 ? 1.8 : 1,
          ),
        ),
        clipBehavior: Clip.antiAlias,
        child: Column(
          children: [
            Stack(
              children: [
                _spotCover(s, height: height * 0.62),
                Positioned(
                  left: 6,
                  top: 6,
                  child: _pill(medals[rank]!, badgeColor, Colors.white),
                ),
              ],
            ),
            Padding(
              padding: const EdgeInsets.all(8),
              child: Column(
                children: [
                  Text(
                    '${s['name']}',
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(fontWeight: FontWeight.w800, fontSize: 13, color: pal.text),
                  ),
                  const SizedBox(height: 2),
                  Text(
                    '${s['city']} · 🔥${s['hot_score']}',
                    style: TextStyle(fontSize: 11, color: pal.muted),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildPlannerTab(_TravelPalette pal) {
    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 16, 16, 28),
      children: [
        Container(
          padding: const EdgeInsets.all(18),
          decoration: BoxDecoration(
            color: pal.surface,
            borderRadius: BorderRadius.circular(20),
            border: Border.all(color: pal.border),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                'AI 智慧行程规划 + 跨城机票高铁对比',
                style: TextStyle(fontSize: 18, fontWeight: FontWeight.w800, color: pal.ink),
              ),
              const SizedBox(height: 8),
              Text(
                '输入出发地、目的地、日期、人数与预算，自动并发查询跨城航班/高铁班次与免费托运行李政策、目的地实时天气，生成逐日时间轴、五维预算与真实路网导览。',
                style: TextStyle(color: pal.muted, height: 1.5, fontSize: 13),
              ),
              const SizedBox(height: 14),
              Row(
                children: [
                  Expanded(
                    child: FilledButton.icon(
                      onPressed: () => context.push('/travel/new'),
                      icon: const Icon(Icons.auto_awesome),
                      label: const Text('开始 AI 智慧规划'),
                    ),
                  ),
                  const SizedBox(width: 10),
                  OutlinedButton.icon(
                    onPressed: () => context.push('/travel/history'),
                    icon: const Icon(Icons.history),
                    label: const Text('全部手账'),
                  ),
                ],
              ),
            ],
          ),
        ),
        const SizedBox(height: 18),
        Text(
          '最近行程手账',
          style: TextStyle(fontSize: 16, fontWeight: FontWeight.w800, color: pal.ink),
        ),
        const SizedBox(height: 10),
        if (_plans.isEmpty)
          Padding(
            padding: const EdgeInsets.all(20),
            child: Center(child: Text('还没有规划行程，点击上方按钮立刻生成一份吧', style: TextStyle(color: pal.muted))),
          ),
        ..._plans.take(8).map((p) {
          final r = p['requirements'] is Map ? p['requirements'] as Map : const {};
          return Card(
            color: pal.surface,
            margin: const EdgeInsets.only(bottom: 10),
            shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(14),
              side: BorderSide(color: pal.border),
            ),
            child: ListTile(
              onTap: () => context.push('/travel/plan/${p['id']}'),
              leading: CircleAvatar(
                backgroundColor: pal.surfaceAlt,
                child: Icon(Icons.map_outlined, color: pal.ink),
              ),
              title: Text(
                '${r['destination'] ?? p['request']?['destination'] ?? '未命名行程'}',
                style: TextStyle(fontWeight: FontWeight.w700, color: pal.text),
              ),
              subtitle: Text(
                '${r['start_date'] ?? ''} · ${r['days'] ?? ''}天 · ${p['stage'] ?? ''}',
                style: TextStyle(color: pal.muted),
              ),
              trailing: Icon(Icons.chevron_right, color: pal.muted),
            ),
          );
        }),
      ],
    );
  }

  Widget _buildSpaceTab(_TravelPalette pal) {
    return RefreshIndicator(
      onRefresh: _loadAll,
      child: ListView(
        padding: const EdgeInsets.fromLTRB(14, 14, 14, 28),
        children: [
          Row(
            children: [
              Expanded(child: _metricBox('收藏景点', '${_stats['favorite_count'] ?? _favorites.length}', pal)),
              const SizedBox(width: 8),
              Expanded(child: _metricBox('打卡足迹', '${_stats['checkin_count'] ?? _checkins.length}', pal)),
              const SizedBox(width: 8),
              Expanded(child: _metricBox('点亮城市', '${_stats['city_count'] ?? 0}', pal)),
              const SizedBox(width: 8),
              Expanded(child: _metricBox('AI 行程', '${_stats['plan_count'] ?? _plans.length}', pal)),
            ],
          ),
          const SizedBox(height: 18),
          Text('我的收藏景点', style: TextStyle(fontSize: 16, fontWeight: FontWeight.w800, color: pal.ink)),
          const SizedBox(height: 8),
          if (_favorites.isEmpty)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 14),
              child: Text('还没有收藏景点，去「发现」页点个小红心吧', style: TextStyle(color: pal.muted)),
            ),
          ..._favorites.map((s) => _spotCard(s, pal)),
          const SizedBox(height: 12),
          Text('我的打卡足迹', style: TextStyle(fontSize: 16, fontWeight: FontWeight.w800, color: pal.ink)),
          const SizedBox(height: 8),
          if (_checkins.isEmpty)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 14),
              child: Text('暂无打卡记录，进入任意景点详情即可留下旅行足迹', style: TextStyle(color: pal.muted)),
            ),
          ..._checkins.map(
            (c) => Card(
              color: pal.surface,
              margin: const EdgeInsets.only(bottom: 8),
              child: ListTile(
                onTap: () => context.push('/travel/spot/${c['spot_id']}'),
                leading: const Icon(Icons.check_circle, color: Color(0xff10b981)),
                title: Text('${c['spot_name']} · ${c['city']}', style: TextStyle(fontWeight: FontWeight.w700, color: pal.text)),
                subtitle: Text('${c['note'] ?? ''}', style: TextStyle(color: pal.muted)),
              ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _metricBox(String label, String val, _TravelPalette pal) => Container(
    padding: const EdgeInsets.symmetric(vertical: 12, horizontal: 8),
    decoration: BoxDecoration(
      color: pal.surface,
      borderRadius: BorderRadius.circular(14),
      border: Border.all(color: pal.border),
    ),
    child: Column(
      children: [
        Text(val, style: TextStyle(fontSize: 19, fontWeight: FontWeight.w800, color: pal.ink)),
        const SizedBox(height: 2),
        Text(label, style: TextStyle(fontSize: 11, color: pal.muted)),
      ],
    ),
  );

  Widget _pill(String text, Color bg, Color fg) => Container(
    padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
    decoration: BoxDecoration(color: bg, borderRadius: BorderRadius.circular(999)),
    child: Text(text, style: TextStyle(color: fg, fontSize: 11, fontWeight: FontWeight.w700)),
  );
}

/// 景点深度游玩攻略 + 多路线真实地理实景漫画/卫星导览详情页。
class TravelSpotDetailPage extends StatefulWidget {
  const TravelSpotDetailPage({super.key, required this.spotId});
  final int spotId;

  @override
  State<TravelSpotDetailPage> createState() => _TravelSpotDetailPageState();
}

class _TravelSpotDetailPageState extends State<TravelSpotDetailPage> {
  TravelService? _service;
  bool _loading = true;
  bool _routeLoading = false;
  String? _error;

  Map<String, dynamic>? _spot;
  Map<String, dynamic> _guide = const {};
  Map<String, dynamic> _mapData = const {};
  Map<String, dynamic>? _weather;
  Map<String, dynamic>? _routeMcp;
  List<Map<String, dynamic>> _checkins = const [];
  bool _isFav = false;

  String _activeRouteId = '';
  String _travelMode = 'walking';
  String _mapStyle = 'comic';
  bool _cruising = false;
  WebViewController? _web;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => _connect());
  }

  Future<void> _connect() async {
    final c = AppScope.of(context);
    final ai = c.ai ?? await c.ensureAi();
    if (!mounted) return;
    if (ai == null) {
      setState(() {
        _loading = false;
        _error = '暂未连接到旅行服务';
      });
      return;
    }
    _service = TravelService(ai);
    await _loadDetail();
  }

  Future<void> _loadDetail() async {
    if (_service == null) return;
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final res = await _service!.get('/spots/${widget.spotId}/detail?mode=$_travelMode');
      if (!mounted) return;
      final mapData = res['map_data'] is Map ? Map<String, dynamic>.from(res['map_data'] as Map) : <String, dynamic>{};
      final routes = _asMaps(mapData['routes']);
      setState(() {
        _spot = res['spot'] is Map ? Map<String, dynamic>.from(res['spot'] as Map) : null;
        _isFav = res['is_favorited'] == true;
        _guide = res['guide'] is Map ? Map<String, dynamic>.from(res['guide'] as Map) : const {};
        _mapData = mapData;
        _weather = res['weather'] is Map ? Map<String, dynamic>.from(res['weather'] as Map) : null;
        _routeMcp = res['route_mcp'] is Map ? Map<String, dynamic>.from(res['route_mcp'] as Map) : null;
        _checkins = _asMaps(res['checkins']);
        if (_activeRouteId.isEmpty && routes.isNotEmpty) {
          _activeRouteId = '${routes.first['id']}';
        }
      });
      _rebuildMap();
    } catch (e) {
      if (mounted) setState(() => _error = travelError(e));
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _reloadRouteMcp() async {
    if (_service == null) return;
    setState(() {
      _routeLoading = true;
      _cruising = false;
    });
    try {
      final res = await _service!.get(
        '/spots/${widget.spotId}/route-mcp?route_id=$_activeRouteId&mode=$_travelMode',
      );
      if (!mounted) return;
      setState(() {
        if (res['weather'] is Map) _weather = Map<String, dynamic>.from(res['weather'] as Map);
        _routeMcp = res['route_mcp'] is Map ? Map<String, dynamic>.from(res['route_mcp'] as Map) : null;
      });
      _rebuildMap();
    } catch (_) {
    } finally {
      if (mounted) setState(() => _routeLoading = false);
    }
  }

  void _rebuildMap() {
    final routes = _asMaps(_mapData['routes']);
    final activeRoute = routes.where((r) => '${r['id']}' == _activeRouteId).firstOrNull ??
        (routes.isNotEmpty ? routes.first : null);
    final centerRaw = _mapData['center'] as List? ?? [32.06, 118.85];
    final html = buildSpotComicMapHtml(
      spotName: '${_spot?['name'] ?? ''}',
      center: [(centerRaw[0] as num).toDouble(), (centerRaw[1] as num).toDouble()],
      zoom: (_mapData['zoom'] as num?)?.toInt() ?? 15,
      nodes: _asMaps(_mapData['nodes']),
      activeRoute: activeRoute,
      routeMcp: _routeMcp,
      weather: _weather,
      travelMode: _travelMode,
      mapStyle: _mapStyle,
    );
    final ctrl = WebViewController()
      ..setJavaScriptMode(JavaScriptMode.unrestricted)
      ..loadHtmlString(html);
    setState(() => _web = ctrl);
  }

  Future<void> _toggleFav() async {
    if (_service == null) return;
    final res = await _service!.post('/spots/${widget.spotId}/favorite');
    if (mounted) setState(() => _isFav = res['is_favorited'] == true);
  }

  Future<void> _checkin() async {
    if (_service == null) return;
    final ctrl = TextEditingController();
    final note = await showDialog<String>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text('打卡 · ${_spot?['name'] ?? ''}'),
        content: TextField(
          controller: ctrl,
          maxLines: 3,
          decoration: const InputDecoration(hintText: '写一句此刻的旅行感受或拍照贴士…'),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('取消')),
          FilledButton(onPressed: () => Navigator.pop(ctx, ctrl.text), child: const Text('确认打卡')),
        ],
      ),
    );
    ctrl.dispose();
    if (note == null) return;
    await _service!.post('/spots/${widget.spotId}/checkin', {'note': note});
    if (mounted) {
      ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('打卡成功，已记入你的旅行空间！')));
      _loadDetail();
    }
  }

  @override
  void dispose() {
    _service?.close();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final pal = _TravelPalette.of(context);
    final s = _spot;
    final routes = _asMaps(_mapData['routes']);
    final pitfalls = (_guide['avoid_pitfalls'] as List? ?? const []).map((e) => '$e').toList();

    return Scaffold(
      backgroundColor: pal.bg,
      appBar: AppBar(
        foregroundColor: pal.text,
        backgroundColor: pal.surface,
        surfaceTintColor: pal.surface,
        title: Text(
          '${s?['name'] ?? '景点实景导览'}',
          style: TextStyle(color: pal.text, fontWeight: FontWeight.w800),
        ),
        actions: [
          IconButton(
            tooltip: _isFav ? '取消收藏' : '收藏景点',
            onPressed: _toggleFav,
            icon: Icon(
              _isFav ? Icons.favorite : Icons.favorite_border,
              color: _isFav ? const Color(0xffef4444) : null,
            ),
          ),
          IconButton(
            tooltip: '打卡足迹',
            onPressed: _checkin,
            icon: const Icon(Icons.add_task_outlined),
          ),
        ],
      ),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : _error != null
              ? Center(child: Text(_error!, style: TextStyle(color: pal.text)))
              : ListView(
                  padding: const EdgeInsets.fromLTRB(14, 10, 14, 30),
                  children: [
                    if (s != null) _headerCard(s, pal),
                    const SizedBox(height: 14),
                    // 实景漫画/卫星导览控制区
                    Container(
                      decoration: BoxDecoration(
                        color: pal.surface,
                        borderRadius: BorderRadius.circular(18),
                        border: Border.all(color: pal.border),
                      ),
                      clipBehavior: Clip.antiAlias,
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Padding(
                            padding: const EdgeInsets.fromLTRB(12, 10, 12, 6),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                if (routes.isNotEmpty)
                                  SingleChildScrollView(
                                    scrollDirection: Axis.horizontal,
                                    child: Row(
                                      children: routes.map((r) {
                                        final rid = '${r['id']}';
                                        return Padding(
                                          padding: const EdgeInsets.only(right: 6),
                                          child: ChoiceChip(
                                            label: Text('${r['name']}'),
                                            selected: _activeRouteId == rid,
                                            onSelected: _routeLoading
                                                ? null
                                                : (_) {
                                                    setState(() => _activeRouteId = rid);
                                                    _reloadRouteMcp();
                                                  },
                                          ),
                                        );
                                      }).toList(),
                                    ),
                                  ),
                                const SizedBox(height: 6),
                                SingleChildScrollView(
                                  scrollDirection: Axis.horizontal,
                                  child: Row(
                                    children: [
                                      for (final m in const [
                                        ('walking', '🚶 步行'),
                                        ('riding', '🚲 骑行'),
                                        ('driving', '🚗 驾车'),
                                      ])
                                        Padding(
                                          padding: const EdgeInsets.only(right: 6),
                                          child: ChoiceChip(
                                            label: Text(m.$2),
                                            selected: _travelMode == m.$1,
                                            onSelected: _routeLoading
                                                ? null
                                                : (_) {
                                                    setState(() => _travelMode = m.$1);
                                                    _reloadRouteMcp();
                                                  },
                                          ),
                                        ),
                                      ChoiceChip(
                                        label: Text(_mapStyle == 'comic' ? '🎨 实景漫画' : '🛰️ 卫星实景'),
                                        selected: true,
                                        onSelected: (_) {
                                          final next = _mapStyle == 'comic' ? 'satellite' : 'comic';
                                          setState(() => _mapStyle = next);
                                          _web?.runJavaScript("window.setMapStyle && window.setMapStyle('$next');");
                                        },
                                      ),
                                      const SizedBox(width: 6),
                                      ActionChip(
                                        label: Text(_cruising ? '⏸ 停止漫游' : '🚌 沿路漫游'),
                                        onPressed: () {
                                          final next = !_cruising;
                                          setState(() => _cruising = next);
                                          _web?.runJavaScript('window.toggleCruise && window.toggleCruise($next);');
                                        },
                                      ),
                                      const SizedBox(width: 6),
                                      ActionChip(
                                        label: const Text('全景'),
                                        onPressed: () {
                                          setState(() => _cruising = false);
                                          _web?.runJavaScript('window.fitAll && window.fitAll();');
                                        },
                                      ),
                                    ],
                                  ),
                                ),
                              ],
                            ),
                          ),
                          if (_routeLoading) const LinearProgressIndicator(minHeight: 2),
                          SizedBox(
                            height: 410,
                            child: _web == null
                                ? const Center(child: Text('正在加载实景地图…'))
                                : WebViewWidget(key: ValueKey(_web), controller: _web!),
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(height: 14),
                    // 深度游玩攻略卡片
                    Container(
                      padding: const EdgeInsets.all(16),
                      decoration: BoxDecoration(
                        color: pal.surface,
                        borderRadius: BorderRadius.circular(18),
                        border: Border.all(color: pal.border),
                      ),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            '深度游玩攻略',
                            style: TextStyle(fontSize: 18, fontWeight: FontWeight.w800, color: pal.ink),
                          ),
                          const SizedBox(height: 10),
                          _guideRow('🌸 最佳季节', _guide['best_season'], pal),
                          _guideRow('⏱ 建议时长', _guide['suggested_duration'], pal),
                          _guideRow('🚇 交通指南', _guide['transport'], pal),
                          _guideRow('🎫 门票贴士', _guide['ticket_tips'], pal),
                          _guideRow('🍜 周边美食', _guide['food_tips'], pal),
                          if (pitfalls.isNotEmpty) ...[
                            const SizedBox(height: 8),
                            const Text('⚠️ 避坑指南', style: TextStyle(fontWeight: FontWeight.w700, color: Color(0xfff59e0b))),
                            const SizedBox(height: 6),
                            ...pitfalls.asMap().entries.map(
                              (e) => Padding(
                                padding: const EdgeInsets.only(bottom: 5),
                                child: Text('${e.key + 1}. ${e.value}', style: TextStyle(height: 1.45, fontSize: 13, color: pal.text)),
                              ),
                            ),
                          ],
                        ],
                      ),
                    ),
                    if (_checkins.isNotEmpty) ...[
                      const SizedBox(height: 14),
                      Container(
                        padding: const EdgeInsets.all(16),
                        decoration: BoxDecoration(
                          color: pal.surface,
                          borderRadius: BorderRadius.circular(18),
                          border: Border.all(color: pal.border),
                        ),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text('游客打卡足迹', style: TextStyle(fontSize: 16, fontWeight: FontWeight.w800, color: pal.ink)),
                            const SizedBox(height: 8),
                            ..._checkins.map(
                              (c) => ListTile(
                                dense: true,
                                contentPadding: EdgeInsets.zero,
                                leading: Icon(Icons.location_on_outlined, color: pal.ink),
                                title: Text('${c['note']}', style: TextStyle(color: pal.text)),
                                subtitle: Text('${c['created_at']}'.split('T').first, style: TextStyle(color: pal.muted)),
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

  Widget _headerCard(Map<String, dynamic> s, _TravelPalette pal) {
    final price = (s['ticket_price'] as num?)?.toDouble() ?? 0;
    final c = AppScope.of(context);
    final base = c.ai?.client.options.baseUrl ?? '';
    final token = c.backendToken;
    final coverUrl = s['cover_url']?.toString() ?? '/api/v1/travel/spots/${s['id']}/cover';
    return Container(
      decoration: BoxDecoration(
        color: pal.surface,
        borderRadius: BorderRadius.circular(18),
        border: Border.all(color: pal.border),
      ),
      clipBehavior: Clip.antiAlias,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SizedBox(
            height: 172,
            width: double.infinity,
            child: base.isEmpty
                ? Image.asset(_coverAsset(s), fit: BoxFit.cover)
                : Image.network(
                    '$base$coverUrl',
                    headers: token.isEmpty ? null : {'Authorization': 'Bearer $token'},
                    fit: BoxFit.cover,
                    errorBuilder: (_, _, _) => Image.asset(_coverAsset(s), fit: BoxFit.cover),
                  ),
          ),
          Padding(
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  '${s['name']}',
                  style: TextStyle(fontSize: 20, fontWeight: FontWeight.w800, color: pal.text),
                ),
                const SizedBox(height: 4),
                Text(
                  '${s['city']} · ${s['category']} · ⭐${s['rating']} · ${price <= 0 ? '免费开放' : '门票 ¥${price.round()}'} · ${s['open_hours']}',
                  style: TextStyle(color: pal.muted, fontSize: 12.5),
                ),
                const SizedBox(height: 8),
                Text('${s['description'] ?? ''}', style: TextStyle(height: 1.5, color: pal.text)),
                const SizedBox(height: 10),
                Wrap(
                  spacing: 8,
                  runSpacing: 8,
                  children: [
                    FilledButton.icon(
                      onPressed: () => context.push(
                        '/travel/new',
                        extra: {'destination': '${s['city']}'},
                      ),
                      icon: const Icon(Icons.auto_awesome, size: 17),
                      label: Text('一键规划${s['city']} AI 行程'),
                    ),
                    OutlinedButton.icon(
                      onPressed: _checkin,
                      icon: const Icon(Icons.edit_location_alt_outlined, size: 17),
                      label: const Text('打卡留念'),
                    ),
                  ],
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  Widget _guideRow(String title, dynamic value, _TravelPalette pal) {
    final text = value?.toString().trim() ?? '';
    if (text.isEmpty) return const SizedBox.shrink();
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SizedBox(
            width: 86,
            child: Text(title, style: TextStyle(fontWeight: FontWeight.w700, color: pal.ink, fontSize: 13)),
          ),
          Expanded(child: Text(text, style: TextStyle(height: 1.45, fontSize: 13, color: pal.text))),
        ],
      ),
    );
  }
}
