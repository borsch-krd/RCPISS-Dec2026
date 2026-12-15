const express = require('express');
const mongoose = require('mongoose');
const path = require('path');

const app = express();
app.use(express.json());
// Обычный form-post (если JS отключён или форму отправили без fetch).
// extended:true нужен, чтобы Burp мог прислать и username[$ne]=x.
app.use(express.urlencoded({ extended: true }));

// Страницу не кэшируем: иначе в браузере остаётся старая версия формы,
// и submit уходит нативной формой вместо JSON через fetch.
app.get('/', (req, res) => {
  res.set('Cache-Control', 'no-store');
  res.sendFile(path.join(__dirname, 'public', 'index.html'), {
    etag: false,
    lastModified: false
  });
});
app.use(express.static(path.join(__dirname, 'public')));

const FLAG = process.env.FLAG || 'RCPISS{n0sq1_1nj3ct10n_3asy}';
const MONGO_URI = process.env.MONGO_URI || 'mongodb://mongo:27017/cinema';

const userSchema = new mongoose.Schema({
  username: String,
  password: String,
  role: String,
  flag: String
});
const User = mongoose.model('User', userSchema);

async function seed() {
  const count = await User.countDocuments();
  if (count === 0) {
    // Админ добавляется ПЕРВЫМ — именно его вернёт findOne при $ne:null
    await User.create({ username: 'Roma', password: 'sup3r_s3cr3t_p4ss', role: 'admin', flag: FLAG });
    await User.create({ username: 'User', password: 'guest', role: 'guest' });
    console.log('[+] Seeded users');
  }
}

app.post('/login', async (req, res) => {
  try {
    const { username, password } = req.body || {};

    // Ошибки входа отдаём со статусом 200: иначе Burp в Site map
    // скрывает их фильтром «hiding 4xx responses».
    if (username === '' || password === '') {
      return res.json({ ok: false, error: 'Введите логин и пароль' });
    }

    // УЯЗВИМОСТЬ: пользовательский ввод кладётся прямо в фильтр MongoDB
    // => операторная инъекция: {"username": {"$ne": null}, "password": {"$ne": null}}
    const user = await User.findOne({ username, password });

    if (!user) return res.json({ ok: false, error: 'Неверный логин или пароль' });

    if (user.role === 'admin') {
      return res.json({ ok: true, message: `Добро пожаловать, ${user.username}!`, flag: user.flag });
    }
    return res.json({ ok: true, message: `Добро пожаловать, ${user.username}! (гость — флага нет)` });
  } catch (e) {
    return res.status(400).json({ ok: false, error: 'Bad request' });
  }
});

async function connectWithRetry() {
  for (let i = 1; i <= 30; i++) {
    try {
      await mongoose.connect(MONGO_URI);
      return;
    } catch (e) {
      console.log(`[!] MongoDB недоступна (попытка ${i}/30), жду 2с...`);
      await new Promise((r) => setTimeout(r, 2000));
    }
  }
  throw new Error('Не удалось подключиться к MongoDB');
}

(async () => {
  await connectWithRetry();
  await seed();
  app.listen(3000, () => console.log('[+] Cinema is running on :3000'));
})();
