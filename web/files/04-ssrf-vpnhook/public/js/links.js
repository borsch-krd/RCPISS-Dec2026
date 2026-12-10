function addLink() {
  const form = document.getElementById('addLinkForm');
  const data = Object.fromEntries(new FormData(form));
  fetch('/api/links', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data)
  })
  .then(r => r.json())
  .then(res => {
    if (res.success) {
      document.getElementById('newLinkResult').style.display = 'block';
      document.getElementById('newTrackingUrl').value = res.tracking_url;
      document.getElementById('createLinkBtn').disabled = true;
      setTimeout(() => (window.pjaxReload ? window.pjaxReload() : location.reload()), 2000);
    } else {
      alert(res.error || 'Не удалось создать ссылку');
    }
  })
  .catch(() => alert('Ошибка сети'));
}

function deleteLink(id) {
  if (!confirm('Удалить эту отслеживаемую ссылку?')) return;
  fetch('/api/links/' + id, { method: 'DELETE' })
    .then(r => r.json())
    .then(() => (window.pjaxReload ? window.pjaxReload() : location.reload()))
    .catch(() => alert('Ошибка удаления ссылки'));
}

function copyToClipboard(text) {
  navigator.clipboard.writeText(text).then(() => {
    // Brief visual feedback could be added here
  }).catch(() => {
    const el = document.createElement('textarea');
    el.value = text;
    document.body.appendChild(el);
    el.select();
    document.execCommand('copy');
    document.body.removeChild(el);
  });
}
