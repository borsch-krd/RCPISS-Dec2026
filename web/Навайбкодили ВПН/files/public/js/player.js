'use strict';

/* Плавающий виниловый плеер (правый нижний угол).
   Самодостаточный виджет: подключается на всех авторизованных страницах. */

(function () {
  const tracks = [
    { title: 'Я навайбкодил ВПН',            artist: 'Мрак',       src: '/static/audio/track1.ogg', cover: '/static/img/cover1.jpg', dur: 52.773 },
    { title: 'LIPSTICK (вайбкодер remix)',   artist: 'raveisdead', src: '/static/audio/track2.ogg', cover: '/static/img/cover2.jpg', dur: 120.142 },
    { title: '8 миля (вайбкодер remix)',     artist: 'raveisdead', src: '/static/audio/track3.ogg', cover: '/static/img/cover3.jpg', dur: 115.294 },
    { title: 'Династия (Вайбкод remix)',     artist: 'deadbah',    src: '/static/audio/track4.ogg', cover: '/static/img/cover4.jpg', dur: 149.885 },
    { title: 'Общество мертвых вайбкодеров', artist: 'мой мрак',   src: '/static/audio/track5.ogg', cover: '/static/img/cover5.jpg', dur: 127.014 },
    { title: 'зачем тебе вайбкод 2.0',       artist: 'wanted',     src: '/static/audio/track6.ogg', cover: '/static/img/cover6.png', dur: 90.343 },
    { title: 'ЛИМИТЫ (prod. g3rtz)',         artist: 'raveisdead', src: '/static/audio/track7.ogg', cover: '/static/img/cover7.jpg', dur: 91.006 },
    { title: 'франсе клод (полная версия)',  artist: 'мой мрак',   src: '/static/audio/track8.ogg', cover: '/static/img/cover8.jpg', dur: 114.465 },
  ];

  function fmtTime(s) {
    if (!isFinite(s) || s <= 0) return '0:00';
    const m = Math.floor(s / 60);
    const sec = Math.floor(s % 60).toString().padStart(2, '0');
    return m + ':' + sec;
  }

  function initPlayer() {
    const audio = document.getElementById('audio');
    const cover = document.getElementById('cover');
    const titleEl = document.getElementById('npTitle');
    const artistEl = document.getElementById('npArtist');
    const fill = document.getElementById('npFill');
    const playBtn = document.getElementById('play');
    const prevBtn = document.getElementById('prev');
    const nextBtn = document.getElementById('next');
    const toggleBtn = document.getElementById('toggle');
    const playlist = document.getElementById('playlist');
    const plList = document.getElementById('plList');
    const plCount = document.getElementById('plCount');
    const nowplaying = document.getElementById('nowplaying');
    const plClose = document.getElementById('plClose');
    if (!audio || !cover || !plList) return;

    let idx = 0;

    tracks.forEach((t, i) => {
      const el = document.createElement('button');
      el.className = 'pl-track';
      el.dataset.i = i;
      el.innerHTML =
        '<img class="pl-thumb" src="' + t.cover + '" alt="">' +
        '<div class="pl-ti"><div class="pl-tt"></div><div class="pl-ta"></div></div>' +
        '<div class="pl-td">' + fmtTime(t.dur) + '</div>';
      el.querySelector('.pl-tt').textContent = t.title;
      el.querySelector('.pl-ta').textContent = t.artist;
      el.addEventListener('click', () => select(i, true));
      plList.appendChild(el);
    });
    if (plCount) plCount.textContent = tracks.length;

    function setActive(i) {
      Array.from(plList.children).forEach((el, k) => el.classList.toggle('active', k === i));
    }

    function select(i, autoplay) {
      idx = (i + tracks.length) % tracks.length;
      const t = tracks[idx];
      cover.src = t.cover;
      titleEl.textContent = t.title;
      artistEl.textContent = t.artist;
      audio.src = t.src;
      fill.style.width = '0%';
      setActive(idx);
      if (autoplay) play();
    }

    function play() {
      audio.play().then(() => {
        nowplaying.classList.add('playing');
        playBtn.textContent = '❚❚';
      }).catch(() => {});
    }
    function pause() {
      audio.pause();
      nowplaying.classList.remove('playing');
      playBtn.textContent = '▶';
    }

    playBtn.addEventListener('click', () => (audio.paused ? play() : pause()));
    prevBtn.addEventListener('click', () => select(idx - 1, true));
    nextBtn.addEventListener('click', () => select(idx + 1, true));
    toggleBtn.addEventListener('click', () => playlist.classList.toggle('open'));
    if (plClose) plClose.addEventListener('click', () => playlist.classList.remove('open'));

    audio.addEventListener('timeupdate', () => {
      if (isFinite(audio.duration) && audio.duration > 0) {
        fill.style.width = (audio.currentTime / audio.duration) * 100 + '%';
      }
    });
    audio.addEventListener('ended', () => select(idx + 1, true));

    // Перемотка по полоске прогресса: клик или перетаскивание.
    const progressBar = nowplaying.querySelector('.np-progress');
    if (progressBar) {
      let seeking = false;
      const seekTo = (clientX) => {
        const rect = progressBar.getBoundingClientRect();
        if (!rect.width) return;
        const frac = Math.min(Math.max((clientX - rect.left) / rect.width, 0), 1);
        if (isFinite(audio.duration) && audio.duration > 0) {
          audio.currentTime = frac * audio.duration;
          fill.style.width = frac * 100 + '%';
        }
      };
      progressBar.addEventListener('pointerdown', (e) => {
        seeking = true;
        try { progressBar.setPointerCapture(e.pointerId); } catch (_) {}
        seekTo(e.clientX);
        e.preventDefault();
      });
      progressBar.addEventListener('pointermove', (e) => {
        if (seeking) seekTo(e.clientX);
      });
      const endSeek = () => { seeking = false; };
      progressBar.addEventListener('pointerup', endSeek);
      progressBar.addEventListener('pointercancel', endSeek);
      window.addEventListener('pointerup', endSeek);
    }

    select(0, false);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initPlayer);
  } else {
    initPlayer();
  }
})();
