function addTemplate() {
  const form = document.getElementById('addTemplateForm');
  const data = Object.fromEntries(new FormData(form));
  fetch('/api/templates', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data)
  })
  .then(r => r.json())
  .then(res => {
    if (res.success) (window.pjaxReload ? window.pjaxReload() : location.reload());
    else alert(res.error || 'Не удалось создать шаблон');
  })
  .catch(() => alert('Ошибка сети'));
}

function deleteTemplate(id) {
  if (!confirm('Удалить этот шаблон?')) return;
  fetch('/api/templates/' + id, { method: 'DELETE' })
    .then(r => r.json())
    .then(() => (window.pjaxReload ? window.pjaxReload() : location.reload()))
    .catch(() => alert('Ошибка удаления шаблона'));
}
