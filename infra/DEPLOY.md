# Развёртывание PartyLab

Публичный адрес для организаторов, QR-кодов и табло — `https://partylab.aledev.ru`. Образ `ghcr.io/aleksioprime/partylab:<SHA>` содержит FastAPI и собранный интерфейс. GitHub Actions собирает его для Linux x86-64. Каждая площадка запускает один экземпляр приложения. SQLite, аватары и вложения хранятся на постоянном томе в `/var/lib/partylab/live`.

## Первая публикация в Coolify

1. Создайте ресурс **Application → Docker Compose** из репозитория и ветки `main`. Укажите файл `/infra/coolify/docker-compose.prod.yaml`. Для сервиса `web` назначьте домен `https://partylab.aledev.ru:8317` в поле Domains Coolify. Здесь 8317 обозначает *порт контейнера* для прокси. Пользователи открывают обычный HTTPS на 443. Направьте A-запись домена на прокси Coolify. Если есть AAAA-запись, она тоже должна вести на действующий прокси.
2. Выключите автоматический деплой ресурса при git push. Релиз запускает workflow **Деплой PartyLab** после сборки и проверок. Добавьте в GitHub Actions secrets `COOLIFY_API` (HTTPS-адрес API с окончанием `/api/v1`), `COOLIFY_APP` (UUID приложения) и `COOLIFY_TOKEN` (чтение статуса, изменение переменных приложения и запуск деплоя). Так же передаётся версия образа в QuizLab.
3. Разрешите workflow публикацию в GHCR. Для закрытого пакета настройте на сервере Coolify доступ к ghcr.io на чтение. В ресурсе создайте runtime-переменную `IMAGE_TAG`. Для первого образа можно вручную запустить workflow на `main` с **Только проверить и опубликовать образ**, затем указать полный SHA этого коммита.
4. В GitHub откройте **Actions → Деплой PartyLab → Run workflow**, выберите `main` и запустите workflow с обычными параметрами. Пустая переменная репозитория `DEPLOY_TARGET` означает `coolify`. Workflow обновит `IMAGE_TAG`, запустит выкатку и дождётся результата Coolify. Для каждого следующего выпуска используйте тот же ручной запуск.
5. Откройте `https://partylab.aledev.ru/healthz` и страницу входа. В терминале контейнера `web` создайте первого администратора командой ниже. Скрипт запросит пароль с подтверждением.

```sh
python -m backend.create_admin --email admin@example.org --name 'Администратор'
```

[Compose для PartyLab](coolify/docker-compose.prod.yaml) · [Настройка домена в Coolify](https://coolify.io/docs/applications/builds/docker-compose) · [API запуска](https://coolify.io/docs/api/endpoints/deployments/deploy-by-tag-or-uuid) · [API результата](https://coolify.io/docs/api/endpoints/deployments/get-deployment-by-uuid)

## Деплой на aledev

Как в Monitoring, GitHub Actions подключается по SSH, кладёт файлы в домашний каталог и запускает Docker Compose. Рабочий каталог — `~/partylab`. Приложение слушает `127.0.0.1:8317` на хосте. Системный nginx принимает HTTPS и проксирует WebSocket комнат.

| Параметр Actions | Значение |
| --- | --- |
| Variable `DEPLOY_TARGET` | `aledev` после переноса данных |
| Secret `PARTYLAB_SERVER_HOST` | SSH-адрес сервера |
| Secret `PARTYLAB_SERVER_USER` | Пользователь с доступом к Docker |
| Secret `PARTYLAB_SSH_PORT` | Порт SSH, по умолчанию 22 |
| Secret `PARTYLAB_SSH_KEY` | Закрытый ключ пользователя деплоя |
| Secret `PARTYLAB_SSH_KNOWN_HOSTS` | Строка known_hosts с проверенным публичным ключом хоста. Для нестандартного порта имя имеет вид `[host]:port` |

На сервере нужны Docker с Compose v2 с поддержкой `up --wait`, свободный порт 8317 на loopback и доступ к образу. Для закрытого GHCR выполните `docker login ghcr.io` от пользователя деплоя с токеном на чтение пакета. Для настройки HTTPS нужны системный nginx с `sites-enabled`, Certbot с плагином nginx и права root либо беспарольный sudo для команд в скрипте настройки. На домене должны быть доступны порты 80 и 443.

После переключения DNS запустите workflow вручную с **Установить сайт nginx и настроить HTTPS на aledev**. Скрипт установит отсутствующий конфиг виртуального хоста, проверит nginx, выпустит сертификат через Certbot и проверит HTTPS. При наличии конфига он использует текущий файл, в том числе настройки TLS, добавленные Certbot. Обычная выкатка обновляет контейнер, ждёт его готовности и проверяет локальный HTTP. При переносе уже существующего экземпляра используйте порядок ниже.

[Compose для aledev](aledev/compose.yaml) · [Конфигурация nginx](aledev/partylab.nginx.conf) · [Workflow](../.github/workflows/deploy.yml)

## Перенос действующего вечера с Coolify на aledev

1. Выберите паузу между играми. Дождитесь окончания текущей выкатки, приостановите публикации в `main`. Узнайте имя контейнера PartyLab в Coolify. На его Docker-хосте остановите приложение и снимите итоговую копию с тома. Подставьте имя контейнера. Выполняйте команды под пользователем, у которого есть доступ к Docker и каталогу экспорта.

   ```sh
   web=ИМЯ_КОНТЕЙНЕРА
   image=$(docker inspect --format '{{.Config.Image}}' "$web")
   echo "$image"
   mkdir -m 700 ~/partylab-export
   docker stop "$web"
   docker run --rm --user 0 --volumes-from "$web:ro" \
     -v "$HOME/partylab-export:/export" "$image" \
     python -m backend.backup create /export/checkpoint
   ```

2. Передайте каталог `checkpoint` целиком по SSH на aledev в `~/partylab-transfer/checkpoint`. Для чтения закрытой копии на исходном сервере потребуются права владельца (root). На aledev скачайте тот же образ с тегом исходного коммита. До первого запуска приложения восстановите копию в том `partylab_data`. Команды предполагают, что каталог `live` в этом томе ещё отсутствует. Утилита проверяет контрольные суммы и целостность базы.

   ```sh
   image=ghcr.io/aleksioprime/partylab:ПОЛНЫЙ_SHA_ИЗ_COOLIFY
   docker pull "$image"
   sudo chown -R 10001:10001 "$HOME/partylab-transfer/checkpoint"
   docker run --rm -v partylab_data:/var/lib/partylab \
     -v "$HOME/partylab-transfer/checkpoint:/snapshot:ro" "$image" \
     python -m backend.backup restore /snapshot /var/lib/partylab/live
   ```

3. Установите `DEPLOY_TARGET=aledev`, запустите workflow на `main`. Он поднимет приложение на восстановленном томе и проверит его локально. Перенаправьте DNS на aledev и запустите настройку HTTPS. Если текущий образ уже развёрнут, можно выполнить `cd ~/partylab && bash configure-https.sh` прямо на сервере.
4. Проверьте вход прежней учётной записью, профиль с аватаром, итоговую таблицу турнира, вложение квиза и подключение телефона к комнате по QR. Храните итоговую копию отдельно от обеих площадок. До приёма новых результатов можно вернуться к остановленному экземпляру, вернув DNS и `DEPLOY_TARGET=coolify`. Если уже сыграны новые раунды, сначала перенесите свежую копию в обратном направлении, чтобы сохранить их результаты.
