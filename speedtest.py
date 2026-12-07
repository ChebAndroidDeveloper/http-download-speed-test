import argparse
from contextlib import closing
from http.client import HTTPConnection, HTTPException, HTTPSConnection
import math
import sys
from time import perf_counter
from urllib.parse import urlsplit


REQUEST_COUNT = 10
CHUNK_SIZE = 64 * 1024
TIMEOUT_SECONDS = 30.0
BYTES_PER_MIB = 1024 ** 2


def http_url(value):
    try:
        url = urlsplit(value)
        port = url.port
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"Некорректный адрес: {error}") from error

    if url.scheme not in ("http", "https") or not url.hostname or port == 0:
        raise argparse.ArgumentTypeError("Укажите полный адрес HTTP или HTTPS.")

    return url


def positive_int(value):
    try:
        parsed = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("Укажите целое число больше 0.") from error
    if parsed <= 0:
        raise argparse.ArgumentTypeError("Укажите целое число больше 0.")
    return parsed


def positive_float(value):
    try:
        parsed = float(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("Укажите положительное число секунд.") from error
    if not math.isfinite(parsed) or parsed <= 0:
        raise argparse.ArgumentTypeError("Укажите положительное число секунд.")
    return parsed


def download_once(url, timeout=TIMEOUT_SECONDS):
    connection_type = HTTPSConnection if url.scheme == "https" else HTTPConnection
    target = url.path or "/"
    if url.query:
        target += "?" + url.query

    downloaded = 0
    with closing(connection_type(url.hostname, url.port, timeout=timeout)) as connection:
        # Засекаем время до GET, чтобы учесть установку соединения.
        start = perf_counter()
        connection.request("GET", target, headers={"User-Agent": "SpeedTestCLI/1.0"})
        with connection.getresponse() as response:
            if response.status != 200:
                raise HTTPException(f"Сервер вернул HTTP {response.status}; ожидался HTTP 200")

            # Сохраняем ожидаемый размер заранее: при чтении библиотека уменьшает остаток.
            expected_bytes = response.length
            while True:
                chunk = response.read(CHUNK_SIZE)
                if not chunk:
                    break
                downloaded += len(chunk)

            elapsed = perf_counter() - start
            # При обрыве чтение порциями может закончиться без исключения.
            if expected_bytes is not None and downloaded != expected_bytes:
                raise HTTPException(f"Ответ оборвался: получено {downloaded} из {expected_bytes} байт")

    return downloaded, elapsed


def main(argv=None):
    parser = argparse.ArgumentParser(description="Измеряет скорость загрузки по серии последовательных GET-запросов.")
    parser.add_argument("url", type=http_url, help="Прямой адрес HTTP или HTTPS")
    parser.add_argument(
        "-n",
        "--count",
        type=positive_int,
        default=REQUEST_COUNT,
        help=f"Количество последовательных запросов (по умолчанию: {REQUEST_COUNT})",
    )
    parser.add_argument(
        "-t",
        "--timeout",
        type=positive_float,
        default=TIMEOUT_SECONDS,
        help=f"Таймаут сокета в секундах (по умолчанию: {int(TIMEOUT_SECONDS)})",
    )
    args = parser.parse_args(argv)

    successful = 0
    total_bytes = 0
    total_seconds = 0.0

    for attempt in range(1, args.count + 1):
        try:
            downloaded, elapsed = download_once(args.url, timeout=args.timeout)
        except (OSError, HTTPException, UnicodeError) as error:
            print(f"[{attempt}/{args.count}] Ошибка: {error}", file=sys.stderr, flush=True)
            continue

        successful += 1
        total_bytes += downloaded
        total_seconds += elapsed
        print(f"[{attempt}/{args.count}] {downloaded} байт за {elapsed:.3f} с", flush=True)

    print(f"\nУспешных запросов: {successful}/{args.count}")
    if successful == 0:
        print("Нет завершённых загрузок для расчёта скорости.", file=sys.stderr)
        return 1

    print("Статистика успешных запросов:")
    print(f"Среднее время запроса: {total_seconds / successful:.3f} с")
    print(f"Общий объём скачанных данных: {total_bytes} байт")
    # Для всей серии делим общий объём на общее время успешных запросов.
    speed = total_bytes / BYTES_PER_MIB / total_seconds if total_seconds > 0 else 0.0
    print(f"Скорость скачивания: {speed:.2f} МиБ/с")
    return 0 if successful == args.count else 1


if __name__ == "__main__":
    raise SystemExit(main())
