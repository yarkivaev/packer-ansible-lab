# Практическая работа № 13. Образ ВМ с Flask и Nginx

**Yaroslav Kivaev, PRVIS**

Платформа — macOS на Apple Silicon, QEMU с ускорением HVF. ВМ использует Ubuntu Server 24.04 LTS ARM64. Packer запускает временную ВМ и передаёт настройку Ansible. После сборки второй playbook создаёт рабочую ВМ с диском QCOW2, который ссылается на образ Packer.

## Что нужно для запуска

Packer, Ansible, Python 3, OpenSSH, QEMU и xorriso. QEMU и xorriso можно установить через Homebrew. Путь к прошивке QEMU по умолчанию — `/opt/homebrew/share/qemu`. Если Homebrew установлен в другом месте, задайте `PKR_VAR_firmware_dir` и передайте то же значение переменной Ansible `lab_firmware_dir`. В проверенном запуске использовались Packer 1.14.2, QEMU 10.1.3 и ansible-core 2.15.13.

## 1. Сборка образа

Выполните из корня репозитория.

```sh
mkdir -p .work
mkdir -m 700 -p .work/keys
ssh-keygen -t ed25519 -N '' -f .work/keys/build
ssh-keygen -t ed25519 -N '' -f .work/keys/demo
packer init .
packer validate .
packer build .
```

Команды `ssh-keygen` нужны один раз. Временный ключ `build` используется для подключения provisioner к сборочной ВМ. При выключении Packer очищает состояние cloud-init и удаляет авторизацию сборочного ключа и SSH-ключи хоста. В рабочую ВМ поступает открытая часть отдельного ключа `demo` через NoCloud.

Playbook [build-image.yml](playbooks/build-image.yml) запускает роль [flask_image](roles/flask_image/tasks/main.yml). Роль устанавливает системные пакеты, размещает код Flask и unit Gunicorn, настраивает Nginx и проверяет конфигурацию командой `nginx -t`.

**Образ Packer** — `.work/image/flask-nginx-ubuntu-arm64.qcow2`. SHA‑256 проверенного образа указан в [выводе сборки](evidence/01-build.txt). В Git хранится рецепт сборки и её результат в виде вывода команд. Файлы образов, диски ВМ и ключи находятся в игнорируемом Git каталоге `.work/`.

## 2. Запуск ВМ

```sh
ansible-playbook playbooks/deploy.yml \
  -e "lab_image=$PWD/.work/image/flask-nginx-ubuntu-arm64.qcow2"

curl --noproxy '*' -fsSi http://127.0.0.1:18113/
curl --noproxy '*' -fsS http://127.0.0.1:18113/healthz
```

`lab_image` задаёт базовый образ для диска рабочей ВМ. Остальные параметры находятся в [inventory/group_vars/all.yml](inventory/group_vars/all.yml). Nginx принимает запросы на порту 80 внутри ВМ и проксирует их в Gunicorn на `127.0.0.1:8000`. QEMU пробрасывает порт 80 на `127.0.0.1:18113` хоста и SSH на `127.0.0.1:22113`.

[deploy.yml](playbooks/deploy.yml) создаёт диск с образом Packer в качестве backing file. Если ВМ уже работает, playbook использует тот же диск и процесс QEMU. После подключения по SSH playbook включает автозапуск Gunicorn и Nginx и проверяет страницу и `/healthz`.

## 3. Проверка перезагрузки и повторного запуска

```sh
ansible-playbook playbooks/verify-reboot.yml
ansible-playbook playbooks/deploy.yml \
  -e "lab_image=$PWD/.work/image/flask-nginx-ubuntu-arm64.qcow2"
```

Первый playbook проверяет смену boot ID, состояние `enabled` и `active` у обеих служб и ответ HTTP 200. Повторный запуск `deploy.yml` должен показать тот же PID ВМ и `changed=0` в итогах контроллера и гостя.

Остановить ВМ можно командой `python3 tools/qemu-vm.py stop --state .work/vm`. Чтобы запустить её снова, выполните `deploy.yml`.

## Подтверждение выполнения

В первом и повторном прогонах PID QEMU совпал (`45477`). После перезагрузки изменился boot ID, обе службы запустились автоматически, а Nginx вернул HTTP 200. Повторный запуск показал `changed=0` для контроллера и гостя.

- [Сборка образа](evidence/01-build.txt)
- [Первый запуск и HTTP-проверка](evidence/02-deploy.txt)
- [Перезагрузка и автозапуск](evidence/03-reboot.txt)
- [Повторный Ansible-прогон](evidence/04-repeat.txt)

## Документация

- [Packer QEMU builder](https://developer.hashicorp.com/packer/integrations/hashicorp/qemu/latest/components/builder/qemu)
- [Packer Ansible provisioner](https://developer.hashicorp.com/packer/integrations/hashicorp/ansible/latest/components/provisioner/ansible)
- [cloud-init NoCloud](https://cloudinit.readthedocs.io/en/latest/reference/datasources/nocloud.html)
