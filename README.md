# Утки · Календарь друзей

Django обслуживает админку, API и Telegram Mini App. Интерфейс на HTML, CSS и JavaScript открывается по корневому адресу Django. Отдельный сервер и сборка фронтенда не нужны. Для хранения используется SQLite.

## Локальный запуск

Нужен Python 3.10 или новее.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
set -a
source .env
set +a
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

- [Django Admin](http://127.0.0.1:8000/admin/) — войдите под созданным суперадмином. Здесь можно добавлять и редактировать участников, отпуска, дневные планы, задачи месяца и записи о встречах. В задаче месяца указывайте первое число месяца. Для дня рождения укажите дату рождения в карточке участника.
- [Mini App](http://127.0.0.1:8000/) — при открытии обычной вкладкой интерфейс предложит войти через Telegram.
- `python manage.py test` — проверка форм админки, подписи и срока действия данных входа, прав доступа, календарных данных, сохранения встреч и расчёта итогов. Тесты используют отдельную базу и тестовый токен.

## Настройка в Telegram

1. Создайте бота через `/newbot` в @BotFather. Укажите выданный токен в серверном `.env` как `TELEGRAM_BOT_TOKEN` и перезапустите Django.
2. Для проверки из Telegram сделайте корневой URL Django доступным по HTTPS, например через доверенный HTTPS-туннель. Для опубликованной установки установите `DJANGO_DEBUG=0`, задайте случайный `DJANGO_SECRET_KEY`, добавьте домен без схемы в `DJANGO_ALLOWED_HOSTS` и HTTPS-origin в `DJANGO_CSRF_TRUSTED_ORIGINS`. Если TLS завершает доверенный обратный прокси, который перезаписывает `X-Forwarded-Proto`, задайте `DJANGO_BEHIND_HTTPS_PROXY=1`. Выполните `python manage.py collectstatic`, настройте раздачу каталога `staticfiles/` по адресу `/static/` и запустите `ducks.wsgi:application` через WSGI-сервер.
3. В @BotFather выполните `/setmenubutton`, выберите бота, введите HTTPS-адрес корневой страницы и подпись «Календарь». Бот служит точкой входа, отдельный процесс обработки обновлений для Mini App не требуется. [Документация Telegram по кнопке меню](https://core.telegram.org/bots/webapps#launching-mini-apps-from-the-menu-button)
4. Добавьте участников в Django Admin по их числовым Telegram ID и включите им доступ. Например, если участник уже отправил боту сообщение, администратор бота может сверить его ID по полю `message.from.id` в обновлении Bot API. Имя пользователя Telegram и логин админки для этого поля не подходят. [Документация Telegram Bot API](https://core.telegram.org/bots/api#getupdates)
5. Откройте личный чат с ботом и нажмите «Календарь». Проверьте вход под зарегистрированным аккаунтом, сохранение встречи и отказ под аккаунтом вне списка. Сервер проверяет HMAC-подпись `initData`, время выдачи и активность участника в каждом запросе. По умолчанию данные входа действуют час (`TELEGRAM_INIT_DATA_MAX_AGE`), затем Mini App нужно открыть заново. Снятие доступа в админке действует со следующего запроса. [Проверка данных входа Telegram](https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app)

## Производственный календарь

Страну и год задают `PRODUCTION_CALENDAR_COUNTRY` и `PRODUCTION_CALENDAR_YEAR`. Встроен набор `RU / 2026` для федеральной пятидневной недели с выходными в субботу и воскресенье. Для других лет и стран интерфейс сообщает об отсутствии производственных данных. Чтобы подключить другой набор, добавьте его в `calendar_app/production.py` и обновите настройки.

- Федеральные праздники и переносы из-за совпадения праздников с выходными (9 марта и 11 мая) определены по статье 112 ТК РФ. [Текст статьи 112 ТК РФ](https://www.consultant.ru/document/cons_doc_LAW_34683/98ef2900507766e70ff29c0b9d8e2353ea80a1cf/)
- Переносы на 9 января и 31 декабря установлены постановлением Правительства РФ от 24.09.2025 № 1466. [Текст постановления](https://www.consultant.ru/document/cons_doc_LAW_515170/)

## Записи и итоги года

Нажмите дату, чтобы увидеть события дня, добавить задачу или добавить встречу. Отпуска отображаются на каждой дате диапазона включительно. Дни рождения повторяются ежегодно, а 29 февраля в невисокосном году отображается 28 февраля. Список задач месяца сейчас доступен в Django Admin.

Чтобы добавить встречу, выберите дату и укажите место и других участников. Время отсчитывается по Москве. С 1 декабря кнопка «Итоги года» открывает общие итоги с начала года по текущий день. Итоги прошлых лет доступны при переходе к любому месяцу соответствующего года. Каждая запись считается одной встречей. Места группируются без учёта регистра и повторных пробелов. Число встреч по людям включает автора записи и отмеченных им участников, каждый человек учитывается один раз на встречу.

## Docker и существующий Xray

На сервере подготовьте `.env` по образцу. Для HTTPS-входа через обратный прокси, например для домена `calendar.example.com`, задайте следующие параметры. Заполните секрет Django и токен существующего бота непосредственно на сервере.

```dotenv
DJANGO_DEBUG=0
DJANGO_ALLOWED_HOSTS=calendar.example.com
DJANGO_CSRF_TRUSTED_ORIGINS=https://calendar.example.com
DJANGO_BEHIND_HTTPS_PROXY=1
```

```bash
docker compose up -d --build web
docker compose exec web python manage.py createsuperuser
```

Compose публикует Django только на `127.0.0.1:8001`. Если занят и этот порт, задайте `CALENDAR_PORT` в `.env`. Контейнер применяет миграции при запуске, обслуживает статику Django Admin и Mini App. SQLite хранится в томе `calendar-data`.

Направьте отдельный HTTPS-виртуальный хост на `127.0.0.1:8001`. Например, внутри существующего HTTPS-блока Nginx для домена календаря:

```nginx
location / {
    proxy_pass http://127.0.0.1:8001;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
}
```

Домен должен указывать на сервер. Telegram открывает публичный URL с доверенным TLS-сертификатом, например `https://calendar.example.com/`. После проверки HTTPS отправьте `/setmenubutton` в @BotFather, выберите существующего бота, введите этот URL и текст «Календарь». Затем нажмите кнопку в личном чате с ботом. [Требование HTTPS для Web App](https://core.telegram.org/bots/api#webappinfo) · [Кнопка меню Mini App](https://core.telegram.org/bots/webapps#launching-mini-apps-from-the-menu-button)

### Проверка Bot API через общий прокси

Один раз создайте сеть на сервере (`docker network create telegram-proxy`). В существующем `health-chack-bot/compose.xray.yaml` добавьте следующие параметры в соответствующие секции, сохранив прочие настройки:

```yaml
services:
  xray:
    networks:
      default: {}
      telegram-proxy:
        aliases:
          - telegram-xray

networks:
  telegram-proxy:
    external: true
```

Перепримените сервис `xray` через ту же команду Compose и тот же набор файлов, которыми запускается первый проект. Убедитесь, что HTTP-вход Xray доступен другим контейнерам на порту 10809. Сеть `default` сохраняет адрес `http://xray:10809` для первого бота.

Из каталога календаря выполните:

```bash
docker compose run --rm --no-deps telegram
```

Одноразовый контейнер `telegram` использует `TELEGRAM_PROXY_URL` (по умолчанию `http://telegram-xray:10809`) и выполняет HTTPS-запрос `getMe` через HTTP CONNECT. При успехе выводится `@username` бота. Django проверяет подпись `initData` локально и работает без сети `telegram-proxy`. Вход в Mini App работает отдельно от приёма сообщений ботом.

## HTTPS на 91.107.127.150 без домена

Понадобятся Nginx на сервере, Certbot 5.4+ с автоматически запускаемым продлением и доступные извне порты 80 и 443. Let’s Encrypt выдаёт сертификат для IP на 160 часов, поэтому установите автопродление при первом запуске. [Инструкция Let’s Encrypt](https://letsencrypt.org/2026/03/11/shorter-certs-certbot.html)

1. Из каталога проекта подготовьте каталог проверки и установите конфигурацию ACME:

   ```bash
   sudo install -d -m 0755 /var/www/ducks-calendar-acme/.well-known/acme-challenge
   sudo install -m 0644 deploy/ip-https/acme-challenge.conf /etc/nginx/ducks-calendar-acme.conf
   ```

   В HTTP-блоке Nginx, который уже отвечает на `http://91.107.127.150/`, добавьте строку `include /etc/nginx/ducks-calendar-acme.conf;` внутри `server`. Сохраните существующие маршруты сайта. Если перенаправление HTTP задано через `return` на уровне `server`, перенесите его в `location /`, чтобы ACME-путь был доступен напрямую. Затем выполните `sudo nginx -t && sudo systemctl reload nginx`.

2. Выпустите доверенный сертификат с отдельным именем:

   ```bash
   sudo certbot certonly --cert-name ducks-calendar-ip \
     --required-profile shortlived --webroot \
     --webroot-path /var/www/ducks-calendar-acme --ip-address 91.107.127.150
   ```

3. Укажите в серверном `.env` значения ниже. Заполните `DJANGO_SECRET_KEY` и `TELEGRAM_BOT_TOKEN` перед запуском, как описано выше.

   ```dotenv
   DJANGO_DEBUG=0
   DJANGO_ALLOWED_HOSTS=91.107.127.150
   DJANGO_CSRF_TRUSTED_ORIGINS=https://91.107.127.150
   DJANGO_BEHIND_HTTPS_PROXY=1
   ```

   Команда установки ниже предполагает, что каталог `/etc/nginx/conf.d/` подключён в Nginx и на порту 443 ещё нет блока для этого IP. При уже существующем блоке внесите настройки сертификата в него. Если другой сайт уже занимает URL `https://91.107.127.150/`, для календаря потребуется другой URL.

   ```bash
   docker compose up -d --build web
   sudo install -m 0644 deploy/ip-https/calendar-https.conf /etc/nginx/conf.d/ducks-calendar-https.conf
   sudo nginx -t && sudo systemctl reload nginx
   curl --fail --silent --show-error https://91.107.127.150/ -o /dev/null
   ```

4. Установите обработчик продления. Он проверяет конфигурацию Nginx и выполняет reload при обновлении сертификата календаря. Включите штатный таймер Certbot для вашего способа установки и проверьте, что он запланирован. У пакета обычно используется `certbot.timer`, у snap — `snap.certbot.renew.timer`.

   ```bash
   sudo install -D -m 0755 deploy/ip-https/reload-nginx \
     /etc/letsencrypt/renewal-hooks/deploy/ducks-calendar-nginx
   systemctl list-timers --all '*certbot*'
   sudo certbot renew --cert-name ducks-calendar-ip --dry-run --run-deploy-hooks
   ```

   Если пакетный `certbot.timer` установлен, но выключен, активируйте его командой `sudo systemctl enable --now certbot.timer`. [Продление и обработчики Certbot](https://eff-certbot.readthedocs.io/en/stable/using.html#renewing-certificates)

5. После проверки HTTPS укажите `https://91.107.127.150/` в `@BotFather` через `/setmenubutton` и проверьте открытие из личного чата с ботом.


## События в чате и напоминания

Откройте личный чат с ботом и отправьте `/start`. Убедитесь, что ваш Telegram ID добавлен в активные участники календаря. Отправьте запись вида `28 ноября - днд`. Для сообщения без года бот выберет ближайшую такую дату, включая сегодня, и покажет полную дату перед подтверждением. Форматы с явно указанным годом тоже поддерживаются. «Подтвердить» добавляет запись как дневной план. «Редактировать» закрывает черновик и предлагает прислать исправленный текст. Если этот токен уже использует другой обработчик, остановите его polling или отключите его webhook перед запуском календарного бота. Другой бот с собственным токеном может работать параллельно. [Получение обновлений Telegram](https://core.telegram.org/bots/api#getupdates)

После настройки сети Xray запустите сервисы на сервере:

```bash
docker compose --profile telegram build web
docker compose --profile telegram up -d web bot worker beat redis
docker compose --profile telegram logs --tail=80 bot worker beat
```

`bot` получает личные сообщения через Xray. Отдельный `beat` ставит задачу на **10:00 по Москве**, `worker` отправляет сообщения через тот же Xray, Redis хранит очередь. Оставьте по одному экземпляру бота, планировщика и обработчика. Для проверки через имитацию Telegram и тестовую базу выполните `docker compose exec web python manage.py test`. [Расписание Celery](https://docs.celeryq.dev/en/stable/userguide/periodic-tasks.html)

Активные участники, открывшие чат с ботом, могут получать напоминания за 7 дней, за день и в день события. Для отпуска отсчёт идёт от начала, для незакрытой задачи месяца — от первого числа. Производственные праздники исключены. Встреча, внесённая задним числом, не вызовет напоминаний о прошедшей дате. При повторном запуске задача пропускает доставки, сохранённые в базе.

В календаре сведите два пальца на сетке, чтобы перейти от дней к месяцам, затем к годам. Разведите пальцы для обратного перехода. Заголовки месяца и года открывают те же сетки по нажатию. Свайп влево по сетке дней открывает следующий месяц, вправо — предыдущий. В окне дня нажмите запись для редактирования. Чтобы закрыть окно, нажмите крестик или область за его пределами.

По понедельникам в 10:00 по Москве бот отправляет каждому активному участнику его статистику за предыдущий понедельник — воскресенье. Она включает встречи с участием получателя, встречи, которые он записал, количество разных собеседников и мест. Предстоящие события приходят в обычных напоминаниях.

Если бот не отвечает в личном чате, проверьте процессы `docker compose --profile telegram ps -a bot` и журнал `docker compose --profile telegram logs --tail=80 bot`. HTTP 409 означает конфликт с другим polling-процессом или webhook этого токена. При проблеме с подключением проверьте Xray командой `docker compose run --rm --no-deps telegram`. После успешного `getMe` отправьте `/start` в личном чате с ботом, чьё имя вывела команда.

Кнопка «Статистика встреч 2027» под сеткой открывает список встреч с 1 января по 31 декабря 2027 года. Выбор человека показывает его встречи и их количество. Список отсортирован от ранних дат к поздним.
