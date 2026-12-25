import 'dart:convert';

/// 构建仿实景漫画风 / 卫星底图切换、真实道路轨迹、地标攻略弹卡与沿路漫游的 Leaflet 交互页面。
String buildRealRoadMapHtml({
  required String destination,
  required int day,
  required List<double> center,
  required int zoom,
  required List<Map<String, dynamic>> nodes,
  required Map<String, dynamic> routeMcp,
  required Map<String, dynamic> weather,
  required String travelMode,
  required String mapStyle,
}) {
  final payload = jsonEncode({
    'destination': destination,
    'day': day,
    'center': center,
    'zoom': zoom,
    'nodes': nodes,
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
      filter: saturate(1.42) contrast(1.06) brightness(1.03) hue-rotate(-4deg);
    }
    .hud-top {
      position: fixed; top: 10px; left: 10px; right: 10px; z-index: 800;
      display: flex; flex-direction: column; gap: 6px; pointer-events: none;
    }
    .cartouche {
      align-self: flex-start; pointer-events: auto;
      background: rgba(255, 255, 255, 0.94); backdrop-filter: blur(8px);
      border: 1.5px solid #dbeafe; border-radius: 14px; padding: 8px 12px;
      box-shadow: 0 6px 18px rgba(15, 23, 42, 0.14);
    }
    .cartouche-tag { font-size: 10px; color: #2563eb; font-weight: 700; letter-spacing: 0.4px; }
    .cartouche-title { font-size: 15px; font-weight: 800; color: #0f172a; margin-top: 2px; }
    .weather-pill {
      align-self: flex-start; pointer-events: auto;
      background: rgba(15, 23, 42, 0.84); color: #fff;
      border-radius: 12px; padding: 6px 10px; font-size: 12px;
      display: flex; align-items: center; gap: 8px;
      box-shadow: 0 4px 12px rgba(15, 23, 42, 0.22);
    }
    .comic-marker-wrap { background: transparent; border: none; }
    .comic-pin { display: flex; flex-direction: column; align-items: center; transform: translateY(-6px); }
    .comic-pin-head {
      display: inline-flex; align-items: center; gap: 4px; padding: 4px 8px;
      border-radius: 999px; color: #fff; font-weight: 800; font-size: 12px;
      border: 2px solid #fff; box-shadow: 0 4px 12px rgba(15, 23, 42, 0.28);
    }
    .comic-pin.is-selected .comic-pin-head { transform: scale(1.12); box-shadow: 0 6px 16px rgba(37, 99, 235, 0.45); }
    .comic-pin-tail {
      width: 0; height: 0; border-left: 6px solid transparent; border-right: 6px solid transparent;
      border-top: 7px solid #8b5cf6; margin-top: -1px;
    }
    .comic-pin-label {
      margin-top: 2px; background: rgba(255,255,255,0.94); color: #0f172a;
      padding: 2px 7px; border-radius: 8px; font-size: 11px; font-weight: 700;
      white-space: nowrap; max-width: 132px; overflow: hidden; text-overflow: ellipsis;
      box-shadow: 0 2px 6px rgba(15,23,42,0.16);
    }
    .comic-pin-label.active { background: #2563eb; color: #fff; }
    .shuttle-div-icon { background: transparent; border: none; }
    .shuttle-ball {
      width: 30px; height: 30px; border-radius: 50%; border: 2.5px solid #fff;
      display: flex; align-items: center; justify-content: center; font-size: 15px;
      box-shadow: 0 4px 12px rgba(15,23,42,0.34);
    }
    .node-card {
      position: fixed; left: 10px; right: 10px; bottom: 10px; z-index: 900;
      background: rgba(255,255,255,0.97); backdrop-filter: blur(10px);
      border-radius: 16px; padding: 12px 14px; border: 1px solid #e2e8f0;
      box-shadow: 0 10px 26px rgba(15,23,42,0.2); display: none;
    }
    .node-card.show { display: block; }
    .nc-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 8px; }
    .nc-badges { display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 4px; }
    .nc-badge { font-size: 11px; font-weight: 700; padding: 2px 7px; border-radius: 999px; background: #eff6ff; color: #1d4ed8; }
    .nc-title { font-size: 16px; font-weight: 800; color: #0f172a; }
    .nc-close { border: none; background: #f1f5f9; color: #475569; width: 26px; height: 26px; border-radius: 50%; font-size: 16px; cursor: pointer; }
    .nc-meta { font-size: 12px; color: #64748b; margin-top: 4px; line-height: 1.45; }
    .nc-tip { margin-top: 8px; background: #fefce8; border: 1px solid #fef08a; border-radius: 10px; padding: 7px 10px; font-size: 12px; color: #854d0e; line-height: 1.45; }
    .nc-next { margin-top: 8px; display: flex; justify-content: space-between; align-items: center; gap: 8px; font-size: 12px; color: #0f172a; background: #f8fafc; padding: 7px 10px; border-radius: 10px; }
    .nc-next button { border: none; background: #2563eb; color: #fff; border-radius: 999px; padding: 5px 11px; font-size: 12px; font-weight: 700; cursor: pointer; }
  </style>
</head>
<body class="style-${mapStyle == 'satellite' ? 'satellite' : 'comic'}">
  <div id="map"></div>
  <div class="hud-top">
    <div class="cartouche">
      <div class="cartouche-tag" id="hudTag">真实道路轨迹 · 实景导览</div>
      <div class="cartouche-title" id="hudTitle"></div>
    </div>
    <div class="weather-pill" id="weatherPill" style="display:none"></div>
  </div>
  <div class="node-card" id="nodeCard"></div>

  <script>
    const DATA = $payload;
    const ROUTE_COLOR = '#7c3aed';
    let mapStyle = DATA.mapStyle || 'comic';
    let travelMode = DATA.travelMode || 'walking';
    let selectedId = DATA.nodes.length ? DATA.nodes[0].id : null;
    let baseLayers = [];
    let overlayLayer = null;
    let routeLatLngs = [];
    let shuttleMarker = null;
    let shuttleProgress = 0;
    let shuttleRaf = 0;
    let cruiseTimer = null;
    let cruiseIndex = 0;

    function fmtKm(m) {
      const n = Number(m || 0);
      if (n <= 0) return '实时估算';
      return n < 1000 ? (n + 'm') : ((n / 1000).toFixed(1) + 'km');
    }
    function modeLabel(m) {
      return m === 'driving' ? '驾车' : (m === 'riding' ? '骑行' : '步行');
    }
    function modeEmoji(m) {
      return m === 'driving' ? '🚗' : (m === 'riding' ? '🚲' : '🚶');
    }

    const map = L.map('map', {
      center: DATA.center || [32.06, 118.85],
      zoom: DATA.zoom || 14,
      zoomControl: false,
      attributionControl: false
    });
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

    function legFrom(id) {
      return (DATA.routeMcp && DATA.routeMcp.legs || []).find(l => l.from_id === id) || null;
    }

    function renderCard() {
      const box = document.getElementById('nodeCard');
      const node = DATA.nodes.find(n => n.id === selectedId);
      if (!node) { box.classList.remove('show'); return; }
      const idx = DATA.nodes.findIndex(n => n.id === node.id);
      const nextNode = idx >= 0 && idx + 1 < DATA.nodes.length ? DATA.nodes[idx + 1] : null;
      const leg = legFrom(node.id);
      box.innerHTML = `
        <div class="nc-head">
          <div>
            <div class="nc-badges">
              <span class="nc-badge">第 \${node.step} 站</span>
              \${node.suggested_time ? '<span class="nc-badge">' + node.suggested_time + '</span>' : ''}
              <span class="nc-badge">停留约 \${node.stay_minutes || 90} 分钟</span>
            </div>
            <div class="nc-title">\${node.name}</div>
          </div>
          <button class="nc-close" onclick="closeCard()">×</button>
        </div>
        <div class="nc-meta">\${node.address || ''}\${node.opening_hours ? ' · 开放：' + node.opening_hours : ''}</div>
        <div class="nc-tip">📸 \${node.tip || '建议顺光拍照，错峰游览更舒适。'}</div>
        \${nextNode ? `<div class="nc-next">
          <span>下一站：<b>\${nextNode.name}</b>\${leg && leg.distance_m ? '（' + modeLabel(travelMode) + ' ' + fmtKm(leg.distance_m) + ' · 约 ' + leg.duration_min + ' 分钟）' : ''}</span>
          <button onclick="focusNode('\${nextNode.id}')">前往 →</button>
        </div>` : ''}
      `;
      box.classList.add('show');
    }

    window.closeCard = function() {
      selectedId = null;
      document.getElementById('nodeCard').classList.remove('show');
      renderOverlays();
    };

    window.focusNode = function(id) {
      const node = DATA.nodes.find(n => n.id === id);
      if (!node) return;
      selectedId = id;
      renderOverlays();
      renderCard();
      map.flyTo([node.lat, node.lng], Math.max(map.getZoom(), 15), { duration: 0.6 });
    };

    window.setMapStyle = function(style) { applyTiles(style); };

    window.fitAll = function() {
      stopCruise();
      const pts = routeLatLngs.length >= 2 ? routeLatLngs : DATA.nodes.map(n => [n.lat, n.lng]);
      if (pts.length >= 2) {
        map.fitBounds(L.latLngBounds(pts), { padding: [64, 64], maxZoom: 16 });
      } else if (pts.length === 1) {
        map.setView(pts[0], 15);
      }
    };

    function stopCruise() {
      if (cruiseTimer) { clearInterval(cruiseTimer); cruiseTimer = null; }
    }

    window.toggleCruise = function(enable) {
      stopCruise();
      if (!enable || !DATA.nodes.length) return;
      cruiseIndex = 0;
      window.focusNode(DATA.nodes[0].id);
      cruiseTimer = setInterval(() => {
        cruiseIndex = (cruiseIndex + 1) % DATA.nodes.length;
        window.focusNode(DATA.nodes[cruiseIndex].id);
      }, 3200);
    };

    function renderOverlays() {
      overlayLayer.clearLayers();
      shuttleMarker = null;
      const mcpPath = DATA.routeMcp && DATA.routeMcp.path;
      routeLatLngs = (Array.isArray(mcpPath) && mcpPath.length >= 2)
        ? mcpPath
        : DATA.nodes.map(n => [n.lat, n.lng]);

      if (routeLatLngs.length >= 2) {
        L.polyline(routeLatLngs, { color: '#ffffff', weight: 10, opacity: 0.92, lineCap: 'round' }).addTo(overlayLayer);
        L.polyline(routeLatLngs, { color: ROUTE_COLOR, weight: 5.5, opacity: 0.96, lineCap: 'round' }).addTo(overlayLayer);
        L.polyline(routeLatLngs, { color: '#ffffff', weight: 2, opacity: 0.85, dashArray: '9 9' }).addTo(overlayLayer);
        shuttleMarker = L.marker(routeLatLngs[0], {
          interactive: false,
          zIndexOffset: 650,
          icon: L.divIcon({
            className: 'shuttle-div-icon',
            html: '<div class="shuttle-ball" style="background:' + ROUTE_COLOR + '">' + modeEmoji(travelMode) + '</div>',
            iconSize: [30, 30], iconAnchor: [15, 15]
          })
        }).addTo(overlayLayer);
      }

      for (const n of DATA.nodes) {
        const isSel = n.id === selectedId;
        const bg = isSel ? '#2563eb' : ROUTE_COLOR;
        const html = `
          <div class="comic-pin \${isSel ? 'is-selected' : ''}">
            <div class="comic-pin-head" style="background:\${bg}"><span>\${n.step}</span><span>📍</span></div>
            <div class="comic-pin-tail" style="border-top-color:\${bg}"></div>
            <div class="comic-pin-label \${isSel ? 'active' : ''}">\${n.name}</div>
          </div>`;
        const mk = L.marker([n.lat, n.lng], {
          zIndexOffset: isSel ? 900 : 500,
          icon: L.divIcon({ className: 'comic-marker-wrap', html, iconSize: [140, 62], iconAnchor: [70, 42] })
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
      shuttleRaf = requestAnimationFrame(animateShuttle);
    }

    // 初始化 HUD 与天气条
    document.getElementById('hudTitle').textContent = (DATA.destination || '目的地') + ' · Day ' + DATA.day;
    document.getElementById('hudTag').textContent = (DATA.routeMcp && DATA.routeMcp.mcp_verified)
      ? (modeLabel(travelMode) + '真实路网 · 全程 ' + fmtKm(DATA.routeMcp.total_distance_m) + ' · 约 ' + DATA.routeMcp.total_duration_min + ' 分钟')
      : '真实地理坐标 · 实景导览';
    const wNow = DATA.weather && DATA.weather.now;
    if (wNow && wNow.temp !== undefined && wNow.temp !== null) {
      const wp = document.getElementById('weatherPill');
      wp.style.display = 'flex';
      wp.innerHTML = '<span>🌤️ <b>' + wNow.temp + '°C</b> ' + (wNow.text || '') + '</span><span>体感 ' + (wNow.feels_like ?? wNow.temp) + '°C · 湿度 ' + (wNow.rh ?? '-') + '%</span>';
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
