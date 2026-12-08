# Вайб ВПН

**Категория:** Reverse · **Сложность:** Easy · **Флаг:** `RCPISS{v1b3_c0d3d_vpn_c3rt}`

## Задание

Файл — Linux-клиент `vibevpn` вымышленного VPN-сервиса VibeGuard.
Подписка — X.509-сертификат, зашитый прямо в бинарь. Есть free-тир и
премиум-профиль, который клиент «потерял». Нужно достать флаг из премиума.

## Решение

Запускаем клиент:

```bash
chmod +x vibevpn
./vibevpn status
```

Он показывает free-тир и decoy:

```text
Subscription: FREE
Server: free.vibeguard.local:51820
Free tier bonus: RCPISS{fr33_t13r_n0t_th3_fl4g}
```

В «флаге» прямо написано `n0t_th3_fl4g` — это не настоящий флаг. Настоящий профиль
лежит в премиум-сертификате. Клиент умеет его восстанавливать:

```bash
./vibevpn recover
./vibevpn cert > premium.pem
openssl x509 -in premium.pem -noout -subject -serial
```

```text
subject=CN=premium.vibeguard.local, O=VibeGuard VPN, OU=Subscriptions
serial=2002
```

В сертификате есть нестандартный extension `1.3.6.1.4.1.99999.1.1`.
Внутри — `VIBE`, версия, 16-байтный IV и AES-256-CBC ciphertext.
Ключ считается как:

```text
SHA256("2002|premium.vibeguard.local|ship-it-friday")
```

Соль `ship-it-friday` лежит в бинаре и находится через `strings`.
Расшифровываем AES-256-CBC (PKCS#7), парсим JSON — там флаг.

**Флаг:** `RCPISS{v1b3_c0d3d_vpn_c3rt}`
