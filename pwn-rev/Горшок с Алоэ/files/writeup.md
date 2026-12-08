# Горшок с Алоэ

**Категория:** Reverse / Signals · **Сложность:** Easy · **Флаг:** `RCPISS{pr0s70_b0l5h0e_4l03}`

## Задание

В handout'е — аудиозапись `gorshok.wav` с телеметрией старого горшка.
Нужно восстановить сообщение.

## Решение

Флаг не лежит в WAV текстом: `strings` показывает только аудио, RIFF INFO
метаданных нет. Сигнал — Bell 202 AFSK: 1200 бод, 8N1, mark 1200 Гц,
space 2200 Гц.

Декодируем любым Bell 202-декодером:

```text
ALOE-1 TELEMETRY LINK
SOIL=41 TEMP=23.1 LUX=730
SOIL=39 TEMP=23.2 LUX=742
SOIL=44 TEMP=22.9 LUX=701
SOIL=46 TEMP=23.0 LUX=688
SVC KEY RCPISS{pr0s70_b0l5h0e_4l03}
```

Последняя строка — флаг.

**Флаг:** `RCPISS{pr0s70_b0l5h0e_4l03}`
