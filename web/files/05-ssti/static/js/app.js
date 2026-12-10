'use strict';

(function () {
  const message = document.getElementById('message');
  const counter = document.getElementById('counter');
  if (!message || !counter) return;

  function updateCounter() {
    counter.textContent = message.value.length;
  }

  message.addEventListener('input', updateCounter);
  updateCounter();
})();
