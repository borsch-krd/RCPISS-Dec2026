function updateProfile() {
  const form = document.getElementById('profileForm');
  const data = Object.fromEntries(new FormData(form));
  fetch('/api/settings/profile', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data)
  })
  .then(r => r.json())
  .then(res => {
    const msg = document.getElementById('profileMsg');
    msg.style.display = 'block';
    if (res.success) {
      msg.innerHTML = '<div class="alert alert-success py-2">Профиль обновлён.</div>';
    } else {
      msg.innerHTML = '<div class="alert alert-danger py-2">' + (res.error || 'Не удалось обновить') + '</div>';
    }
  })
  .catch(() => alert('Ошибка сети'));
}

function regenerateKey() {
  if (!confirm('Перегенерировать API-ключ? Старый ключ сразу перестанет работать.')) return;
  fetch('/api/settings/regenerate-key', { method: 'POST' })
    .then(r => r.json())
    .then(res => {
      if (res.success) {
        document.getElementById('settingsApiKey').value = res.api_key;
        const msg = document.getElementById('keyMsg');
        msg.style.display = 'block';
        msg.innerHTML = '<div class="alert alert-success py-2">API-ключ перегенерирован.</div>';
      }
    })
    .catch(() => alert('Ошибка сети'));
}
