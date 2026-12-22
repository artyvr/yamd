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
    $('notice-icon').querySelector('use').setAttribute('href', `#i-${error ? 'alert' : 'check'}`);
    $('notice-text').textContent = msg;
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

  /* ---------- единые всплывающие подсказки ---------- */
  let tipTarget = null;

  function showTip(el) {
    const text = el.dataset.tip;
    if (!text) return;
    tipTarget = el;
    const tip = $('tooltip');
    tip.textContent = text;
    tip.hidden = false;
    const r = el.getBoundingClientRect();
    const t = tip.getBoundingClientRect();
    const gap = 8;
    const left = Math.max(6, Math.min(r.left + r.width / 2 - t.width / 2, innerWidth - t.width - 6));
    const above = r.top - t.height - gap;
    tip.style.left = `${left}px`;
    tip.style.top = `${above >= 6 ? above : r.bottom + gap}px`;
  }

  function hideTip() {
    $('tooltip').hidden = true;
    tipTarget = null;
  }

  /* ---------- собственные выпадающие списки ---------- */
  function closeSelects(except = null) {
    document.querySelectorAll('[data-select].is-open').forEach(root => {
      if (root === except) return;
      root.querySelector('.select-menu').hidden = true;
      root.setAttribute('aria-expanded', 'false');
      root.classList.remove('is-open');
    });
  }

  function toggleSelect(root, force) {
    if (root.disabled) return;
    const open = force ?? root.querySelector('.select-menu').hidden;
    closeSelects(root);
    const menu = root.querySelector('.select-menu');
    menu.hidden = !open;
    root.setAttribute('aria-expanded', String(open));
    root.classList.toggle('is-open', open);
    if (open) (menu.querySelector('.select-option.is-selected') || menu.querySelector('.select-option'))?.focus();
  }

  function chooseSelect(root, value, notifyChange = true) {
    if (root.disabled) return;
    const options = [...root.querySelectorAll('.select-option')];
    const option = options.find(o => o.dataset.value === String(value));
    if (!option) return;
    root.dataset.value = option.dataset.value;
    root.querySelector('.select-value').textContent = option.textContent.trim();
    options.forEach(o => {
      const active = o === option;
      o.classList.toggle('is-selected', active);
      o.setAttribute('aria-selected', String(active));
    });
    closeSelects();
    if (notifyChange) {
      root.focus();
      root.dispatchEvent(new Event('change', { bubbles: true }));
    }
  }

  function handleSelectKey(root, e) {
    const menu = root.querySelector('.select-menu');
    const options = [...menu.querySelectorAll('.select-option')];
    const current = options.findIndex(o => o.dataset.value === root.dataset.value);
    const open = !menu.hidden;

    if (e.key === 'Escape' && open) {
      e.preventDefault();
      e.stopPropagation();
      closeSelects();
      root.focus();
      return;
    }
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      if (!open) return toggleSelect(root, true);
      const active = options.indexOf(document.activeElement);
      const step = e.key === 'ArrowDown' ? 1 : -1;
      const next = active < 0 ? (current >= 0 ? current : 0) : (active + step + options.length) % options.length;
      options[next].focus();
      return;
    }
    if (e.key === 'Home' || e.key === 'End') {
      if (!open) return;
      e.preventDefault();
      options[e.key === 'Home' ? 0 : options.length - 1].focus();
      return;
    }
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      if (!open) return toggleSelect(root, true);
      const active = document.activeElement;
      chooseSelect(root, active?.classList.contains('select-option') ? active.dataset.value : root.dataset.value);
      return;
    }
    if (e.key === 'Tab' && open) closeSelects();
  }

  function setupSelects() {
    document.querySelectorAll('[data-select]').forEach(root => {
      root.addEventListener('click', e => {
        if (root.disabled) return e.preventDefault();
        const option = e.target.closest('.select-option');
        if (option) return chooseSelect(root, option.dataset.value);
        // preventDefault blocks synthetic label clicks on nested option buttons
        e.preventDefault();
        toggleSelect(root);
      });
      root.addEventListener('keydown', e => handleSelectKey(root, e));
    });
    document.addEventListener('click', e => { if (!e.target.closest('[data-select]')) closeSelects(); });
  }

  function getVal(id) {
    const el = $(id);
    return el?.dataset.select !== undefined ? el.dataset.value : el.value;
  }

  function setVal(id, value) {
    const el = $(id);
    if (!el) return;
    if (el.dataset.select !== undefined) {
      const option = [...el.querySelectorAll('.select-option')].find(o => o.dataset.value === String(value));
      if (option) chooseSelect(el, option.dataset.value, false);
    } else {
      el.value = String(value);
    }
  }

  /* ---------- собственный диалог подтверждения ---------- */
  let confirmResolve = null;

  function askConfirm(message, title = 'Подтверждение') {
    return new Promise(resolve => {
      confirmResolve = resolve;
      $('confirm-title').textContent = title;
      $('confirm-message').textContent = message;
      $('confirm-modal').hidden = false;
      $('confirm-cancel').focus();
    });
  }

  function finishConfirm(answer) {
    $('confirm-modal').hidden = true;
    const resolve = confirmResolve;
    confirmResolve = null;
    if (resolve) resolve(answer);
  }

  /* ---------- приложение ---------- */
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

  function syncConvertMp3() {
    const enabled = $('convert_mp3').checked;
    const select = $('mp3_bitrate');
    select.disabled = !enabled;
    select.setAttribute('aria-disabled', String(!enabled));
    select.tabIndex = enabled ? 0 : -1;
    select.classList.toggle('is-disabled', !enabled);
    if (!enabled) closeSelects();
    const tip = enabled ? 'Битрейт MP3' : 'Без конвертации файл сохраняется в исходном формате';
    select.dataset.tip = tip;
    select.setAttribute('aria-label', tip);
    $('bitrate-label').textContent = enabled ? 'Битрейт MP3' : 'Без конвертации — исходный формат';
    $('filename-format').textContent = enabled
      ? 'Исполнитель - Название трека (Альбом).mp3'
      : 'Исполнитель - Название трека (Альбом).<исходное расширение>';
    if (!$('tooltip').hidden && tipTarget === select) showTip(select);
  }

  function finishBoot() {
    document.body.classList.remove('app-booting');
  }

  async function checkAuth() {
    try {
      showApp(await api('/api/auth/me'));
    } catch {
      $('auth-card').hidden = false;
      $('main-app').hidden = true;
    } finally {
      finishBoot();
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
      quality: Number(getVal('quality')),
      lyrics_format: getVal('lyrics_format'),
      cover_resolution: getVal('cover_resolution'),
      mp3_bitrate: Number(getVal('mp3_bitrate')),
      delay: Number($('delay').value),
      timeout: Number($('timeout').value),
      tries: Number($('tries').value),
      retry_delay: Number($('retry_delay').value),
      compatibility_level: Number(getVal('compatibility_level')),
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
        else setVal(key, value);
      });
      syncConvertMp3();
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
    const btn = $('token-show');
    btn.querySelector('use').setAttribute('href', `#i-${visible ? 'eye-off' : 'eye'}`);
    btn.dataset.tip = visible ? 'Скрыть токен' : 'Показать токен';
    btn.setAttribute('aria-label', btn.dataset.tip);
    if (!$('tooltip').hidden && tipTarget === btn) showTip(btn);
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
    const previousPath = state.filesPath;
    const segments = path.split('/').filter(Boolean);
    state.filesPath = segments.join('/');
    const renderCrumbs = current => {
      const parts = current.split('/').filter(Boolean);
      $('crumbs').innerHTML = `<a href="#" data-path="">${icon('folder')}корень</a>` + parts.map((part, i) =>
        ` / <a href="#" data-path="${escapeHtml(parts.slice(0, i + 1).join('/'))}">${escapeHtml(part)}</a>`
      ).join('');
      $('crumbs').querySelectorAll('a').forEach(a => a.addEventListener('click', e => { e.preventDefault(); loadFiles(a.dataset.path); }));
    };
    renderCrumbs(state.filesPath);
    $('file-list').innerHTML = '<div class="empty">Загрузка…</div>';
    try {
      const data = await api('/api/files?path=' + encodeURIComponent(state.filesPath));
      if (data.missing) {
        notify('Папка больше не существует', true);
        const parent = segments.slice(0, -1).join('/');
        state.filesPath = parent;
        return loadFiles(parent);
      }
      state.filesPath = typeof data.path === 'string' ? data.path : state.filesPath;
      renderCrumbs(state.filesPath);
      const items = Array.isArray(data.items) ? data.items : [];
      $('file-list').innerHTML = items.length ? items.map(f => {
        const safePath = escapeHtml(f.path || '');
        const safeName = escapeHtml(f.name || '');
        const downloadHref = '/api/files/download?path=' + encodeURIComponent(f.path || '');
        return `
        <div class="file-row" data-path="${safePath}">
          <div class="file-name">${f.is_dir
            ? `<button type="button" data-dir="${safePath}" data-tip="Открыть папку">${icon('folder')}${safeName}</button>`
            : `<span data-tip="${safeName}">${icon('music')}${safeName}</span>`}</div>
          <div class="file-size">${f.is_dir ? 'папка' : fmtSize(f.size)}</div>
          <div class="file-action">${f.is_dir
            ? ''
            : `<a href="${downloadHref}" data-download="${safePath}" data-name="${safeName}" download="${safeName}" data-tip="Скачать" aria-label="Скачать ${safeName}">${icon('download')}</a>`}</div>
        </div>`;
      }).join('') : '<div class="empty">Папка пуста</div>';
      $('file-list').querySelectorAll('[data-dir]').forEach(b => b.addEventListener('click', () => loadFiles(b.dataset.dir)));
      $('file-list').querySelectorAll('[data-download]').forEach(link => link.addEventListener('click', onDownloadClick));
    } catch (err) {
      state.filesPath = previousPath;
      renderCrumbs(previousPath);
      notify(err.message, true);
    }
  }

  async function onDownloadClick(e) {
    e.preventDefault();
    const link = e.currentTarget;
    if (link.dataset.busy) return;
    const href = link.getAttribute('href');
    const name = link.dataset.name || 'file';
    link.dataset.busy = '1';
    link.setAttribute('aria-busy', 'true');
    try {
      const res = await fetch(href, { method: 'HEAD', credentials: 'same-origin' });
      if (!res.ok) {
        let message = 'Файл не найден или был удалён';
        try {
          const err = await api(href);
          if (err?.detail) message = err.detail;
        } catch (apiErr) {
          if (apiErr instanceof Error && apiErr.message) message = apiErr.message;
        }
        notify(message, true);
        await loadFiles(state.filesPath);
        return;
      }
      const temp = document.createElement('a');
      temp.href = href;
      temp.download = name;
      temp.rel = 'noopener';
      document.body.append(temp);
      temp.click();
      temp.remove();
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Не удалось скачать файл', true);
      await loadFiles(state.filesPath);
    } finally {
      delete link.dataset.busy;
      link.removeAttribute('aria-busy');
    }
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
    setupSelects();
    syncConvertMp3();
    hideTip();

    document.addEventListener('pointerover', e => {
      const el = e.target.closest?.('[data-tip]');
      if (el && el !== tipTarget) showTip(el);
    });
    document.addEventListener('pointerout', e => {
      const el = e.target.closest?.('[data-tip]');
      if (el && !el.contains(e.relatedTarget)) hideTip();
    });
    document.addEventListener('focusin', e => {
      const el = e.target.closest?.('[data-tip]');
      if (el) showTip(el);
    });
    document.addEventListener('focusout', hideTip);
    window.addEventListener('scroll', hideTip, true);
    window.addEventListener('resize', hideTip);
    document.addEventListener('keydown', e => {
      if (e.key !== 'Escape') return;
      if (!$('confirm-modal').hidden) finishConfirm(false);
      else if (!$('users-modal').hidden) closeUsers();
    });

    $('theme-toggle').addEventListener('click', () => {
      state.theme = state.theme === 'dark' ? 'light' : 'dark';
      localStorage.setItem('ymd_theme', state.theme);
      applyTheme();
    });
    $('auth-form').addEventListener('submit', authSubmit);
    $('logout-btn').addEventListener('click', async () => { await api('/api/auth/logout', { method: 'POST' }); location.reload(); });
    $('users-btn').addEventListener('click', openUsers);
    document.querySelectorAll('[data-close-modal]').forEach(el => el.addEventListener('click', closeUsers));
    document.querySelectorAll('[data-close-confirm]').forEach(el => el.addEventListener('click', () => finishConfirm(false)));
    $('confirm-cancel').addEventListener('click', () => finishConfirm(false));
    $('confirm-ok').addEventListener('click', () => finishConfirm(true));
    $('create-user-form').addEventListener('submit', createUser);
    $('token-save').addEventListener('click', saveToken);
    $('token-delete').addEventListener('click', deleteToken);
    $('token-show').addEventListener('click', toggleTokenVisibility);
    $('download-form').addEventListener('submit', submitDownload);
    ['quality','lyrics_format','cover_resolution','mp3_bitrate','subdir','delay','timeout','tries','retry_delay','compatibility_level','skip_existing','embed_cover','only_music','stick_to_artist','unsafe_path','flat_folder'].forEach(id => $(id).addEventListener('change', saveSettings));
    $('convert_mp3').addEventListener('change', () => { syncConvertMp3(); saveSettings(); });
    $('urls-file').addEventListener('change', async e => {
      const file = e.target.files[0];
      if (!file) return;
      const text = await file.text();
      $('urls_text').value = ($('urls_text').value ? $('urls_text').value + '\n' : '') + text.trim();
      e.target.value = '';
    });
    $('jobs-refresh').addEventListener('click', () => { refreshJobs(); refreshDetail(); });
    $('jobs-clear').addEventListener('click', async () => {
      if (!await askConfirm('Очистить завершённые, отменённые и ошибочные задачи?')) return;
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
