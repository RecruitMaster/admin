# Сессия админки

По умолчанию сессия живёт 8 часов без запросов; `rolling: true` продлевает cookie и TTL Redis при запросах с действующей сессией. Закрытие вкладки не является выходом. Кнопка выхода уничтожает сессию как раньше. При истечении браузерный GET переходит на `/auth/login`; API/XHR/POST остаются 403 JSON. Старая настройка `SESSION_MAX_AGE` заменена в админке отдельной `ADMIN_SESSION_MAX_AGE`, чтобы прежние 15 минут в общем окружении не продолжали переопределять новый срок. Сам файл .env не меняется. При необходимости задайте `ADMIN_SESSION_MAX_AGE=12h` и перезапустите только админку. Невалидное или неположительное значение возвращает безопасный рабочий default 8h.

Secure/HttpOnly, существующие cookie name, secret, Redis и проверка прав сохраняются. Никакого фонового keepalive, обхода входа или изменения ATS-сессий нет. Если страница делает фоновые запросы, они тоже продлевают сессию: это срок без запросов, не измерение присутствия человека. После установки заново войти, чтобы новая cookie получила новый срок. Число 15 минут на рабочем сервере не считывалось: до изменения срок зависел от его SESSION_MAX_AGE.

## Установка

Открыть `scripts/releases/admin-session-install.txt` в GitHub → Download raw file → Downloads.

```powershell
$file = Join-Path $env:USERPROFILE 'Downloads\admin-session-install.txt'
if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { throw 'Файл не найден' }
scp $file root@89.108.113.137:/tmp/admin-session-install.txt
if ($LASTEXITCODE -ne 0) { throw 'Ошибка передачи' }
ssh root@89.108.113.137 'bash /tmp/admin-session-install.txt --check && bash /tmp/admin-session-install.txt'
if ($LASTEXITCODE -ne 0) { throw 'Установка остановлена: смотрите вывод' }
```

Узкий установщик сохраняет существующие SEO и вакансии, интегрирует rolling в установленный App.ts и проверяет контрольные суммы конфигурации/middleware. Собирает в отдельном каталоге, сохраняет исходники/dist, перезапускает только админку, проверяет браузерный переход на вход и откатывает исходники/dist при ошибке. .env, Redis-данные, ATS/backend и таймеры не меняются.

Проверки: npm run build; node tests/admin-session.cjs (8h/override/rolling/idle/logout/HTML vs API с виртуальными часами и настоящим express-session); python3 tests/admin-session-installer.py (интеграция, неизвестный код, идемпотентность и rollback).
