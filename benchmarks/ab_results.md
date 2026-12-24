# Результаты нагрузочного тестирования Nginx и Gunicorn (ДЗ 6)

## Методика измерений

- **Инструмент:** Apache Benchmark (`ab`, версия `2.3`)
- **Параметры запуска:** `1000` запросов, уровень параллелизма `10` (`-n 1000 -c 10`)
- **Конфигурация серверов:**
  - **Nginx:** `nginx/1.27.5` (`nginx/quoi.conf`, 45 строк, порт `80`, `gzip on`, `expires 30d`, `upstream quoi_backend`, `proxy_cache quoi_cache`)
  - **Gunicorn:** `gunicorn 23.0.0` (`gunicorn.conf.py`, `workers = 2`, порт `8000`, WSGI-приложение `app.wsgi:application`)
  - **БД и кэш:** PostgreSQL 16 (`500` вопросов, `5000` ответов, `10 000` оценок) + Redis 7
- **Одинаковый размер документов:** во всех 5 измерениях отдаётся HTML-документ идентичного размера — **`54 793` байта** (`Document Length: 54793 bytes`), `Failed requests: 0`.

---

## Сводная таблица результатов

| № | Сценарий | Команда | Размер документа | Requests/sec | Время на запрос (mean) | Скорость передачи |
|---|---|---|---:|---:|---:|---:|
| 1 | Статика напрямую через **Nginx** | `ab -n 1000 -c 10 http://127.0.0.1/sample.html` | 54 793 байт | **2 436.21** | 4.105 мс | 131 234.05 КБ/с |
| 2 | Статика напрямую через **Gunicorn** | `ab -n 1000 -c 10 http://127.0.0.1:8000/static/sample.html` | 54 793 байт | **1 425.81** | 7.014 мс | 76 867.22 КБ/с |
| 3 | Динамика напрямую через **Gunicorn** | `ab -n 1000 -c 10 http://127.0.0.1:8000/` | 54 793 байт | **181.45** | 55.111 мс | 9 768.79 КБ/с |
| 4 | Динамика через **Nginx → Gunicorn (без кэша)** | `ab -n 1000 -c 10 -H "X-No-Cache: 1" http://127.0.0.1/` | 54 793 байт | **173.02** | 57.796 мс | 9 323.62 КБ/с |
| 5 | Динамика через **Nginx → Gunicorn (`proxy_cache`)** | `ab -n 1000 -c 10 http://127.0.0.1/` | 54 793 байт | **2 848.56** | 3.511 мс | 153 491.02 КБ/с |

---

## Ответы на вопросы

### 1. Насколько быстрее отдаётся статика по сравнению с WSGI?

- Отдача статического документа напрямую через **Nginx** (`2 436.21 req/s`) быстрее динамической генерации страницы того же размера через **Gunicorn / WSGI** (`181.45 req/s`) в **`13.43` раза** (среднее время ответа снижается с `55.11 мс` до `4.11 мс`).
- При сравнении раздачи одного и того же статического файла **Nginx** (`2 436.21 req/s`) работает быстрее прямой раздачи статики через **Gunicorn** (`1 425.81 req/s`) в **`1.71` раза** (`4.11 мс` против `7.01 мс`), поскольку Nginx отдаёт файл напрямую через асинхронный event-loop и системные вызовы ядра без прохождения Python/Django middleware и WSGI-воркеров.
- Сама статика через Gunicorn (`1 425.81 req/s`) быстрее динамического рендеринга Django-шаблона с запросами к БД (`181.45 req/s`) в **`7.86` раза**.

### 2. Во сколько раз ускоряет работу `proxy_cache`?

- Кэширование ответа на стороне Nginx (`proxy_cache`, `2 848.56 req/s`) ускоряет отдачу динамического документа по сравнению с проксированием **Nginx → Gunicorn без кэша** (`173.02 req/s`) в **`16.46` раза** (среднее время ответа уменьшается с `57.80 мс` до `3.51 мс`).
- По сравнению с прямым обращением к **Gunicorn** без Nginx (`181.45 req/s`) использование Nginx с `proxy_cache` даёт ускорение в **`15.70` раза**, полностью снимая нагрузку с Python-воркеров и PostgreSQL на время жизни записи в кэше.

---

## Полный вывод утилиты `ab`

### 1. Отдача статического документа напрямую через Nginx

```text
$ ab -n 1000 -c 10 http://127.0.0.1/sample.html
This is ApacheBench, Version 2.3 <$Revision: 1913912 $>
Copyright 1996 Adam Twiss, Zeus Technology Ltd, http://www.zeustech.net/
Licensed to The Apache Software Foundation, http://www.apache.org/

Benchmarking 127.0.0.1 (be patient)
Finished 1000 requests


Server Software:        nginx/1.27.5
Server Hostname:        127.0.0.1
Server Port:            80

Document Path:          /sample.html
Document Length:        54793 bytes

Concurrency Level:      10
Time taken for tests:   0.410 seconds
Complete requests:      1000
Failed requests:        0
Total transferred:      55161000 bytes
HTML transferred:       54793000 bytes
Requests per second:    2436.21 [#/sec] (mean)
Time per request:       4.105 [ms] (mean)
Time per request:       0.410 [ms] (mean, across all concurrent requests)
Transfer rate:          131234.05 [Kbytes/sec] received

Connection Times (ms)
              min  mean[+/-sd] median   max
Connect:        0    0   0.0      0       0
Processing:     2    4   1.3      4      11
Waiting:        1    2   0.9      2       8
Total:          2    4   1.3      4      11

Percentage of the requests served within a certain time (ms)
  50%      4
  66%      4
  75%      5
  80%      5
  90%      6
  95%      7
  98%      8
  99%      9
 100%     11 (longest request)
```

### 2. Отдача статического документа напрямую через Gunicorn

```text
$ ab -n 1000 -c 10 http://127.0.0.1:8000/static/sample.html
This is ApacheBench, Version 2.3 <$Revision: 1913912 $>
Copyright 1996 Adam Twiss, Zeus Technology Ltd, http://www.zeustech.net/
Licensed to The Apache Software Foundation, http://www.apache.org/

Benchmarking 127.0.0.1 (be patient)
Finished 1000 requests


Server Software:        gunicorn
Server Hostname:        127.0.0.1
Server Port:            8000

Document Path:          /static/sample.html
Document Length:        54793 bytes

Concurrency Level:      10
Time taken for tests:   0.701 seconds
Complete requests:      1000
Failed requests:        0
Total transferred:      55205000 bytes
HTML transferred:       54793000 bytes
Requests per second:    1425.81 [#/sec] (mean)
Time per request:       7.014 [ms] (mean)
Time per request:       0.701 [ms] (mean, across all concurrent requests)
Transfer rate:          76867.22 [Kbytes/sec] received

Connection Times (ms)
              min  mean[+/-sd] median   max
Connect:        0    0   0.0      0       0
Processing:     2    7   1.3      7      15
Waiting:        2    6   1.0      6      14
Total:          2    7   1.3      7      15

Percentage of the requests served within a certain time (ms)
  50%      7
  66%      7
  75%      7
  80%      7
  90%      8
  95%     10
  98%     11
  99%     12
 100%     15 (longest request)
```

### 3. Отдача динамического документа напрямую через Gunicorn

```text
$ ab -n 1000 -c 10 http://127.0.0.1:8000/
This is ApacheBench, Version 2.3 <$Revision: 1913912 $>
Copyright 1996 Adam Twiss, Zeus Technology Ltd, http://www.zeustech.net/
Licensed to The Apache Software Foundation, http://www.apache.org/

Benchmarking 127.0.0.1 (be patient)
Finished 1000 requests


Server Software:        gunicorn
Server Hostname:        127.0.0.1
Server Port:            8000

Document Path:          /
Document Length:        54793 bytes

Concurrency Level:      10
Time taken for tests:   5.511 seconds
Complete requests:      1000
Failed requests:        0
Total transferred:      55129000 bytes
HTML transferred:       54793000 bytes
Requests per second:    181.45 [#/sec] (mean)
Time per request:       55.111 [ms] (mean)
Time per request:       5.511 [ms] (mean, across all concurrent requests)
Transfer rate:          9768.79 [Kbytes/sec] received

Connection Times (ms)
              min  mean[+/-sd] median   max
Connect:        0    0   0.0      0       0
Processing:    12   55   4.8     54      81
Waiting:       11   54   4.8     53      80
Total:         12   55   4.8     54      81

Percentage of the requests served within a certain time (ms)
  50%     54
  66%     55
  75%     55
  80%     56
  90%     59
  95%     65
  98%     69
  99%     72
 100%     81 (longest request)
```

### 4. Отдача динамического документа через проксирование с Nginx на Gunicorn (без кэша)

```text
$ ab -n 1000 -c 10 -H "X-No-Cache: 1" http://127.0.0.1/
This is ApacheBench, Version 2.3 <$Revision: 1913912 $>
Copyright 1996 Adam Twiss, Zeus Technology Ltd, http://www.zeustech.net/
Licensed to The Apache Software Foundation, http://www.apache.org/

Benchmarking 127.0.0.1 (be patient)
Finished 1000 requests


Server Software:        nginx/1.27.5
Server Hostname:        127.0.0.1
Server Port:            80

Document Path:          /
Document Length:        54793 bytes

Concurrency Level:      10
Time taken for tests:   5.780 seconds
Complete requests:      1000
Failed requests:        0
Total transferred:      55180000 bytes
HTML transferred:       54793000 bytes
Requests per second:    173.02 [#/sec] (mean)
Time per request:       57.796 [ms] (mean)
Time per request:       5.780 [ms] (mean, across all concurrent requests)
Transfer rate:          9323.62 [Kbytes/sec] received

Connection Times (ms)
              min  mean[+/-sd] median   max
Connect:        0    0   0.1      0       3
Processing:    12   57   9.8     55     133
Waiting:       11   57   9.8     54     133
Total:         12   57   9.8     55     134

Percentage of the requests served within a certain time (ms)
  50%     55
  66%     57
  75%     58
  80%     60
  90%     66
  95%     74
  98%     86
  99%     96
 100%    134 (longest request)
```

### 5. Отдача динамического документа через проксирование с Nginx на Gunicorn (`proxy_cache`)

```text
$ ab -n 1000 -c 10 http://127.0.0.1/
This is ApacheBench, Version 2.3 <$Revision: 1913912 $>
Copyright 1996 Adam Twiss, Zeus Technology Ltd, http://www.zeustech.net/
Licensed to The Apache Software Foundation, http://www.apache.org/

Benchmarking 127.0.0.1 (be patient)
Finished 1000 requests


Server Software:        nginx/1.27.5
Server Hostname:        127.0.0.1
Server Port:            80

Document Path:          /
Document Length:        54793 bytes

Concurrency Level:      10
Time taken for tests:   0.351 seconds
Complete requests:      1000
Failed requests:        0
Total transferred:      55177000 bytes
HTML transferred:       54793000 bytes
Requests per second:    2848.56 [#/sec] (mean)
Time per request:       3.511 [ms] (mean)
Time per request:       0.351 [ms] (mean, across all concurrent requests)
Transfer rate:          153491.02 [Kbytes/sec] received

Connection Times (ms)
              min  mean[+/-sd] median   max
Connect:        0    0   0.0      0       0
Processing:     1    3   1.4      3      16
Waiting:        0    2   0.9      2      12
Total:          1    3   1.4      3      16

Percentage of the requests served within a certain time (ms)
  50%      3
  66%      3
  75%      4
  80%      4
  90%      4
  95%      6
  98%      8
  99%      9
 100%     16 (longest request)
```
