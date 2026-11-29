// 画像アップロード: ファイル選択後に選んだファイル名をボタンに表示する
(() => {
  const pairs = [
    ['kt-exec-photo-input', 'kt-file-label', '＋ 写真を選ぶ'],
    ['kt-shot-input', 'kt-shot-label', '＋ 画像を選ぶ'],
  ];
  pairs.forEach(([inputId, labelId, defaultText]) => {
    const input = document.getElementById(inputId);
    const label = document.getElementById(labelId);
    if (!input || !label) return;
    input.addEventListener('change', () => {
      label.textContent = input.files.length ? input.files[0].name : defaultText;
    });
  });
})();

// カルテ詳細: セクションの並び替え（銘柄ごとに順番をカスタマイズできる）
// ハンドル(.kt-drag-handle)を掴んだ時だけドラッグする（テキスト選択を妨げないため）。
// 離した時点で新しい順番をサーバへ保存する（ページ内に保存ボタンは増やさない）。
(() => {
  const box = document.getElementById('kt-sections');
  if (!box || typeof Sortable === 'undefined') return;
  const url = box.dataset.reorderUrl;

  function csrfToken() {
    const m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    if (m) return decodeURIComponent(m[1]);
    const input = document.querySelector('[name=csrfmiddlewaretoken]');
    return input ? input.value : '';
  }

  Sortable.create(box, {
    handle: '.kt-drag-handle',
    animation: 150,
    ghostClass: 'kt-sortable-ghost',
    chosenClass: 'kt-sortable-chosen',
    onEnd() {
      const order = [...box.querySelectorAll('.kt-sortable')].map((el) => el.dataset.key);
      fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken() },
        body: JSON.stringify({ order }),
      }).then((r) => {
        if (!r.ok) console.error('セクション順の保存に失敗しました', r.status);
      }).catch((e) => console.error('セクション順の保存に失敗しました', e));
      // KPIグラフ(ECharts)は移動後にサイズが変わることがあるので測り直させる
      window.dispatchEvent(new Event('resize'));
    },
  });
})();

// カルテ詳細: 3年の株価推移（終値ベース）。1年高値/安値を補助線で重ねる
(() => {
  const el = document.getElementById('price-data');
  const box = document.getElementById('kt-price-chart');
  if (!el || !box) return;
  const d = JSON.parse(el.textContent);
  if (!d || !d.values || !d.values.length) return;

  // 1年レンジの上下を水平線で示す（今どのあたりを買おうとしているかの目安）
  const marks = [];
  if (d.high_1y != null) marks.push({ yAxis: d.high_1y, name: '1年高値' });
  if (d.low_1y != null) marks.push({ yAxis: d.low_1y, name: '1年安値' });

  const chart = echarts.init(box, null, { renderer: 'canvas' });
  chart.setOption({
    backgroundColor: 'transparent',
    animationDuration: 500,
    grid: { left: 10, right: 16, top: 16, bottom: 20, containLabel: true },
    tooltip: {
      trigger: 'axis',
      backgroundColor: 'rgba(11,18,32,0.95)',
      borderColor: '#3b82f6',
      textStyle: { color: '#e5e7eb', fontSize: 12 },
    },
    xAxis: {
      type: 'category',
      data: d.dates,
      axisLabel: { color: '#87cefa', fontSize: 10 },
      axisLine: { lineStyle: { color: 'rgba(59,130,246,0.3)' } },
    },
    yAxis: {
      type: 'value',
      scale: true,           // 株価は0から描くと動きが潰れるため0起点にしない
      axisLabel: { color: '#87cefa', fontSize: 10 },
      splitLine: { lineStyle: { color: 'rgba(59,130,246,0.12)' } },
    },
    series: [{
      type: 'line',
      data: d.values,
      showSymbol: false,
      smooth: false,
      lineStyle: { width: 1.5, color: '#3b82f6' },
      areaStyle: { color: 'rgba(59,130,246,0.12)' },
      markLine: marks.length ? {
        silent: true,
        symbol: 'none',
        lineStyle: { color: '#fcd34d', type: 'dashed', width: 1 },
        label: { color: '#fcd34d', fontSize: 10, formatter: '{b}' },
        data: marks,
      } : undefined,
    }],
  });

  window.addEventListener('resize', () => chart.resize());
})();

// カルテ詳細: マックスドローダウン（アンダーウォーター）チャート。
// その日までの最高値からの下落率%の推移。系列は price-data の drawdown（サーバー計算）
(() => {
  const el = document.getElementById('price-data');
  const box = document.getElementById('kt-dd-chart');
  if (!el || !box) return;
  const d = JSON.parse(el.textContent);
  if (!d || !d.drawdown || !d.drawdown.length) return;

  const chart = echarts.init(box, null, { renderer: 'canvas' });
  chart.setOption({
    backgroundColor: 'transparent',
    animationDuration: 500,
    grid: { left: 10, right: 16, top: 10, bottom: 20, containLabel: true },
    tooltip: {
      trigger: 'axis',
      backgroundColor: 'rgba(11,18,32,0.95)',
      borderColor: '#f87171',
      textStyle: { color: '#e5e7eb', fontSize: 12 },
      valueFormatter: (v) => `${v}%`,
    },
    xAxis: {
      type: 'category',
      data: d.dates,
      axisLabel: { color: '#87cefa', fontSize: 10 },
      axisLine: { lineStyle: { color: 'rgba(59,130,246,0.3)' } },
    },
    yAxis: {
      type: 'value',
      max: 0,               // 0%（高値更新中）を天井に固定し、下に沈む形で描く
      axisLabel: { color: '#87cefa', fontSize: 10, formatter: '{value}%' },
      splitLine: { lineStyle: { color: 'rgba(59,130,246,0.12)' } },
    },
    series: [{
      name: '高値からの下落率',
      type: 'line',
      data: d.drawdown,
      showSymbol: false,
      smooth: false,
      lineStyle: { width: 1.5, color: '#f87171' },
      areaStyle: { color: 'rgba(248,113,113,0.18)' },  // 水面下の領域を塗る
    }],
  });

  window.addEventListener('resize', () => chart.resize());
})();

// カルテ詳細: 手入力KPIの時系列グラフ（Apache ECharts）
// KPI名ごとに1系列。期のラベルは各KPIの入力順（文字列ソート）に従う。
(() => {
  const el = document.getElementById('kpi-data');
  const box = document.getElementById('kt-kpi-chart');
  if (!el || !box) return;
  const groups = JSON.parse(el.textContent);
  if (!groups.length) return;

  // 全KPIの期を統合してx軸にする
  const periods = [...new Set(groups.flatMap((g) => g.periods))].sort();
  const palette = ['#3b82f6', '#facc15', '#22c55e', '#f472b6', '#38bdf8', '#fb923c'];

  const series = groups.map((g, i) => {
    const map = new Map(g.periods.map((p, j) => [p, g.values[j]]));
    return {
      name: g.unit ? `${g.name}（${g.unit}）` : g.name,
      type: 'line',
      data: periods.map((p) => (map.has(p) ? map.get(p) : null)),
      connectNulls: true,
      smooth: true,
      symbolSize: 6,
      lineStyle: { width: 2, color: palette[i % palette.length] },
      itemStyle: { color: palette[i % palette.length] },
    };
  });

  const chart = echarts.init(box, null, { renderer: 'canvas' });
  chart.setOption({
    backgroundColor: 'transparent',
    animationDuration: 500,
    legend: { textStyle: { color: '#e5e7eb', fontSize: 11 }, top: 0, type: 'scroll' },
    grid: { left: 10, right: 20, top: 40, bottom: 24, containLabel: true },
    tooltip: {
      trigger: 'axis',
      backgroundColor: 'rgba(11,18,32,0.95)',
      borderColor: '#3b82f6',
      textStyle: { color: '#e5e7eb', fontSize: 12 },
    },
    xAxis: {
      type: 'category',
      data: periods,
      axisLabel: { color: '#87cefa', fontSize: 10 },
      axisLine: { lineStyle: { color: 'rgba(59,130,246,0.3)' } },
    },
    yAxis: {
      type: 'value',
      scale: true,
      axisLabel: { color: '#87cefa' },
      splitLine: { lineStyle: { color: 'rgba(59,130,246,0.12)' } },
    },
    series,
  });

  window.addEventListener('resize', () => chart.resize());
})();

// カルテ詳細: 需給（日証金の貸借取引残高）。2026-11-29 追加
// 上段: 融資残・貸株残の棒＋株価（右軸）／下段: 貸借倍率＋融資の残高回転日数
(() => {
  const el = document.getElementById('margin-data');
  if (!el) return;
  const d = JSON.parse(el.textContent);
  if (!d || d.empty || !d.dates || !d.dates.length) return;

  const tooltip = {
    trigger: 'axis',
    backgroundColor: 'rgba(11,18,32,0.95)',
    borderColor: '#3b82f6',
    textStyle: { color: '#e5e7eb', fontSize: 12 },
  };
  const xAxis = {
    type: 'category',
    data: d.dates,
    axisLabel: { color: '#87cefa', fontSize: 10 },
    axisLine: { lineStyle: { color: 'rgba(59,130,246,0.3)' } },
  };
  const yStyle = {
    axisLabel: { color: '#87cefa', fontSize: 10 },
    splitLine: { lineStyle: { color: 'rgba(59,130,246,0.12)' } },
  };
  const legend = { top: 0, textStyle: { color: '#cbd5e1', fontSize: 11 } };
  const charts = [];

  const box1 = document.getElementById('kt-margin-chart');
  if (box1) {
    const c = echarts.init(box1, null, { renderer: 'canvas' });
    c.setOption({
      backgroundColor: 'transparent',
      animationDuration: 500,
      legend,
      grid: { left: 10, right: 10, top: 30, bottom: 20, containLabel: true },
      tooltip,
      xAxis,
      yAxis: [
        { type: 'value', name: '株', nameTextStyle: { color: '#87cefa' }, ...yStyle },
        { type: 'value', scale: true, name: '株価', nameTextStyle: { color: '#87cefa' },
          axisLabel: { color: '#87cefa', fontSize: 10 }, splitLine: { show: false } },
      ],
      series: [
        { name: '融資残（買い）', type: 'bar', data: d.loan, itemStyle: { color: 'rgba(248,113,113,0.75)' } },
        { name: '貸株残（売り）', type: 'bar', data: d.lend, itemStyle: { color: 'rgba(96,165,250,0.75)' } },
        { name: '株価', type: 'line', yAxisIndex: 1, data: d.close, connectNulls: true,
          showSymbol: d.dates.length < 30, lineStyle: { width: 1.5, color: '#fcd34d' },
          itemStyle: { color: '#fcd34d' } },
      ],
    });
    charts.push(c);
  }

  const box2 = document.getElementById('kt-margin-ratio-chart');
  if (box2) {
    const c = echarts.init(box2, null, { renderer: 'canvas' });
    c.setOption({
      backgroundColor: 'transparent',
      animationDuration: 500,
      legend,
      grid: { left: 10, right: 10, top: 30, bottom: 20, containLabel: true },
      tooltip,
      xAxis,
      yAxis: [
        { type: 'value', scale: true, name: '倍', nameTextStyle: { color: '#87cefa' }, ...yStyle },
        { type: 'value', scale: true, name: '日', nameTextStyle: { color: '#87cefa' },
          axisLabel: { color: '#87cefa', fontSize: 10 }, splitLine: { show: false } },
      ],
      series: [
        { name: '貸借倍率', type: 'line', data: d.ratio, connectNulls: true,
          showSymbol: d.dates.length < 30, lineStyle: { width: 1.5, color: '#a78bfa' },
          itemStyle: { color: '#a78bfa' } },
        { name: '融資回転日数', type: 'line', yAxisIndex: 1, data: d.loan_days, connectNulls: true,
          showSymbol: d.dates.length < 30, lineStyle: { width: 1.5, color: '#f87171', type: 'dashed' },
          itemStyle: { color: '#f87171' } },
      ],
    });
    charts.push(c);
  }

  window.addEventListener('resize', () => charts.forEach((c) => c.resize()));
})();
