(() => {
  const $ = (id) => document.getElementById(id);
  const state = {
    user: null,
    selected: null,
    logOffset: 0,
    filesPath: '',
    theme: localStorage.getItem('ymd_theme') || 'light',
  };
  const labels = { queued: 'в очереди', running: 'идёт', completed: 'готово', failed: 'ошибка', cancelled: 'отменено' };

  const icon = (name, cls = '') => `<svg class="icon ${cls}"><use href="#i-${name}"></use></svg>`;
  const escapeHtml = (s) => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  function notify(msg, error = false) {
    const el = $('notice');
    el.textContent = msg;
    el.classList.toggle('error', error);
    el.hidden = false;
    clearTimeout(notify._t);
    notify._t = setTimeout(() => { el.hidden = true; }, error ? 6000 : 3000);
  }

  async function api(url, options = {}) {
    const res = await fetch(url, {
      credentials: 'same-origin',
      headers: options.body ? { 'Content-Type': 'application/json' } : {},
      ...options,
    });
    const text = await res.text();
    let data = {};
    try { data = text ? JSON.parse(text) : {}; } catch { data = { detail: text }; }
    if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
    return data;
  }

  function applyTheme() {
    document.documentElement.dataset.theme = state.theme;
    $('theme-toggle').querySelector('use').setAttribute('href', `#i-${state.theme === 'dark' ? 'sun' : 'moon'}`);
  }

  function showApp(user) {
    state.user = user;
    $('auth-card').hidden = true;
    $('main-app').hidden = false;
    $('user-chip').hidden = false;
    $('user-chip').textContent = user.username;
    $('users-btn').hidden = !user.is_admin;
    $('logout-btn').hidden = false;
    updateTokenBadge(user);
    loadSettings();
    refreshJobs();
    loadFiles('');
  }

  function updateTokenBadge(user) {
    const badge = $('token-state');
    badge.textContent = user.yandex_token_set ? 'Токен сохранён' : 'Токен не сохранён';
    badge.classList.toggle('ready', !!user.yandex_token_set);
    $('token-delete').hidden = !user.yandex_token_set;
  }

  async function checkAuth() {
    try {
      showApp(await api('/api/auth/me'));
    } catch {
      $('auth-card').hidden = false;
      $('main-app').hidden = true;
    }
  }

  async function authSubmit(e) {
    e.preventDefault();
    const payload = { username: $('auth-username').value.trim(), password: $('auth-password').value };
    try {
      const { user } = await api('/api/auth/login', { method: 'POST', body: JSON.stringify(payload) });
      $('auth-password').value = '';
      showApp({ ...user, yandex_token_set: false });
      notify('Добро пожаловать');
    } catch (err) { notify(err.message, true); }
  }

  function formValues() {
    return {
      url: $('url').value.trim(),
      urls_text: $('urls_text').value.trim(),
      subdir: $('subdir').value.trim(),
      quality: Number($('quality').value),
      lyrics_format: $('lyrics_format').value,
      cover_resolution: $('cover_resolution').value,
      mp3_bitrate: Number($('mp3_bitrate').value),
      delay: Number($('delay').value),
      timeout: Number($('timeout').value),
      tries: Number($('tries').value),
      retry_delay: Number($('retry_delay').value),
      compatibility_level: Number($('compatibility_level').value),
      skip_existing: $('skip_existing').checked,
      embed_cover: $('embed_cover').checked,
      only_music: $('only_music').checked,
      stick_to_artist: $('stick_to_artist').checked,
      unsafe_path: $('unsafe_path').checked,
      flat_folder: $('flat_folder').checked,
      convert_mp3: $('convert_mp3').checked,
    };
  }

  async function loadSettings() {
    try {
      const { values = {} } = await api('/api/settings');
      Object.entries(values).forEach(([key, value]) => {
        const el = $(key);
        if (!el) return;
        if (typeof value === 'boolean') el.checked = value;
        else el.value = String(value);
      });
    } catch { /* ignore */ }
  }

  function saveSettings() {
    if (!state.user) return;
    const values = formValues();
    delete values.url;
    delete values.urls_text;
    api('/api/settings', { method: 'PUT', body: JSON.stringify({ values }) }).catch(() => {});
  }

  async function saveToken() {
    const token = $('token-input').value.trim();
    if (!token) return notify('Введите токен', true);
    try {
      await api('/api/auth/token', { method: 'PUT', body: JSON.stringify({ token }) });
      $('token-input').value = '';
      updateTokenBadge(await api('/api/auth/me'));
      notify('Токен сохранён');
    } catch (err) { notify(err.message, true); }
  }

  async function deleteToken() {
    try {
      await api('/api/auth/token', { method: 'DELETE' });
      updateTokenBadge({ yandex_token_set: false });
      notify('Токен удалён');
    } catch (err) { notify(err.message, true); }
  }

  function toggleTokenVisibility() {
    const input = $('token-input');
    const visible = input.type === 'password';
    input.type = visible ? 'text' : 'password';
    $('token-show').querySelector('use').setAttribute('href', `#i-${visible ? 'eye-off' : 'eye'}`);
    $('token-show').title = visible ? 'Скрыть токен' : 'Показать токен';
    $('token-show').setAttribute('aria-label', $('token-show').title);
  }

  async function refreshJobs() {
    if (!state.user) return;
    try {
      const { items } = await api('/api/jobs');
      const list = $('job-list');
      if (!items.length) { list.innerHTML = '<div class="empty">Задач нет</div>'; return; }
      list.innerHTML = items.map(j => `
        <div class="job-item ${j.id === state.selected ? 'active' : ''}" data-id="${j.id}">
          <span class="job-title">${escapeHtml(j.title || j.id)}</span>
          <span class="job-meta"><span class="status-${j.status}">${labels[j.status] || j.status}</span> · ${j.done}${j.total ? '/' + j.total : ''}</span>
        </div>`).join('');
      list.querySelectorAll('[data-id]').forEach(el => el.addEventListener('click', () => selectJob(el.dataset.id)));
      if (!state.selected && items.length) selectJob(items[0].id);
    } catch (err) { if (err.message.includes('401')) location.reload(); }
  }

  async function selectJob(id) {
    state.selected = id;
    state.logOffset = 0;
    $('detail-logs').textContent = '';
    refreshJobs();
    await refreshDetail();
  }

  async function refreshDetail() {
    if (!state.selected) return;
    try {
      const j = await api(`/api/jobs/${state.selected}?log_offset=${state.logOffset}`);
      $('detail-title').textContent = j.title || j.id;
      const badge = $('detail-status');
      badge.textContent = labels[j.status] || j.status;
      badge.className = `badge status-${j.status}`;
      const pct = j.total ? Math.min(100, Math.round(j.done / j.total * 100)) : (j.status === 'completed' ? 100 : 0);
      $('detail-progress').style.width = pct + '%';
      $('detail-meta').textContent = `Обработано: ${j.done}${j.total ? ' / ' + j.total : ''} · пропущено: ${j.skipped} · ошибок: ${j.failed}${j.current ? ' · ' + j.current : ''}`;
      if (j.logs?.length) {
        const logs = $('detail-logs');
        logs.textContent += (logs.textContent && !logs.textContent.endsWith('\n') ? '\n' : '') + j.logs.join('\n');
        logs.scrollTop = logs.scrollHeight;
      }
      state.logOffset = j.log_offset ?? state.logOffset;
      $('job-cancel').disabled = !['queued', 'running'].includes(j.status);
    } catch { /* ignore */ }
  }

  async function submitDownload(e) {
    e.preventDefault();
    const payload = formValues();
    if (!payload.url && !payload.urls_text) return notify('Укажите ссылку или список', true);
    saveSettings();
    const btn = $('submit-btn');
    btn.disabled = true;
    $('submit-label').textContent = 'Создание…';
    try {
      const job = await api('/api/jobs', { method: 'POST', body: JSON.stringify(payload) });
      $('url').value = '';
      $('urls_text').value = '';
      await refreshJobs();
      await selectJob(job.id);
      notify('Задача создана');
    } catch (err) { notify(err.message, true); }
    finally { btn.disabled = false; $('submit-label').textContent = 'Начать загрузку'; }
  }

  function fmtSize(n) {
    if (n == null) return '—';
    if (n < 1024) return n + 'Б';
    if (n < 1048576) return (n / 1024).toFixed(1) + 'К';
    return (n / 1048576).toFixed(1) + 'М';
  }

  async function loadFiles(path = '') {
    if (!state.user) return;
    state.filesPath = path;
    const segments = path.split('/').filter(Boolean);
    $('crumbs').innerHTML = `<a href="#" data-path="">${icon('folder')}корень</a>` + segments.map((part, i) =>
      ` / <a href="#" data-path="${escapeHtml(segments.slice(0, i + 1).join('/'))}">${escapeHtml(part)}</a>`
    ).join('');
    $('crumbs').querySelectorAll('a').forEach(a => a.addEventListener('click', e => { e.preventDefault(); loadFiles(a.dataset.path); }));
    try {
      const { items } = await api('/api/files?path=' + encodeURIComponent(path));
      $('file-list').innerHTML = items.length ? items.map(f => `
        <div class="file-row">
          <div class="file-name">${f.is_dir
            ? `<button type="button" data-dir="${escapeHtml(f.path)}" title="Открыть папку">${icon('folder')}${escapeHtml(f.name)}</button>`
            : `<span title="${escapeHtml(f.name)}">${icon('music')}${escapeHtml(f.name)}</span>`}</div>
          <div class="file-size">${f.is_dir ? 'папка' : fmtSize(f.size)}</div>
          <div class="file-action">${f.is_dir ? '' : `<a href="/api/files/download?path=${encodeURIComponent(f.path)}" title="Скачать" aria-label="Скачать">${icon('download')}</a>`}</div>
        </div>`).join('') : '<div class="empty">Папка пуста</div>';
      $('file-list').querySelectorAll('[data-dir]').forEach(b => b.addEventListener('click', () => loadFiles(b.dataset.dir)));
    } catch (err) { notify(err.message, true); }
  }

  function openUsers() {
    $('users-modal').hidden = false;
    $('new-username').focus();
    loadUsers();
  }

  function closeUsers() {
    $('users-modal').hidden = true;
    $('create-user-form').reset();
  }

  async function loadUsers() {
    try {
      const { items } = await api('/api/admin/users');
      $('user-list').innerHTML = items.map(u => `
        <div class="user-row">
          <span>${icon(u.is_admin ? 'shield' : 'users')}${escapeHtml(u.username)}</span>
          <span class="badge">${u.is_admin ? 'администратор' : 'пользователь'}</span>
        </div>`).join('') || '<div class="empty">Нет пользователей</div>';
    } catch (err) { notify(err.message, true); }
  }

  async function createUser(e) {
    e.preventDefault();
    const payload = {
      username: $('new-username').value.trim(),
      password: $('new-password').value,
      is_admin: $('new-is-admin').checked,
    };
    try {
      await api('/api/admin/users', { method: 'POST', body: JSON.stringify(payload) });
      $('create-user-form').reset();
      $('new-username').focus();
      await loadUsers();
      notify(`Пользователь ${payload.username} создан`);
    } catch (err) { notify(err.message, true); }
  }

  function bind() {
    applyTheme();
    $('theme-toggle').addEventListener('click', () => {
      state.theme = state.theme === 'dark' ? 'light' : 'dark';
      localStorage.setItem('ymd_theme', state.theme);
      applyTheme();
    });
    $('auth-form').addEventListener('submit', authSubmit);
    $('logout-btn').addEventListener('click', async () => { await api('/api/auth/logout', { method: 'POST' }); location.reload(); });
    $('users-btn').addEventListener('click', openUsers);
    document.querySelectorAll('[data-close-modal]').forEach(el => el.addEventListener('click', closeUsers));
    document.addEventListener('keydown', e => { if (e.key === 'Escape' && !$('users-modal').hidden) closeUsers(); });
    $('create-user-form').addEventListener('submit', createUser);
    $('token-save').addEventListener('click', saveToken);
    $('token-delete').addEventListener('click', deleteToken);
    $('token-show').addEventListener('click', toggleTokenVisibility);
    $('download-form').addEventListener('submit', submitDownload);
    ['quality','lyrics_format','cover_resolution','mp3_bitrate','subdir','delay','timeout','tries','retry_delay','compatibility_level','skip_existing','embed_cover','only_music','stick_to_artist','unsafe_path','flat_folder','convert_mp3'].forEach(id => $(id).addEventListener('change', saveSettings));
    $('urls-file').addEventListener('change', async e => {
      const file = e.target.files[0];
      if (!file) return;
      const text = await file.text();
      $('urls_text').value = ($('urls_text').value ? $('urls_text').value + '\n' : '') + text.trim();
      e.target.value = '';
    });
    $('jobs-refresh').addEventListener('click', () => { refreshJobs(); refreshDetail(); });
    $('jobs-clear').addEventListener('click', async () => {
      if (!confirm('Очистить завершённые, отменённые и ошибочные задачи?')) return;
      await api('/api/jobs/clear', { method: 'DELETE', body: JSON.stringify({}) });
      state.selected = null;
      refreshJobs();
      $('detail-logs').textContent = '';
    });
    $('job-cancel').addEventListener('click', async () => {
      if (!state.selected) return;
      await api(`/api/jobs/${state.selected}/cancel`, { method: 'POST' });
      refreshJobs();
      refreshDetail();
    });
    $('files-refresh').addEventListener('click', () => loadFiles(state.filesPath));
    $('files-up').addEventListener('click', () => loadFiles(state.filesPath.split('/').filter(Boolean).slice(0, -1).join('/')));
    setInterval(() => { if (state.user) { refreshJobs(); refreshDetail(); } }, 2500);
  }

  bind();
  checkAuth();
})();
