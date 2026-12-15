function addWebhook() {
  const form = document.getElementById('addWebhookForm');
  const data = Object.fromEntries(new FormData(form));
  fetch('/api/webhooks', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data)
  })
  .then(r => r.json())
  .then(res => {
    if (res.success) (window.pjaxReload ? window.pjaxReload() : location.reload());
    else alert(res.error || 'Не удалось добавить эндпоинт');
  })
  .catch(() => alert('Ошибка сети'));
}

function testWebhook(url) {
  if (!url) return alert('Введите URL');
  const panel = document.getElementById('testResultPanel');
  const content = document.getElementById('testResultContent');
  panel.style.display = 'block';
  content.textContent = 'Проверяем доступность...';

  fetch('/api/webhooks/test', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ url })
  })
  .then(r => r.json())
  .then(res => {
    content.textContent = JSON.stringify(res, null, 2);
    panel.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  })
  .catch(err => {
    content.textContent = 'Error: ' + err.message;
  });
}

function toggleWebhook(id) {
  fetch('/api/webhooks/' + id + '/toggle', { method: 'PUT' })
    .then(r => r.json())
    .then(() => (window.pjaxReload ? window.pjaxReload() : location.reload()))
    .catch(() => alert('Ошибка переключения эндпоинта'));
}

function deleteWebhook(id) {
  if (!confirm('Удалить этот эндпоинт?')) return;
  fetch('/api/webhooks/' + id, { method: 'DELETE' })
    .then(r => r.json())
    .then(() => (window.pjaxReload ? window.pjaxReload() : location.reload()))
    .catch(() => alert('Ошибка удаления эндпоинта'));
}
