#!/usr/bin/env python3
"""Build a static Crossed Carriers capture."""
import argparse
import binascii
import csv
import hashlib
import json
from pathlib import Path
import random
import re
import secrets
import zipfile

REGISTERS = ((23, (0, 18)), (17, (0, 14)), (19, (0, 1, 2, 5)))
PUBLIC = Path(__file__).resolve().parent / "participants"
PROTOCOL = """CROSSED CARRIERS
Сервисный паспорт регистратора КР-3, приложение к выгрузке

ЖУРНАЛ

Поля capture.csv:
  bank    Банк записи 0 или 1.
  kind    CAL — калибровочный кадр, MSG — страница сообщения.
  spool   Кассета C7 либо F2. Для общей калибровки CAL стоит «-».
  seq     Номер кадра. Нумерация страниц своя на каждой кассете.
  start   Местный такт младшего бита первого байта кадра.
  offset  Смещение фрагмента внутри кадра в байтах от нуля.
  data    Байты фрагмента в hex.

Строки могут идти вперемешку. Один байт может попасть в несколько
фрагментов. Пропуски есть только в CAL. Биты байта идут от младшего
к старшему. Местный такт бита b байта j равен start + 8*j + b.

Дефект первого банка: не более трёх кадров CAL могли записаться
с серией ошибок в соседних байтах. Номера кадров и начало сбоя
в журнале отсутствуют. Все MSG и кадры CAL второго банка исправны.

Банк 0 отсчитывает такты с включения передатчика. Счётчик банка 1
обнулили позже. Его такту 0 соответствует неизвестный такт D банка 0,
где 0 <= D < 100 000 000 000. Частота тактов совпадает. Состояния передатчика
при переключении банка не сбрасывались.

ПЕРЕДАТЧИК

Регистры:
  S   23 бита, отводы 0 и 18
  A   17 бит,  отводы 0 и 14
  B   19 бит,  отводы 0, 1, 2 и 5

После включения состояния регистров ненулевые. На каждом такте
сначала читается бит 0 всех регистров, затем все три регистра
сдвигаются вправо. Новый старший бит — XOR отводов из состояния
до сдвига. Сдвиги идут и вне кадров.

В штатном режиме коммутатор управляется фильтром регистра S. Если r_i
обозначает бит i текущего состояния S (от младшего), уровень управления
равен r_0 XOR (r_1 AND r_2) XOR (r_5 AND r_9). При единице на выход идёт
бит A, при нуле — бит B. Для CAL в банке 1 фильтр отключён и на выход
подаётся XOR битов A и B. В обоих режимах передатчик складывает бит
выхода с битом кадра по XOR.

КАДРЫ ДО ШИФРОВАНИЯ

CAL (12 байтов): AA 55, два байта seq в little-endian, шесть байтов
с индексацией j=0..5 по формуле (0x53 + 29*seq + 17*j*j) mod 256,
два байта CRC16 в little-endian. CRC16 по предыдущим десяти байтам:
полином 0x1021, начальное значение 0xFFFF, без отражения и финального
XOR. Значение для ASCII "123456789" равно 0x29B1.

MSG: данные страницы и четыре контрольных байта BLAKE2s от данных
с параметром digest_size=4. Размер MSG определяется по последнему
фрагменту. В странице seq лежат байты текста с номерами seq, seq+4,
seq+8 и так далее. Страниц четыре, номера байтов текста идут с нуля.

ВЫПИСКА ИЗ ЖУРНАЛА ПРИЁМКИ

В выгрузке остались обе кассеты. Одну записали в предыдущем прогоне
при совпавших фазах линий A и B. Поэтому калибровка второго банка
сама по себе не датирует кассету. Контрольные байты страниц проверяют
целостность, и у обеих кассет они штатные.

Файл phase.json снят с выхода фильтра S во время нужного прогона.
Считыватель записал 12 отдельных отсчётов. Символ с номером i в строке
filter_bits соответствует такту local_ticks[i] второго банка. Отсчёт
сделан до сдвига, как и для гаммы. Состояние регистра не снималось.
Сопоставьте эту пробу с фазой кассеты.
"""
REHEARSAL = "RCPISS{CARRIERS_SHARE_A_CLOCK_4D7B3A}"
CAL_FRAMES = 40


def append_crc(body):
    return body + binascii.crc_hqx(body, 0xFFFF).to_bytes(2, "little")


def calibration(sequence):
    samples = bytes((0x53 + 29 * sequence + 17 * index**2) % 256 for index in range(6))
    return append_crc(bytes.fromhex("aa55") + sequence.to_bytes(2, "little") + samples)


def step(state, width, taps):
    feedback = sum((state >> tap) & 1 for tap in taps) & 1
    return (state >> 1) | (feedback << (width - 1))


def apply(columns, state):
    result = 0
    for bit, column in enumerate(columns):
        if (state >> bit) & 1:
            result ^= column
    return result


def advance(state, width, taps, ticks):
    columns = [step(1 << bit, width, taps) for bit in range(width)]
    while ticks:
        if ticks & 1:
            state = apply(columns, state)
        columns = [apply(columns, column) for column in columns]
        ticks >>= 1
    return state


def control(register):
    return (register ^ ((register >> 1) & (register >> 2))
            ^ ((register >> 5) & (register >> 9))) & 1


class Carrier:
    def __init__(self, states):
        self.states = states[:]
        self.tick = 0

    def next_bit(self, loopback=False):
        register, left, right = self.states
        selector = control(register)
        for index, (width, taps) in enumerate(REGISTERS):
            self.states[index] = step(self.states[index], width, taps)
        self.tick += 1
        if loopback:
            return (left ^ right) & 1
        return (left if selector else right) & 1

    def encrypt(self, body, loopback):
        return bytes(byte ^ sum(self.next_bit(loopback) << bit for bit in range(8)) for byte in body)


def fragments(ciphertext, rng, erase):
    offsets = []
    position = 0
    while position < len(ciphertext):
        end = min(position + rng.randint(2, 5), len(ciphertext))
        offsets.append((position, end))
        position = end
    if erase:
        # Keep the byte positions of later fragments after a recorder dropout.
        position = rng.randrange(1, len(ciphertext) - 1)
        offsets = [
            interval
            for start, end in offsets
            for interval in (
                (start, min(end, position)),
                (max(start, position + 1), end),
            )
            if interval[0] < interval[1]
        ]
    else:
        # A second recorder head occasionally registers the same two bytes.
        position = rng.randrange(len(ciphertext) - 1)
        offsets.append((position, position + 2))
    return [(start, ciphertext[start:end].hex()) for start, end in offsets]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--flag")
    parser.add_argument("--out", type=Path, default=PUBLIC)
    parser.add_argument("--damaged-cal", type=int, choices=range(4), default=3)
    args = parser.parse_args()
    rng = random.Random(args.seed if args.seed is not None else secrets.randbits(128))
    flag = args.flag or f"RCPISS{{THE_SWITCH_HAS_A_PATTERN_{rng.getrandbits(48):012X}}}"
    if not re.fullmatch(r"RCPISS\{[A-Z0-9_]{8,70}\}", flag):
        parser.error("flag must match RCPISS{[A-Z0-9_]{8,70}}")
    if flag == REHEARSAL:
        parser.error("the flag must differ from the rehearsal text")

    states = [rng.randrange(1, 1 << width) for width, _ in REGISTERS]
    delay = rng.randrange(1 << 32, 1 << 34)
    period = ((1 << REGISTERS[1][0]) - 1) * ((1 << REGISTERS[2][0]) - 1)

    def at_phase(ticks):
        return [advance(state, width, taps, ticks)
                for state, (width, taps) in zip(states, REGISTERS)]

    radios = [
        Carrier(states),
        Carrier(at_phase(delay)),
    ]
    damaged = set(rng.sample(range(0, CAL_FRAMES, 2), args.damaged_cal))
    rows = []
    for sequence in range(CAL_FRAMES):
        bank = sequence % 2
        radio = radios[bank]
        for _ in range(rng.randint(35, 185)):
            radio.next_bit()
        start = radio.tick
        ciphertext = radio.encrypt(calibration(sequence), loopback=(bank == 1))
        if sequence in damaged:
            length = rng.randint(4, 6)
            offset = rng.randrange(len(ciphertext) - length + 1)
            burst = bytes(value ^ rng.randint(1, 255)
                          for value in ciphertext[offset:offset + length])
            ciphertext = ciphertext[:offset] + burst + ciphertext[offset + length:]
        rows.extend(
            (bank, "CAL", "-", sequence, start, offset, data)
            for offset, data in fragments(ciphertext, rng, sequence % 3 != 0)
        )

    spools = rng.sample(["C7", "F2"], 2)
    for spool, ticks, text in zip(spools, (delay, delay + period), (REHEARSAL, flag)):
        books = [Carrier(states), Carrier(at_phase(ticks))]
        for sequence in range(4):
            bank = sequence % 2
            start = radios[bank].tick + rng.randrange(220, 320) + 600 * (sequence // 2)
            radio = books[bank]
            for _ in range(start - radio.tick):
                radio.next_bit()
            page = text.encode("ascii")[sequence::4]
            packet = page + hashlib.blake2s(page, digest_size=4).digest()
            ciphertext = radio.encrypt(packet, loopback=False)
            rows.extend(
                (bank, "MSG", spool, sequence, start, offset, data)
                for offset, data in fragments(ciphertext, rng, False)
            )

    width, taps = REGISTERS[0]
    for offset in range(0, 1000, 31):
        ticks = [offset + t for t in (19, 29, 44, 69, 101, 138, 169, 211, 256, 307, 365, 428)]
        measured, other = ("".join(str(control(advance(states[0], width, taps, phase + tick)))
                                   for tick in ticks) for phase in (delay + period, delay))
        if measured != other:
            break
    else:
        raise RuntimeError("The two recorded phases have indistinguishable filter samples")
    phase = {"local_ticks": ticks, "filter_bits": measured}
    rng.shuffle(rows)
    args.out.mkdir(parents=True, exist_ok=True)
    capture = args.out / "capture.csv"
    with capture.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(("bank", "kind", "spool", "seq", "start", "offset", "data"))
        writer.writerows(rows)

    phase_path = args.out / "phase.json"
    phase_path.write_text(json.dumps(phase, indent=2) + "\n", encoding="utf-8")
    with zipfile.ZipFile(args.out / "crossed_carriers.zip", "w", zipfile.ZIP_DEFLATED) as archive:
        archive.write(capture, "capture.csv")
        archive.writestr("protocol.txt", PROTOCOL)
        archive.write(phase_path, "phase.json")

    print(flag)


if __name__ == "__main__":
    main()
