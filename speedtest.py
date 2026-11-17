import argparse
from contextlib import closing
from http.client import HTTPConnection, HTTPException, HTTPSConnection
import sys
from time import perf_counter
from urllib.parse import urlsplit


REQUEST_COUNT = 10
CHUNK_SIZE = 64 * 1024
TIMEOUT_SECONDS = 30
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


def download_once(url):
    connection_type = HTTPSConnection if url.scheme == "https" else HTTPConnection
    target = url.path or "/"
    if url.query:
        target += "?" + url.query

    downloaded = 0
    with closing(connection_type(url.hostname, url.port, timeout=TIMEOUT_SECONDS)) as connection:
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


def main():
    parser = argparse.ArgumentParser(description="Измеряет скорость загрузки по результатам 10 GET-запросов.")
    parser.add_argument("url", type=http_url, help="Прямой адрес HTTP или HTTPS")
    args = parser.parse_args()

    successful = 0
    total_bytes = 0
    total_seconds = 0.0

    for attempt in range(1, REQUEST_COUNT + 1):
        try:
            downloaded, elapsed = download_once(args.url)
        except (OSError, HTTPException, UnicodeError) as error:
            print(f"[{attempt}/{REQUEST_COUNT}] Ошибка: {error}", file=sys.stderr, flush=True)
            continue

        successful += 1
        total_bytes += downloaded
        total_seconds += elapsed
        print(f"[{attempt}/{REQUEST_COUNT}] {downloaded} байт за {elapsed:.3f} с", flush=True)

    print(f"\nУспешных запросов: {successful}/{REQUEST_COUNT}")
    if successful == 0:
        print("Нет завершённых загрузок для расчёта скорости.", file=sys.stderr)
        return 1

    print("Статистика успешных запросов:")
    print(f"Среднее время запроса: {total_seconds / successful:.3f} с")
    print(f"Общий объём скачанных данных: {total_bytes} байт")
    # Для всей серии делим общий объём на общее время успешных запросов.
    speed = total_bytes / BYTES_PER_MIB / total_seconds
    print(f"Скорость скачивания: {speed:.2f} МиБ/с")
    return 0 if successful == REQUEST_COUNT else 1


raise SystemExit(main())
