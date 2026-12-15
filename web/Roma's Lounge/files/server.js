const express = require('express');
const jwt = require('jsonwebtoken');
const path = require('path');

const app = express();
app.use(express.json());
// Обычный form-post (если JS отключён или форму отправили без fetch)
app.use(express.urlencoded({ extended: true }));
app.use(express.static(path.join(__dirname, 'public')));

const FLAG = process.env.FLAG || 'RCPISS{jwt_f0rg3d_4dm1n}';
const SECRET = 'roma'; // секрет обычных HS256-пропусков; для alg:none не нужен

function decodeB64url(value) {
  const normalized = value.replace(/-/g, '+').replace(/_/g, '/');
  const padded = normalized + '='.repeat((4 - normalized.length % 4) % 4);
  return Buffer.from(padded, 'base64').toString('utf8');
}

app.post('/login', (req, res) => {
  res.set('Cache-Control', 'no-store');
  const { username } = req.body;
  if (!username) return res.status(400).json({ error: 'Нужно имя' });

  // role из тела намеренно игнорируется: клиент может прислать "admin",
  // но швейцар всегда подписывает guest. Роль определяется payload токена.
  // Всем всегда выдаём гостевой пропуск (даже если ввели Roma)
  const token = jwt.sign({ user: username, role: 'guest' }, SECRET, { algorithm: 'HS256' });
  res.json({ token });
});

app.get('/admin', (req, res) => {
  res.set('Cache-Control', 'no-store');
  const auth = req.headers.authorization || '';
  // Строго требуем схему Bearer: "Authorization: Bearer <полный JWT>"
  const match = auth.match(/^Bearer\s+(.+)$/i);
  if (!match) {
    return res.status(401).json({ error: 'Нужен заголовок Authorization: Bearer <токен>' });
  }
  const token = match[1].trim();

  try {
    const parts = token.split('.');
    if (parts.length !== 3) throw new Error('bad token structure');
    const header = JSON.parse(decodeB64url(parts[0]));

    let payload;
    if (String(header.alg).toLowerCase() === 'none') {
      // УЯЗВИМОСТЬ: для alg:none подпись не проверяется.
      // Достаточно base64url(header) + "." + base64url(payload) + "."
      payload = JSON.parse(decodeB64url(parts[1]));
    } else {
      payload = jwt.verify(token, SECRET, { algorithms: ['HS256'] });
    }

    if (payload.role === 'admin') {
      return res.json({ message: `Привет, ${payload.user}!`, flag: FLAG });
    }
    return res.status(403).json({ error: 'Только для админа (VIP-зона)' });
  } catch (e) {
    return res.status(401).json({ error: 'Токен невалиден' });
  }
});

app.get('/', (req, res) => res.sendFile(path.join(__dirname, 'public', 'index.html')));

app.listen(3000, () => console.log('[+] Roma\'s Lounge on :3000'));
