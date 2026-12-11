(() => {
  const wheel = document.getElementById('wheel');
  if (!wheel) {
    return;
  }

  const labels = document.getElementById('wheelLabels');
  const spinBtn = document.getElementById('spinBtn');
  const betSelect = document.getElementById('bet');
  const result = document.getElementById('result');
  const historyBody = document.getElementById('historyBody');
  const spinCount = document.getElementById('spinCount');
  const streakValue = document.getElementById('streakValue');
  const tokenPanel = document.getElementById('tokenPanel');
  const tokenValue = document.getElementById('tokenValue');
  const copyToken = document.getElementById('copyToken');

  let currentRotation = 0;
  let spinning = false;

  function updateStreak(value) {
    streakValue.textContent = String(value);
  }

  [0, 1, 2, 3, 4, 5, 6, 7].forEach((sector) => {
    const label = document.createElement('span');
    label.className = 'wheel-label' + (sector === 7 ? ' jackpot' : '');
    label.textContent = String(sector);
    const angle = sector * 45;
    label.style.transform =
      `translate(-50%, -50%) rotate(${angle}deg) ` +
      `translateY(calc(var(--wheel-size) * -0.36)) rotate(${-angle}deg)`;
    labels.appendChild(label);
  });

  function showToken(token) {
    tokenValue.textContent = token;
    tokenPanel.classList.remove('hidden');
  }

  function renderHistory(spins, streak, required) {
    spinCount.textContent = String(spins.length);
    updateStreak(streak || 0);
    if (!spins.length) {
      historyBody.innerHTML =
        '<tr><td colspan="5" class="empty">Пока пусто</td></tr>';
      return;
    }

    historyBody.innerHTML = spins
      .slice()
      .reverse()
      .map((spin, index) => {
        const number = spins.length - index;
        const outcome = spin.win
          ? '<span class="win">Джекпот</span>'
          : '<span class="muted">—</span>';
        return (
          `<tr><td>${number}</td><td>${spin.bet}</td>` +
          `<td>${spin.sector}</td><td>${spin.streak}/${required}</td>` +
          `<td>${outcome}</td></tr>`
        );
      })
      .join('');

    const withToken = spins.filter((spin) => spin.token);
    if (withToken.length) {
      showToken(withToken[withToken.length - 1].token);
    }
  }

  async function loadHistory() {
    try {
      const response = await fetch('/api/history');
      const data = await response.json();
      if (data.ok) {
        renderHistory(data.spins || [], data.streak, data.required || 10);
      }
    } catch (error) {
      /* История не критична для игры. */
    }
  }

  function spinTo(sector) {
    const desired = ((-sector * 45) % 360 + 360) % 360;
    const current = ((currentRotation % 360) + 360) % 360;
    const delta = (desired - current + 360) % 360;
    currentRotation += 360 * 5 + delta;
    wheel.style.transform = `rotate(${currentRotation}deg)`;
  }

  spinBtn.addEventListener('click', async () => {
    if (spinning) {
      return;
    }

    spinning = true;
    spinBtn.disabled = true;
    spinBtn.textContent = 'Крутится...';
    result.textContent = 'Колесо крутится...';

    const bet = Number(betSelect.value);

    try {
      const response = await fetch('/api/spin', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ bet }),
      });
      const data = await response.json();

      if (!data.ok) {
        result.textContent = data.error || 'Не удалось сделать ставку.';
        spinning = false;
        spinBtn.disabled = false;
        spinBtn.textContent = 'Крутить';
        return;
      }

      spinTo(data.sector);

      setTimeout(async () => {
        updateStreak(data.token ? 0 : data.streak);
        if (data.token) {
          result.innerHTML =
            `<strong>Джекпот!</strong> Серия ${data.required}/${data.required}. Токен готов.`;
          showToken(data.token);
        } else if (data.win) {
          result.innerHTML =
            `<strong>Сектор 7!</strong> Серия ${data.streak}/${data.required}.`;
        } else {
          result.textContent = `Выпало: ${data.sector}. Серия сброшена.`;
        }

        await loadHistory();
        spinning = false;
        spinBtn.disabled = false;
        spinBtn.textContent = 'Крутить';
      }, 4200);
    } catch (error) {
      result.textContent = 'Сеть недоступна. Попробуйте ещё раз.';
      spinning = false;
      spinBtn.disabled = false;
      spinBtn.textContent = 'Крутить';
    }
  });

  copyToken.addEventListener('click', async () => {
    const text = tokenValue.textContent;
    try {
      await navigator.clipboard.writeText(text);
      copyToken.textContent = 'Скопировано';
      setTimeout(() => {
        copyToken.textContent = 'Копировать';
      }, 1500);
    } catch (error) {
      const range = document.createRange();
      range.selectNodeContents(tokenValue);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
    }
  });

  loadHistory();
})();
