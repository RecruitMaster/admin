# Служебные страницы вне поискового индекса

## Изменение

- Вся админка выдаёт `X-Robots-Tag: noindex, nofollow` до static middleware. HTML-шаблон также меняется с `index, follow` на `noindex, nofollow`. Это относится и к странице входа, и к редиректам/ошибкам/статике админки; существующая авторизация сохраняется.
- ATS: nginx добавляет `<meta name="robots" content="noindex,follow">` только в ответы `/auth` и `/auth/*` (вход, регистрация, восстановление/сброс пароля и их query-параметры). Он читает актуальный `front/dist/index.html` при каждом запросе, поэтому последующие сборки фронтенда не оставляют устаревшие имена JS-файлов. Сам index.html не меняется.
- Используются отдельные exact/prefix locations с try_files `/index.html =404` и http_sub_module. Локации вложены в действующий static SPA location / и не добавляют собственных add_header, сохраняя наследуемые security/access directives nginx. Неизвестный proxy/rewrite fallback останавливает установку. Для auth отключены static gzip и условный 304, чтобы бот увидел обновлённый HTML; исходные пути, query и SPA scripts для браузера сохраняются.
- `/hr/*`, `/jobs/*`, `/hub/*`, `/api/*`, public previews, canonical, основной сайт, sitemap и картинки не меняются. robots.txt не блокирует обход служебных страниц — робот должен прочитать noindex. Прямой доступ по ссылкам и работа форм сохраняются. Noindex не заменяет авторизацию и не удаляет аккаунты.

## Установка одним файлом

Файл `scripts/releases/private-pages-noindex-install.txt`: открыть в GitHub под своим аккаунтом → Download raw file → Downloads.

```powershell
$file = Join-Path $env:USERPROFILE 'Downloads\private-pages-noindex-install.txt'
if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { throw 'Файл не найден' }
scp $file root@89.108.113.137:/tmp/private-pages-noindex-install.txt
if ($LASTEXITCODE -ne 0) { throw 'Ошибка передачи' }
ssh root@89.108.113.137 "sed -i 's/\r$//' /tmp/private-pages-noindex-install.txt && bash /tmp/private-pages-noindex-install.txt --check && bash /tmp/private-pages-noindex-install.txt"
if ($LASTEXITCODE -ne 0) { throw 'Установка остановлена: смотрите вывод' }
```

`--check` не меняет файлы. Находит одну действующую админку PM2, единственный HTTPS server для lk в `nginx -T`, проверяет http_sub_module, действующий SPA index, известные точки в App.ts/head.ejs и отсутствие конфликтующих auth locations. Неизвестный контекст останавливает установку. Путь frontend по существующему layout: `/home/rm/front/dist`.

Применение собирает текущую установленную админку отдельно, сохраняя SEO, вакансии и настройки сессии. До замены проверяет, что процесс и исходники не изменились. Сохраняет исходники, nginx-конфиг и весь dist; проверяет `nginx -t` до reload; перезапускает только админку и перечитывает nginx. ATS backend не перезапускается. При ошибке проверки возвращает прежние source/dist и nginx-конфиг. Конфигурация auth хранится в `/etc/nginx/snippets/rm-auth-noindex.conf`, include добавляется только в HTTPS server lk.

После установки проверяются админский noindex в заголовке/HTML, meta noindex в трёх auth-формах, наличие SPA script и отсутствие noindex у ATS `/hr`. Затем Google и Яндекс должны повторно обойти страницы: старые результаты в поиске исчезают не мгновенно. Не использовать массовое удаление URL или запрет всего lk.

## Проверки

- `npm run build`
- `node tests/private-noindex-admin.cjs`: реальное тело setMiddlewares, header до static, HTML входа, отказ API остаётся.
- `python3 tests/private-noindex-nginx.py /path/to/nginx`: настоящий nginx, auth/query/reset/trailing slash, отключение compressed static и 304, неизменные public/API/assets, сохранение security header, исходный SPA index не меняется.
- `python3 tests/private-noindex-installer.py`: откат исходников/dist админки и nginx-конфига при неуспешной проверке.

