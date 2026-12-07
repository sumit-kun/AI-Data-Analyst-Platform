(() => {
  const API = window.location.port === '8000' ? '' : 'http://localhost:8000';
  const $ = (id) => document.getElementById(id);
  const els = {
    apiStatus: $('apiStatus'), activeDatasetPill: $('activeDatasetPill'),
    fileInput: $('fileInput'), uploadBtn: $('uploadBtn'), statusLine: $('statusLine'), errorBox: $('errorBox'),
    datasetSelect: $('datasetSelect'), refreshBtn: $('refreshBtn'), mRows: $('mRows'), mCols: $('mCols'), mMissing: $('mMissing'), mDup: $('mDup'),
    previewTable: $('previewTable'), previewInfo: $('previewInfo'), columnsTable: $('columnsTable'), missingTable: $('missingTable'),
    chartsQuality: $('chartsQuality'), chartsMain: $('chartsMain'), insightsList: $('insightsList'),
    chatLog: $('chatLog'), chatInput: $('chatInput'), chatSendBtn: $('chatSendBtn'), chatResult: $('chatResult')
  };
  const state = { datasetId: null, datasetName: '', charts: [] };

  const esc = (v) => String(v ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  const showErr = (m) => { els.errorBox.textContent = m || ''; els.errorBox.classList.toggle('hidden', !m); };

  async function api(path, opts = {}) {
    const r = await fetch(API + path, opts);
    const t = await r.text();
    let d; try { d = t ? JSON.parse(t) : null; } catch { d = t; }
    if (!r.ok) throw new Error((d && (d.detail || d.message)) || ('Request failed ' + r.status));
    return d;
  }

  function setApi(ok) {
    els.apiStatus.textContent = ok ? 'API: online' : 'API: offline';
    els.apiStatus.className = 'pill ' + (ok ? 'ok' : 'bad');
  }

  function setActiveDataset(name) {
    state.datasetName = name || '';
    els.activeDatasetPill.textContent = name ? name : 'No dataset';
    els.activeDatasetPill.title = name || '';
  }

  function tab(name) {
    document.querySelectorAll('.nav-item').forEach(b => b.classList.toggle('active', b.dataset.tab === name));
    document.querySelectorAll('.tab').forEach(t => t.classList.toggle('active', t.id === 'tab-' + name));
    if (state.charts.length) renderChartTab(name);
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }
  document.querySelectorAll('.nav-item').forEach(b => b.addEventListener('click', () => tab(b.dataset.tab)));

  async function loadDatasets() {
    const r = await api('/api/datasets');
    // The built-in demo dataset is hidden (the active dataset is always kept visible).
    const isDemo = (d) => /demo/i.test(String(d.name || '')) || /demo/i.test(String(d.dataset_id || ''));
    const ds = (r.datasets || []).filter(d => !isDemo(d) || d.dataset_id === state.datasetId);
    const opts = ds.map(d => '<option value="' + esc(d.dataset_id) + '">' + esc(d.name) + '</option>').join('');
    els.datasetSelect.innerHTML = (state.datasetId ? '' : '<option value="">' + (ds.length ? 'Select a dataset…' : 'No datasets yet') + '</option>') + opts;
    if (state.datasetId) els.datasetSelect.value = state.datasetId;
    return ds;
  }

  async function upload() {
    const f = els.fileInput.files && els.fileInput.files[0];
    if (!f) { showErr('Choose a CSV/XLSX/XLS file first.'); return; }
    els.uploadBtn.disabled = true;
    els.uploadBtn.textContent = 'Analyzing...';
    showErr('');
    els.statusLine.textContent = 'Uploading and analyzing...';
    try {
      const fd = new FormData();
      fd.append('file', f);
      const meta = await api('/api/upload', { method: 'POST', body: fd });
      state.datasetId = meta.dataset_id;
      await loadDatasets();
      els.datasetSelect.value = state.datasetId;
      await loadAll();
      els.statusLine.textContent = 'Loaded: ' + meta.name;
      els.fileInput.value = '';
    } catch (e) {
      showErr(e.message);
      els.statusLine.textContent = 'Upload failed.';
    } finally {
      els.uploadBtn.disabled = false;
      els.uploadBtn.textContent = 'Upload & Analyze';
    }
  }

  async function loadAll() {
    if (!state.datasetId) return;
    els.statusLine.textContent = 'Loading analysis...';
    showErr('');
    try {
      const [profile, analysis, preview] = await Promise.all([
        api('/api/datasets/' + encodeURIComponent(state.datasetId) + '/profile'),
        api('/api/datasets/' + encodeURIComponent(state.datasetId) + '/analyze'),
        api('/api/datasets/' + encodeURIComponent(state.datasetId) + '/preview?limit=20&offset=0')
      ]);
      renderProfile(profile, analysis);
      renderPreview(preview);
      renderCols(profile);
      renderMissing(analysis.missing_summary || []);
      renderInsights(analysis.insights || [], analysis.insight_report || null);
      renderCharts(analysis.charts || []);
      setActiveDataset(profile.name || state.datasetId);
      els.statusLine.textContent = 'Loaded: ' + (profile.name || state.datasetId);
    } catch (e) {
      showErr(e.message);
      els.statusLine.textContent = 'Failed to load dataset.';
    }
  }

  function renderProfile(profile, analysis) {
    els.mRows.textContent = (profile.rows ?? 0).toLocaleString();
    els.mCols.textContent = profile.columns ?? '-';
    const missCells = (analysis.missing_summary || []).reduce((a, b) => a + (b.missing || 0), 0);
    els.mMissing.textContent = missCells.toLocaleString();
    els.mDup.textContent = (profile.duplicate_rows ?? 0).toLocaleString();
  }

  function renderPreview(p) {
    const cols = p.columns || [];
    const rows = p.rows || [];
    els.previewInfo.textContent = 'Showing ' + rows.length + ' of ' + p.total;
    els.previewTable.querySelector('thead').innerHTML = '<tr>' + cols.map(c => '<th>' + esc(c) + '</th>').join('') + '</tr>';
    els.previewTable.querySelector('tbody').innerHTML = rows.map(r => '<tr>' + cols.map(c => '<td>' + esc(r[c]) + '</td>').join('') + '</tr>').join('') || '<tr><td class="muted">No rows</td></tr>';
  }

  function renderCols(profile) {
    els.columnsTable.querySelector('tbody').innerHTML = (profile.column_info || []).map(c => '<tr><td>' + esc(c.name) + '</td><td>' + esc(c.dtype) + '</td><td>' + esc(c.kind) + '</td><td>' + c.missing_pct + '%</td><td>' + c.unique + '</td></tr>').join('') || '<tr><td colspan="5" class="muted">No columns</td></tr>';
  }

  function renderMissing(items) {
    els.missingTable.querySelector('tbody').innerHTML = items.filter(i => i.missing > 0).map(i => '<tr><td>' + esc(i.column) + '</td><td>' + i.missing + '</td><td>' + i.missing_pct + '%</td></tr>').join('') || '<tr><td colspan="3" class="muted">No missing values</td></tr>';
  }

  function renderInsights(items, report) {
    if ((!items || !items.length) && !report) {
      els.insightsList.innerHTML = '<div class="empty-state"><div class="empty-title">No insights yet</div><p class="muted small">Upload a dataset on the Overview page to generate automated findings.</p></div>';
      return;
    }
    const rep = report || {};
    const grouped = rep.grouped || null;
    const summary = rep.summary || null;
    const order = ['Key Discoveries','Important Patterns','Data Quality Warnings','Anomalies','Opportunities for Further Investigation'];

    let html = '';
    if (summary) {
      const cards = [];
      if ((summary.dataset_overview || '').trim()) cards.push({k:'Dataset snapshot', v: summary.dataset_overview});
      const kd = (summary.key_discoveries || []).filter(Boolean);
      if (kd.length) cards.push({k:'Key discoveries', v: kd.slice(0,2).join(' ')});
      const dq = (summary.data_quality_issues || []).filter(Boolean);
      cards.push({k:'Data quality', v: dq.length ? dq.slice(0,3).join(' • ') : 'No major quality warnings detected.'});
      const next = (summary.recommended_next_analyses || []).filter(Boolean);
      if (next.length) cards.push({k:'Recommended next step', v: next[0]});
      if (cards.length) {
        html += '<div class="insights-summary">' + cards.map(c =>
          '<div class="summary-card"><div class="k">' + esc(c.k) + '</div><div class="v">' + esc(c.v) + '</div></div>'
        ).join('') + '</div>';
      }
    }

    function field(label, value) {
      const v = (value ?? '').toString().trim();
      if (!v) return '';
      return '<p><b>' + esc(label) + ':</b> ' + esc(v) + '</p>';
    }

    function renderCard(i) {
      const chartId = i.chart_id || '';
      const link = chartId ? '<div class="insight-meta">View related chart <span aria-hidden="true">→</span></div>' : '';
      const sev = ((i.severity || 'low') + '').toLowerCase();
      const cat = (i.category || '').toString().trim();
      const evidence = (i.evidence || '').toString().trim();
      const finding = (i.finding || i.what || '').toString().trim();
      const meaning = (i.interpretation || i.indicates || '').toString().trim();
      const importance = (i.importance || i.why || '').toString().trim();
      const recommendation = (i.recommendation || i.next || '').toString().trim();
      return '<div class="insight-card sev-' + esc(sev) + '" data-insight-chart="' + esc(chartId) + '">' +
        '<div class="insight-card-top">' +
          '<div class="insight-title-wrap">' + (cat ? '<div class="insight-cat">' + esc(cat) + '</div>' : '') + '<div class="insight-title">' + esc(i.title || 'Insight') + '</div></div>' +
          '<span class="sev ' + esc(sev) + '">' + esc(sev) + '</span>' +
        '</div>' +
        field('Finding', finding) +
        (evidence ? '<div class="evidence-box"><span class="evidence-label">Evidence</span><span class="evidence-text">' + esc(evidence) + '</span></div>' : '') +
        field('What it means', meaning) +
        field('Why it matters', importance) +
        field('Recommendation', recommendation) +
        link +
      '</div>';
    }

    const groupsToRender = [];
    if (grouped) {
      order.forEach(cat => { const arr = (grouped[cat] || []).filter(Boolean); if (arr.length) groupsToRender.push([cat, arr]); });
      Object.keys(grouped).forEach(cat => { if (order.includes(cat)) return; const arr = (grouped[cat] || []).filter(Boolean); if (arr.length) groupsToRender.push([cat, arr]); });
    }

    if (groupsToRender.length) {
      groupsToRender.forEach(([cat, arr]) => {
        const dotClass = (cat || '').toLowerCase().replace(/[^a-z]+/g,'-').replace(/(^-|-$)/g,'');
        html += '<div class="insight-group">' +
          '<div class="insight-group-title"><span class="group-dot ' + esc(dotClass) + '"></span>' + esc(cat) + ' <span class="count">' + arr.length + '</span></div>' +
          '<div class="insights-list">' + arr.map(renderCard).join('') + '</div>' +
        '</div>';
      });
    } else {
      const list = (items || []).filter(Boolean);
      if (!list.length) {
        html += '<div class="empty-state"><div class="empty-title">No major findings</div><p class="muted small">The automated checks did not detect notable issues or patterns for this dataset. Try asking a specific question in AI Chat.</p></div>';
      } else {
        html += '<div class="insights-list">' + list.map(renderCard).join('') + '</div>';
      }
    }
    els.insightsList.innerHTML = html;
  }

  // Design system: navy + bone carry the charts; chartreuse is a single highlight, never a default series colour.
  const FONT = 'Figtree, system-ui, sans-serif';
  const COLORS = {
    primary: '#F5F1EA', secondary: 'rgba(245,241,234,0.70)', accent: '#F0635A', success: 'rgba(245,241,234,0.70)', warning: '#F0635A', danger: '#F0635A',
    text: '#F5F1EA', muted: 'rgba(245,241,234,0.64)', grid: 'rgba(245,241,234,0.10)', gridSoft: 'rgba(245,241,234,0.05)', axis: 'rgba(245,241,234,0.30)',
    paper: '#161F45', plot: '#161F45', ink: '#F5F1EA', bg: '#0F1633',
    soft: 'rgba(245,241,234,0.72)', faint: 'rgba(245,241,234,0.36)', support: '#8F99DD', supportSoft: 'rgba(143,153,221,0.55)'
  };
  // Neutral ladder (cream → periwinkle → navy). Coral is only ever the first / highlighted item.
  const PALETTE = ['#F0635A','#F5F1EA','#C3C6DC','#9399B8','#6D749C','#4C5584','#DCDDEA','#7F86AB','#ACB0CC','#3A4574'];
  const SERIES = ['#F0635A','#F5F1EA','#8F99DD','#C3C6DC','#6D749C','#DCDDEA'];
  const fmtNum = (v) => (v !== null && v !== undefined && v !== '' && !isNaN(Number(v))) ? Number(v).toLocaleString(undefined, { maximumFractionDigits: 2 }) : String(v ?? '');

  function colorFor(role, i=0){
    const map = {primary:COLORS.primary, violet:COLORS.secondary, accent:COLORS.accent, warning:COLORS.warning, success:COLORS.success, danger:COLORS.danger, trend:COLORS.primary, info:COLORS.secondary};
    return map[role] || PALETTE[i % PALETTE.length];
  }

  function chartCard(c) {
    const sec = (c.section || 'chart').toLowerCase();
    const badge = sec === 'quality' ? 'Data Quality' : sec === 'distribution' ? 'Distribution' : sec === 'categorical' ? 'Categorical' : sec === 'relationships' ? 'Relationship' : sec === 'correlation' ? 'Correlation' : sec === 'timeseries' ? 'Time Series' : sec === 'outliers' ? 'Outliers' : 'Chart';
    const note = c.explanation || c.insight || '';
    const noteId = 'note_' + esc(c.id);
    const isLong = note.length > 180;
    if (c.type === 'note') {
      return '<div class="chart-card note-card">' +
        '<div class="chart-card-top"><div><span class="chart-badge">' + esc(badge) + '</span><div class="chart-title">' + esc(c.title || c.id) + '</div></div></div>' +
        '<div class="note-body"><div class="note-icon">i</div><div><p class="chart-note" style="margin-top:0">' + esc(note) + '</p>' +
        ((c.columns && c.columns.length) ? '<div class="note-cols">' + c.columns.map(x=>'<span class="mini-pill">'+esc(x)+'</span>').join('') + '</div>' : '') +
        '</div></div></div>';
    }
    return '<div class="chart-card" data-chart-id="' + esc(c.id) + '" data-section="' + esc(sec) + '">' +
      '<div class="chart-card-top">' +
        '<div><span class="chart-badge">' + esc(badge) + '</span><div class="chart-title">' + esc(c.title || c.id) + '</div></div>' +
        '<div class="chart-actions">' +
          '<button class="icon-btn" data-action="download" data-chart-id="' + esc(c.id) + '" title="Download PNG">PNG</button>' +
          '<button class="icon-btn" data-action="expand" data-chart-id="' + esc(c.id) + '" title="Expand">Expand</button>' +
        '</div>' +
      '</div>' +
      '<div class="chart-box" id="chart_' + esc(c.id) + '"></div>' +
      '<div class="chart-note-wrap">' +
        '<p class="chart-note ' + (isLong ? 'clamped' : '') + '" id="' + noteId + '">' + esc(note) + '</p>' +
        (isLong ? '<button class="link-btn" data-action="toggle-note" data-note-id="' + noteId + '">Show more</button>' : '') +
      '</div>' +
    '</div>';
  }

  function baseLayout(c) {
    return {
      margin: { t: 16, r: 18, b: 55, l: 60 },
      paper_bgcolor: COLORS.paper,
      plot_bgcolor: COLORS.plot,
      font: { family: FONT, color: COLORS.ink, size: 12 },
      xaxis: { gridcolor: COLORS.grid, zerolinecolor: COLORS.axis, showline: true, linecolor: COLORS.axis, tickfont: { size: 11, color: COLORS.muted }, title: { text: c.x_label || '', font: { size: 12, color: COLORS.muted }, standoff: 10 }, automargin: true },
      yaxis: { gridcolor: COLORS.grid, zerolinecolor: COLORS.axis, tickfont: { size: 11, color: COLORS.muted }, title: { text: c.y_label || '', font: { size: 12, color: COLORS.muted }, standoff: 10 }, automargin: true },
      legend: { orientation: 'h', yanchor: 'top', y: -0.3, xanchor: 'left', x: 0, font: { size: 11, color: COLORS.muted } },
      hoverlabel: { bgcolor: COLORS.ink, font: { color: COLORS.bg, family: FONT, size: 12 }, bordercolor: COLORS.ink },
      bargap: 0.25
    };
  }

  function plot(c) {
    const el = document.getElementById('chart_' + c.id);
    if (!el || typeof Plotly === 'undefined' || c.type === 'note') return;
    let data = [];
    let layout = baseLayout(c);
    const role = c.color_role || 'primary';

    if (c.type === 'histogram') {
      data = [{ type: 'histogram', x: c.x || [], marker: { color: COLORS.supportSoft, line: { color: COLORS.support, width: 1 } }, hovertemplate: '%{x}<br>Count: %{y}<extra></extra>' }];
      if (c.mean != null) layout.shapes = [{ type:'line', x0:c.mean, x1:c.mean, y0:0, y1:1, yref:'paper', line:{color:COLORS.accent, width:2, dash:'dash'} }];
      if (c.median != null) (layout.shapes ||= []).push({ type:'line', x0:c.median, x1:c.median, y0:0, y1:1, yref:'paper', line:{color:COLORS.ink, width:2, dash:'dot'} });
      if (layout.shapes && layout.shapes.length) layout.annotations = [
        ...(c.mean != null ? [{x:c.mean,y:1,yref:'paper',text:'Mean',showarrow:false,yanchor:'bottom',font:{size:11,color:COLORS.accent}}] : []),
        ...(c.median != null ? [{x:c.median,y:1,yref:'paper',text:'Median',showarrow:false,yanchor:'top',xanchor:'left',xshift:4,bgcolor:COLORS.paper,borderpad:2,font:{size:11,color:COLORS.ink}}] : [])
      ];
    } else if (c.type === 'bar') {
      data = [{ type: 'bar', x: c.x || [], y: c.y || [], marker: { color: (c.x||[]).map((_,i)=> i===0 ? COLORS.accent : COLORS.support), radius: 6 }, text: (c.y||[]).map((v,i)=> i===0 ? fmtNum(v) : ''), textposition: 'outside', cliponaxis: false, textfont: { size: 13, color: COLORS.accent, family: FONT }, hovertemplate: '%{x}: %{y}<extra></extra>' }];
      layout.margin.t = 32;
    } else if (c.type === 'barh') {
      data = [{ type: 'bar', orientation:'h', x: c.x || [], y: c.y || [], marker: { color: (c.x||[]).map(v => v === Math.max(...(c.x||[]).map(Number)) ? COLORS.accent : COLORS.support), radius: 6 }, text: (c.x||[]).map(v => v === Math.max(...(c.x||[]).map(Number)) ? fmtNum(v) : ''), textposition: 'outside', cliponaxis: false, textfont: { size: 13, color: COLORS.accent, family: FONT }, hovertemplate: '%{y}: %{x}<extra></extra>' }];
      layout.margin.r = 48;
      layout.margin.l = 90;
    } else if (c.type === 'donut') {
      const manySlices = (c.labels||[]).length > 4;
      const sliceColors = (c.labels||[]).map((_,i)=>{ const v=(c.values||[]).map(Number), t=v.reduce((x,y)=>x+y,0)||1, m=v.indexOf(Math.max(...v)); return (i===m && v[m]/t<0.6) ? COLORS.accent : PALETTE.slice(1)[i%(PALETTE.length-1)]; });
      const darkText = ['#F0635A','#F5F1EA','#C3C6DC','#9399B8','#DCDDEA','#ACB0CC'];
      data = [{ type: 'pie', labels: c.labels || [], values: c.values || [], hole: 0.58, sort: false, marker: { colors: sliceColors, line: { color: COLORS.paper, width: 2 } }, textinfo: manySlices ? 'percent' : 'label+percent', textposition: manySlices ? 'inside' : 'outside', insidetextfont: { size: 11, color: sliceColors.map(col => darkText.includes(col) ? COLORS.bg : COLORS.ink) }, outsidetextfont: { size: 11, color: COLORS.ink }, automargin: true, hovertemplate: '%{label}: %{value} (%{percent})<extra></extra>' }];
      layout.margin = {t:20,r:20,b:20,l:20};
      layout.showlegend = manySlices;
      if (manySlices) layout.legend = { orientation: 'v', x: 1.02, y: 0.5, xanchor: 'left', font: { size: 11, color: COLORS.muted } };
    } else if (c.type === 'box') {
      data = [{ type: 'box', y: c.y || [], name: c.y_label || 'Value', boxmean: true, marker: { color: COLORS.accent }, fillcolor: 'rgba(240,99,90,0.18)', line: { color: COLORS.accent, width: 2 }, hovertemplate: 'Value: %{y}<extra></extra>' }];
    } else if (c.type === 'box_group') {
      data = (c.series || []).map((s,i) => ({ type:'box', name:s.name, y:s.y||[], boxmean:true, marker:{color:SERIES[i%SERIES.length]}, line:{color:SERIES[i%SERIES.length], width:1.5}, fillcolor: ['rgba(240,99,90,0.16)','rgba(245,241,234,0.10)','rgba(143,153,221,0.16)','rgba(195,198,220,0.10)','rgba(109,116,156,0.16)','rgba(220,221,234,0.10)'][i%6] }));
      layout.boxmode = 'group';
    } else if (c.type === 'scatter') {
      data = [{ type:'scattergl', mode:'markers', x:c.x||[], y:c.y||[], marker:{ size:8, opacity:0.78, color: COLORS.accent, line:{color: COLORS.ink, width:0.6} }, hovertemplate: (c.x_label||'X')+': %{x}<br>'+(c.y_label||'Y')+': %{y}<extra></extra>' }];
    } else if (c.type === 'line') {
      const lineColor = COLORS.accent;
      data = [{ type:'scatter', mode:'lines+markers+text', x:c.x||[], y:c.y||[], line:{ color: lineColor, width:2.5, shape:'spline', smoothing:0.35 }, marker:{ size:(c.y||[]).map((_,i,a)=> i===a.length-1 ? 10 : 6), color:(c.y||[]).map((_,i,a)=> i===a.length-1 ? COLORS.accent : COLORS.paper), line:{color:(c.y||[]).map((_,i,a)=> i===a.length-1 ? COLORS.accent : lineColor), width:2} }, fill:'tozeroy', fillcolor:'rgba(240,99,90,0.12)', fillgradient:{ type:'vertical', colorscale:[[0,'rgba(240,99,90,0)'],[1,'rgba(240,99,90,0.38)']] }, text:(c.y||[]).map((v,i,a)=> i===a.length-1 ? fmtNum(v) : ''), textposition:'top left', cliponaxis:false, textfont:{ size:13, color:COLORS.ink, family:FONT }, hovertemplate: '%{x}: %{y}<extra></extra>' }];
      layout.margin.t = 32;
    } else if (c.type === 'heatmap') {
      const isMissing = role === 'missing';
      const isDiverging = role === 'diverging';
      data = [{ type:'heatmap', z:c.z||[], x:c.x||[], y:c.y||[], colorscale: isDiverging ? [[0,'#F5F1EA'],[0.5,'#161F45'],[1,'#F0635A']] : (isMissing ? [[0,'#161F45'],[1,'#F0635A']] : [[0,'#161F45'],[1,'#F5F1EA']]), zmid: isDiverging ? 0 : undefined, xgap: 2, ygap: 2, hovertemplate: '%{y} / %{x}: %{z}<extra></extra>', showscale: true, colorbar: { thickness: 10, outlinewidth: 0, tickfont: { size: 10, color: COLORS.muted } } }];
      if (c.annotate && (c.z||[]).length && (c.z[0]||[]).length <= 12) {
        const anns = [];
        for (let i=0;i<(c.y||[]).length;i++) for (let j=0;j<(c.x||[]).length;j++) { const v = (c.z[i]||[])[j]; if (v===null||v===undefined) continue; anns.push({x:c.x[j], y:c.y[i], text: String(v), showarrow:false, font:{size:10, color: (Math.abs(Number(v))>0.6 || (isDiverging && Number(v)<-0.6)) ? COLORS.bg : COLORS.ink}}); }
        layout.annotations = anns;
      }
      layout.margin.l = 100;
    }

    if (c.type !== 'donut' && c.type !== 'heatmap') {
      layout.yaxis.gridcolor = COLORS.grid;
      layout.xaxis.gridcolor = (c.type === 'barh') ? COLORS.grid : COLORS.gridSoft;
    }
    try {
      Plotly.newPlot(el, data, layout, { responsive: true, displayModeBar: false });
      el._chartSpec = c;
    } catch (e) {
      el.innerHTML = '<div class="muted small">Chart render error</div>';
    }
  }

  function renderSection(container, charts, emptyText) {
    if (!charts.length) { container.innerHTML = '<div class="muted">' + esc(emptyText) + '</div>'; return; }
    container.innerHTML = charts.map(chartCard).join('');
  }

  function getQualityCharts() { return state.charts.filter(c => c.section === 'quality' || c.id.startsWith('missing') || c.id === 'quality_overview' || c.id === 'id_columns_note'); }
  function getMainCharts() { return state.charts.filter(c => !(c.section === 'quality' || c.id.startsWith('missing') || c.id === 'quality_overview' || c.id === 'id_columns_note')); }

  function getFilteredMainCharts() {
    const all = getMainCharts();
    const active = document.querySelector('.filter-chip.active');
    const f = active ? active.getAttribute('data-chart-filter') : 'all';
    if (!f || f === 'all') return all;
    return all.filter(c => (c.section || '') === f);
  }

  function updateChartFilterCounts() {
    const all = getMainCharts();
    const counts = { all: all.length, distribution:0, categorical:0, relationships:0, correlation:0, timeseries:0, outliers:0 };
    all.forEach(c => { const k=c.section||''; if (counts[k] !== undefined) counts[k]++; });
    document.querySelectorAll('.filter-chip[data-chart-filter]').forEach(btn => {
      const k = btn.getAttribute('data-chart-filter');
      const labelMap = {all:'All', distribution:'Distribution', categorical:'Categorical', relationships:'Relationships', correlation:'Correlation', timeseries:'Time Series', outliers:'Outliers'};
      const label = labelMap[k] || k;
      btn.textContent = label + ' (' + (counts[k] || 0) + ')';
      btn.style.display = (k !== 'all' && (counts[k]||0) === 0) ? 'none' : '';
    });
    const badge = document.getElementById('chartCountBadge');
    if (badge) badge.textContent = all.length + ' chart' + (all.length === 1 ? '' : 's');
  }

  function renderCharts(charts) {
    state.charts = charts || [];
    renderSection(els.chartsQuality, getQualityCharts(), 'No quality charts.');
    updateChartFilterCounts();
    renderSection(els.chartsMain, getFilteredMainCharts(), 'No charts for this filter.');
    renderChartTab(document.querySelector('.nav-item.active')?.dataset.tab || 'overview');
  }

  function renderChartTab(name) {
    const quality = getQualityCharts();
    const main = getFilteredMainCharts();
    if (name === 'quality') quality.forEach(plot);
    if (name === 'charts') main.forEach(plot);
  }

  function appendMsg(role, text) {
    const d = document.createElement('div');
    d.className = 'msg ' + role;
    d.innerHTML = '<div class="bubble">' + esc(text) + '</div>';
    els.chatLog.appendChild(d);
    els.chatLog.scrollTop = els.chatLog.scrollHeight;
  }

  function renderChatResult(payload) {
    if (!payload || payload.mode !== 'sql' || !payload.result) {
      els.chatResult.classList.add('hidden');
      els.chatResult.innerHTML = '';
      return;
    }
    const cols = payload.result.columns || [];
    const rows = payload.result.rows || [];
    const head = cols.map(c => '<th>' + esc(c) + '</th>').join('');
    const body = rows.slice(0, 20).map(row => '<tr>' + cols.map((_, i) => '<td>' + esc(row[i]) + '</td>').join('') + '</tr>').join('');
    els.chatResult.innerHTML =
      '<div class="panel-head"><h3>Data result</h3><span class="muted small">Generated from your question</span></div>' +
      '<div class="chart-card" style="margin-bottom:12px"><div class="chart-title">Chart</div><div id="chart_chat" class="chart-box"></div></div>' +
      '<div class="result-meta">Showing ' + Math.min(rows.length, 20) + ' of ' + (payload.result.row_count ?? rows.length) + ' rows</div>' +
      '<div class="table-wrap" style="margin-bottom:12px"><table><thead><tr>' + head + '</tr></thead><tbody>' + (body || '<tr><td class="muted">No rows</td></tr>') + '</tbody></table></div>' +
      '<details><summary><b>How this was calculated (SQL)</b></summary><pre class="sql-block">' + esc(payload.sql || '') + '</pre></details>';
    els.chatResult.classList.remove('hidden');
    renderChatChart(payload.chart_spec || {}, cols, rows);
  }

  function renderChatChart(spec, cols, rows) {
    const el = document.getElementById('chart_chat');
    if (!el) return;
    if (typeof Plotly === 'undefined') { el.innerHTML = '<div class="muted small">Plotly not loaded.</div>'; return; }
    let data = [];
    let layout = {
      margin: { t: 30, r: 15, b: 45, l: 55 }, paper_bgcolor: COLORS.paper, plot_bgcolor: COLORS.plot,
      font: { family: FONT, color: COLORS.ink, size: 12 },
      title: { text: spec.title || '', x: 0, xanchor: 'left', font: { size: 14, color: COLORS.ink } },
      hoverlabel: { bgcolor: COLORS.ink, font: { color: COLORS.bg, family: FONT, size: 12 }, bordercolor: COLORS.ink }
    };
    const axisStyle = (t, grid = true) => ({ showgrid: grid, title: { text: t || '', font: { size: 12, color: COLORS.muted } }, gridcolor: COLORS.grid, linecolor: COLORS.axis, tickfont: { size: 11, color: COLORS.muted }, automargin: true });

    if (spec.type === 'line') {
      const xi = cols.indexOf(spec.x); const yi = cols.indexOf(spec.y);
      if (xi > -1 && yi > -1) data = [{ type: 'scatter', mode: 'lines+markers', x: rows.map(rw => rw[xi]), y: rows.map(rw => rw[yi]), line: { color: COLORS.primary, width: 2.5 }, marker: { size: 6, color: COLORS.paper, line: { color: COLORS.primary, width: 2 } } }];
      layout.xaxis = axisStyle(spec.x, false); layout.yaxis = axisStyle(spec.y); layout.bargap = 0.3;
    } else if (spec.type === 'bar') {
      const xi = cols.indexOf(spec.x); const yi = cols.indexOf(spec.y);
      if (xi > -1 && yi > -1) data = [{ type: 'bar', x: rows.map(rw => rw[xi]), y: rows.map(rw => rw[yi]), marker: { color: rows.map((_,i)=> i===0 ? COLORS.accent : COLORS.support) } }];
      layout.xaxis = axisStyle(spec.x, false); layout.yaxis = axisStyle(spec.y); layout.bargap = 0.3;
    } else if (spec.type === 'pie') {
      const ni = cols.indexOf(spec.names); const vi = cols.indexOf(spec.values);
      if (ni > -1 && vi > -1) data = [{ type: 'pie', labels: rows.map(rw => rw[ni]), values: rows.map(rw => rw[vi]), hole: 0.55, marker: { colors: PALETTE, line: { color: COLORS.paper, width: 2 } } }];
    } else {
      el.innerHTML = '<div class="muted small">Table view is best for this result.</div>';
      return;
    }

    if (!data.length) { el.innerHTML = '<div class="muted small">No chartable data.</div>'; return; }
    try { Plotly.newPlot(el, data, layout, { responsive: true, displayModeBar: false }); }
    catch (e) { el.innerHTML = '<div class="muted small">Chart error</div>'; }
  }

  // Turns a raw query result into a plain-English sentence. Only used when the backend
  // sends its generic "The query returned N row(s)..." template instead of a real answer.
  function humanizeAnswer(r, question) {
    const raw = (r && r.answer) ? String(r.answer) : '';
    const generic = !raw || /^\s*the query returned/i.test(raw);
    const res = r && r.result;
    if (!generic || !res || !Array.isArray(res.columns) || !Array.isArray(res.rows)) return raw || 'No answer.';
    const cols = res.columns, rows = res.rows;
    const nice = (s) => String(s).replace(/_/g, ' ').trim();
    const isNum = (v) => v !== null && v !== '' && v !== undefined && typeof v !== 'boolean' && !isNaN(Number(v));
    const fmt = (v) => {
      if (isNum(v)) return Number(v).toLocaleString(undefined, { maximumFractionDigits: 2 });
      const m = /^(\d{4})-(\d{2})(?:-\d{2})?/.exec(String(v));
      if (m && Number(m[2]) >= 1 && Number(m[2]) <= 12) {
        return new Date(Number(m[1]), Number(m[2]) - 1, 1).toLocaleString('en-US', { month: 'long', year: 'numeric' });
      }
      return String(v);
    };
    if (!rows.length) return "I couldn't find any matching data for that question.";
    const sample = rows[0] || [];
    const numIdx = cols.findIndex((_, i) => isNum(sample[i]) && !/(^|_)(id|year|month|day)$/i.test(cols[i]));
    const labelIdx = cols.findIndex((_, i) => i !== numIdx);
    const q = String(question || '').toLowerCase();
    const sup = /(lowest|least|minimum|\bmin\b|worst|smallest|fewest)/.test(q) ? 'lowest'
              : /(highest|most|top|maximum|\bmax\b|best|biggest|largest)/.test(q) ? 'highest' : '';
    if (rows.length === 1) {
      if (numIdx === -1) return cols.map((c, i) => nice(c) + ': ' + fmt(sample[i])).join(', ') + '.';
      const metric = nice(cols[numIdx]), val = fmt(sample[numIdx]);
      if (labelIdx === -1) return 'The ' + metric + ' is ' + val + '.';
      return fmt(sample[labelIdx]) + ' has the ' + (sup ? sup + ' ' : '') + metric + ', at ' + val + '.';
    }
    if (numIdx === -1 || labelIdx === -1) return 'I found ' + rows.length + ' results. The full table is shown below.';
    const metric = nice(cols[numIdx]);
    const top = rows.slice(0, 5).map(rw => fmt(rw[labelIdx]) + ' (' + fmt(rw[numIdx]) + ')').join(', ');
    const total = res.row_count ?? rows.length;
    return 'Here are the results by ' + metric + ': ' + top + (total > 5 ? ', and ' + (total - 5) + ' more' : '') + '. The chart and table below show the full picture.';
  }

  async function sendChat() {
    const m = (els.chatInput.value || '').trim();
    if (!m) return;
    if (!state.datasetId) { appendMsg('assistant', 'Please upload/select a dataset from the Overview page first.'); return; }
    appendMsg('user', m);
    els.chatInput.value = '';
    els.chatSendBtn.disabled = true;
    try {
      const r = await api('/api/query', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ dataset_id: state.datasetId, message: m }) });
      appendMsg('assistant', humanizeAnswer(r, m));
      renderChatResult(r);
    } catch (e) {
      appendMsg('assistant', 'Error: ' + e.message);
      els.chatResult.classList.add('hidden');
    } finally {
      els.chatSendBtn.disabled = false;
      els.chatInput.focus();
    }
  }

  function bindChartActions() {
    document.body.addEventListener('click', async (e) => {
      const insightCard = e.target.closest('[data-insight-chart]');
      if (insightCard && !e.target.closest('[data-action]')) {
        const chartId = insightCard.getAttribute('data-insight-chart');
        if (chartId) {
          const spec = state.charts.find(x => x.id === chartId) || state.charts.find(x => chartId && x.id.includes(chartId.replace(/^(box_|hist_|cat_|donut_)/,'')));
          if (spec) {
            // switch to charts or quality tab
            const sec = spec.section || '';
            tab((sec === 'quality' || spec.id.startsWith('missing') || spec.id==='quality_overview') ? 'quality' : 'charts');
            setTimeout(() => {
              openChartModal(spec);
              // also scroll chart into view
              const el = document.getElementById('chart_' + spec.id);
              if (el) { const card = el.closest('.chart-card'); if (card) card.scrollIntoView({behavior:'smooth', block:'center'}); }
            }, 100);
          } else {
            // no chart but maybe still switch
            tab('charts');
          }
        }
      }
      const btn = e.target.closest('[data-action]');
      if (!btn) return;
      const action = btn.getAttribute('data-action');
      if (action === 'toggle-note') {
        const note = document.getElementById(btn.getAttribute('data-note-id'));
        if (!note) return;
        note.classList.toggle('clamped');
        btn.textContent = note.classList.contains('clamped') ? 'Show more' : 'Show less';
      }
      if (action === 'download') {
        const id = btn.getAttribute('data-chart-id');
        const el = document.getElementById('chart_' + id);
        if (el && window.Plotly) Plotly.downloadImage(el, {format:'png', filename:id, height:700, width:1100, scale:2});
      }
      if (action === 'expand') {
        const id = btn.getAttribute('data-chart-id');
        const spec = state.charts.find(x => x.id === id);
        if (spec) openChartModal(spec);
      }
    });
  }

  function openChartModal(spec) {
    const modal = document.getElementById('chartModal');
    const title = document.getElementById('chartModalTitle');
    const note = document.getElementById('chartModalNote');
    const box = document.getElementById('chartModalPlot');
    title.textContent = spec.title || spec.id;
    note.textContent = spec.explanation || spec.insight || '';
    modal.classList.remove('hidden');
    box.id = 'chartModalPlot';
    // render into modal
    const temp = Object.assign({}, spec, { id: '__modal__' });
    box.innerHTML = '<div class="chart-box" id="chart___modal__" style="min-height:420px"></div>';
    setTimeout(() => plot(temp), 30);
  }
  function closeChartModal() {
    const modal = document.getElementById('chartModal');
    modal.classList.add('hidden');
    const box = document.getElementById('chartModalPlot');
    box.innerHTML = '';
  }

  function bindChartFilters() {
    document.querySelectorAll('.filter-chip[data-chart-filter]').forEach(btn => {
      btn.addEventListener('click', () => {
        document.querySelectorAll('.filter-chip[data-chart-filter]').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        renderSection(els.chartsMain, getFilteredMainCharts(), 'No charts for this filter.');
        renderChartTab('charts');
      });
    });
  }

  async function init() {
    bindChartActions();
    bindChartFilters();
    const modalClose = document.getElementById('chartModalClose');
    const modalBackdrop = document.getElementById('chartModalBackdrop');
    if (modalClose) modalClose.addEventListener('click', closeChartModal);
    if (modalBackdrop) modalBackdrop.addEventListener('click', closeChartModal);
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape') closeChartModal(); });

    els.uploadBtn.addEventListener('click', upload);
    els.refreshBtn.addEventListener('click', async () => { await loadDatasets(); await loadAll(); });
    els.datasetSelect.addEventListener('change', async (e) => { state.datasetId = e.target.value; await loadAll(); });
    els.chatSendBtn.addEventListener('click', sendChat);
    els.chatInput.addEventListener('keydown', (e) => { if (e.key === 'Enter') sendChat(); });

    try { await api('/api/health'); setApi(true); } catch { setApi(false); }
    try {
      await loadDatasets();  // start empty: nothing is auto-loaded until you upload or choose a dataset
    } catch (e) { /* ignore */ }

    appendMsg('assistant', 'Hi! Upload a dataset on the Overview page. Then you can ask me anything here — summaries, data quality issues, trends, or specific questions like "Which category has the highest sales?".');
  }

  document.addEventListener('DOMContentLoaded', init);
})();