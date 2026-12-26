<p align="center">
  <img src="../images/amadeus-l-banner.png" alt="Amadeus-L v3.7.1: Открытый ИИ-компаньон и помощник для ПК с модульным Live2D и системой образов" width="100%" />
</p>

<p align="center">
  <a href="../../README.md">English</a> &middot;
  <a href="README.ja.md">日本語</a> &middot;
  <a href="README.zh-CN.md">简体中文</a> &middot;
  <a href="README.ko.md">한국어</a> &middot;
  <a href="README.ms.md">Bahasa Melayu</a> &middot;
  <a href="README.es.md">Español</a> &middot;
  <a href="README.pt-BR.md">Português (BR)</a> &middot;
  <strong>Русский</strong>
</p>

<p align="center">
  <a href="https://cmh95209.github.io/Amadeus-L/ru/"><img src="https://img.shields.io/badge/Website-Amadeus--L-e89624?style=flat-square" alt="Website" /></a>
  <a href="https://github.com/cmh95209/Amadeus-L/releases/latest"><img src="https://img.shields.io/badge/Release-v3.7.1-2ea043?style=flat-square" alt="Latest Release v3.7.1" /></a>
  <a href="https://discord.gg/qSYmSYkpuA"><img src="https://img.shields.io/badge/Discord-Join%20Server-5865F2?style=flat-square&logo=discord&logoColor=white" alt="Discord" /></a>
  <a href="https://www.reddit.com/r/AmadeusProject/"><img src="https://img.shields.io/badge/Reddit-r%2FAmadeusProject-FF4500?style=flat-square&logo=reddit&logoColor=white" alt="Reddit" /></a>
  <a href="../../LICENSE"><img src="https://img.shields.io/badge/License-AGPL--3.0-blue?style=flat-square" alt="License AGPL-3.0" /></a>
</p>

# Amadeus-L: Открытый ИИ-компаньон и помощник для ПК (Steins;Gate 0)

> **Бесплатный открытый ИИ-компаньон и помощник для Windows, macOS и Linux.** Общайтесь, обсуждайте идеи, читайте PDF, ищите в интернете, смотрите YouTube вместе или просто отдыхайте с выразительным Live2D ИИ, который действительно вас помнит.

Большинство приложений-компаньонов это поверхностные ролевые обёртки со статичной картинкой, слабой памятью и ежемесячной подпиской. **Amadeus-L** спроектирован так, чтобы превзойти известные приложения-компаньоны и чаты в реальных повседневных возможностях и глубине, оставаясь бесплатным, приватным и полностью под вашим контролем.

Её характер и манера речи бережно воссозданы по *Steins;Gate 0* (это самостоятельный персонаж, отличный от Макисэ Курису), привнося умного, остроумного и по-настоящему полезного ИИ-собеседника на ваш ПК, даже если вы не смотрели аниме. Я разрабатываю и использую это приложение каждый день.

<p align="center">
  <img src="../images/live2d-outfits-showcase.png" alt="Модульная система образов Live2D в Amadeus-L: рождественский Holly in Merlot, застёгнутый халат, расстёгнутый халат и коричневая куртка" width="100%" />
</p>

<table>
  <tr>
    <td align="center" width="33%">
      <img src="../images/screenshot-holly-outfit.png" alt="Amadeus-L в рождественском образе Holly in Merlot v3.7.1, двуязычный диалог и её мимолётные мысли" /><br />
      <sub><strong>Live2D и Её Мысли</strong></sub>
    </td>
    <td align="center" width="33%">
      <img src="../images/screenshot-touch-menu.png" alt="Расстёгнутый халат с меню касаний и естественной реакцией" /><br />
      <sub><strong>Меню касаний и естественные реакции</strong></sub>
    </td>
    <td align="center" width="33%">
      <img src="../images/screenshot-youtube-docs.png" alt="Коричневая куртка с YouTube Watch Memory, чтением PDF и указанием источников" /><br />
      <sub><strong>YouTube Watch Memory и стол с PDF</strong></sub>
    </td>
  </tr>
</table>

<details>
<summary><h2>Быстрая установка (Windows &middot; macOS &middot; Linux)</h2></summary>

Единый установщик автоматически настраивает Live2D-интерфейс, голос GPT-SoVITS, собственный движок локальной памяти, `yt-dlp` для просмотра YouTube и опциональный локальный ИИ (`llama.cpp`) внутри одной папки.

### Windows (10 / 11)

Скачайте и дважды кликните [**Install Amadeus.bat**](https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/Install%20Amadeus.bat) или вставьте эту команду в PowerShell:

```powershell
Set-ExecutionPolicy -Scope Process Bypass; irm "https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/scripts/install_windows.ps1" -OutFile "$HOME\Downloads\install_windows.ps1"; & "$HOME\Downloads\install_windows.ps1"
```

### macOS (Apple Silicon и Intel, без `sudo`)

```bash
curl -fsSL https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/scripts/install_macos.sh -o install_macos.sh && bash install_macos.sh
```

### Linux (Ubuntu 22.04 / 24.04 и Debian 12, без `sudo`)

```bash
wget -O install_linux.sh https://raw.githubusercontent.com/cmh95209/Amadeus-L/main/scripts/install_linux.sh && bash install_linux.sh
```

**Советы по установке:**
- **Windows SmartScreen / Антивирус:** Нажмите **Подробнее → Выполнить в любом случае** для `Install Amadeus.bat` или выполните команду PowerShell выше.
- **Своя папка:** Добавьте `-InstallDir "D:\Amadeus"` к команде PowerShell.
- **Запуск и обновление:** Запускайте `start_windows.bat` (`start_macos.command` на macOS, `start_linux.sh` на Linux). Обновляйтесь через **Настройки → Система** или `Update Amadeus.bat` (ваши локальные правки автоматически сохраняются в `my-edits`).
- **Облако или свой сервер:** Откройте **Настройки → Подключение**, выберите провайдера или локальный сервер, нажмите **Проверить** и сохраните.
- **Фиксированные версии и ручная установка:** Установщики для конкретных версий лежат на каждом [GitHub Release](https://github.com/cmh95209/Amadeus-L/releases); пошаговое руководство находится в [docs/manual-installation.md](../manual-installation.md).

</details>

## Amadeus-L вкратце

| Раздел | Подробности |
|---|---|
| **Категория** | Открытый ИИ-компаньон и помощник для ПК (*Steins;Gate 0* Амадеус, подходит даже без знания аниме) |
| **Платформы** | Windows 10/11, macOS (Apple Silicon и Intel), Linux (Ubuntu 22.04/24.04, Debian 12) |
| **Офлайн ИИ** | Встроенная Gemma 4 через `llama.cpp` (GPU от 6 ГБ или Apple Silicon от 16 ГБ ОЗУ), а также Ollama, LM Studio, vLLM, Basalt, Strata |
| **Облако и вход** | Google Gemini и Vertex AI (нативный API), OpenRouter, OpenAI, вход ChatGPT Plus/Pro, DeepSeek, Groq |
| **Движок памяти** | 12-слойная локальная память + гибридный семантический поиск + опциональная локальная проверка файлов ([подробнее](https://cmh95209.github.io/Amadeus-L/memory/)) |
| **Аватар и голос** | Модульный Live2D (4 образа, 34+ анимации) + локальный нейроголос GPT-SoVITS на 5 языках, интерфейс на 17 |
| **Повседневные задачи** | YouTube Watch Memory, рабочий стол для PDF/Word/фото/видео, Галерея по месяцам, семантический поиск, веб-поиск с источниками и погода |
| **Приватность и лицензия** | 100% локальное хранение в SQLite (приватный доступ со смартфона через Tailscale); бесплатно под GNU AGPL-3.0 |

## Почему Amadeus-L превосходит обычные компаньоны и чат-приложения

- **Собственный 12-слойный движок локальной памяти и эмбеддингов:** Построен специально для долгих ежедневных бесед, а не как типовая обёртка над RAG. Наш локальный конвейер эмбеддингов обеспечивает гибридный поиск (слова + смысл) между всеми вкладками чата, многоязычный поиск, подбор файлов и эмоциональные сигналы ответа. Фоновые скользящие сводки, затухающее краткосрочное настроение, открытые заботы о вас и опциональная локальная модель решений, проверяющая, какое именно старое фото или PDF вы имели в виду, работают в кэш-оптимизированной структуре промпта.
- **Модульный Live2D-аватар и система образов:** Сменные Live2D-модели и четыре образа, включая рождественское пальто **Holly in Merlot** из v3.7.1 (нажмите на помпон на шапке, и он забавно подпрыгнет!), расстёгнутый халат, застёгнутый халат и коричневую куртку. Когда вы меняете ей образ в Настройках, она замечает это и естественно комментирует свой наряд. Два стиля освещения, настройка румянца, опциональные 8K-текстуры, более 34 анимаций с синхронизацией по голосу, прямые касания и меню касаний. Альтернативная и классическая модели Live2D по-прежнему доступны в Настройках.
- **Возможности полноценного чат-приложения на её рабочем столе:** Вставьте ссылку на YouTube, и она посмотрит видео, сохранив заметки Watch Memory на всю беседу. Кладите фото, PDF, документы Word или видео на рабочий стол, просматривайте всё в помесячной Галерее, ищите по всем чатам по точному слову или по смыслу, раскладывайте беседы по группам и архиву и пользуйтесь живым веб-поиском (с объяснением причины поиска и списком источников) или погодой в реальном времени.
- **Её мимолётные мысли и видимые рассуждения модели:** После каждого ответа у неё мелькает короткая личная мысль. Показать её вам или оставить закрытой решает она сама (можно попросить, но она всё равно может отказаться). Также можно включить сводку рассуждений модели, включая уровни рассуждения при входе через ChatGPT.
- **Живой голос на 5 языках, интерфейс на 17:** Она сначала формулирует реплику на естественном японском, а затем в том же ходе переводит её на язык вашего интерфейса. GPT-SoVITS озвучивает её локально на японском (по умолчанию), английском, мандаринском, кантонском или корейском.
- **Встроенный офлайн-ИИ или любая передовая модель:** Запускайте Gemma 4 полностью офлайн в один клик (`llama.cpp`, видеокарта от 6 ГБ или Apple Silicon от 16 ГБ) с настройкой размера контекста в Настройках, либо подключайте Ollama, LM Studio, Basalt, Strata, vLLM, Google Gemini, Vertex AI, OpenRouter, OpenAI, DeepSeek, Groq или аккаунт ChatGPT Plus/Pro. Каждое подключение хранит свои модели и лимит контекста.
- **Приватность и полный контроль:** Все чаты, воспоминания и файлы остаются на вашем компьютере. Включены приватный доступ со смартфона через Tailscale, загрузка и выгрузка голоса, памяти и моделей на время сессии и надёжное обновление в один клик.

## Как работают диалог и голос

Амадеус разделяет то, что произносит вслух, и то, что вы читаете. Даже если вы общаетесь по-русски, по-английски или по-малайски, она сначала пишет реплику на естественном японском для цельности голоса и памяти, а затем переводит её на ваш язык.

```text
Ваше сообщение --> LLM --> Естественный японский --> GPT-SoVITS --> Голос (JA / EN / ZH / YUE / KO)
                       \-> Ваш язык              --> WebUI (17 языков)
```

## Что дальше

Каждый релиз проверяется и на локальных видеокартах 6 ГБ, и на облачных моделях. Полная история версий находится в [docs/latest-features.md](../latest-features.md) и [docs/changelog.md](../changelog.md).

- **Внутренняя жизнь между чатами:** Личный дневник и периодические отклики, чтобы её жизнь продолжалась, даже когда вкладка закрыта.
- **Живой аватар:** Более богатые движения Live2D и естественная режиссура анимаций.
- **Общий рабочий стол и понимание экрана:** Более умная связь между чатами и режим плавающего компаньона поверх окон.
- **Смартфон и AR-очки:** Мобильное приложение-компаньон и поддержка AR-очков Rokid (прототип в работе).
- **Усиленные веб-инструменты и агенты:** Более качественное чтение веба и практические сценарии без потери характера.

## Документация и лицензия

| Руководство | Содержание |
|---|---|
| [docs/latest-features.md](../latest-features.md) | Полный список возможностей до v3.7.1 |
| [docs/using-amadeus.md](../using-amadeus.md) | Повседневное управление, образы, меню касаний и рабочий стол |
| [docs/manual-installation.md](../manual-installation.md) | Пошаговая ручная установка и решение проблем |
| [docs/remote-access.md](../remote-access.md) | Приватный доступ со смартфона через Tailscale |
| [docs/long-term-memory.md](../long-term-memory.md) | Как устроены локальная память и система воспоминаний |
| [docs/architecture.md](../architecture.md) | Структура кода, службы и порты |
| [docs/common-issues.md](../common-issues.md) | Типовые исправления для GPU, голоса и локальных серверов |
| [docs/changelog.md](../changelog.md) | Подробный список изменений по версиям |
| [Гид по Амадеус из Steins;Gate 0](https://cmh95209.github.io/Amadeus-L/steins-gate-amadeus/) | Что такое Амадеус в Steins;Gate 0, чем она отличается от Макисэ Курису и как Amadeus-L воссоздаёт её |
| [Сравнение проектов Amadeus и ИИ-компаньонов](https://cmh95209.github.io/Amadeus-L/compare/) | Сравнение Amadeus-L с другими проектами Steins;Gate на GitHub, Open-LLM-VTuber, SillyTavern и Jan |
| [Долговременная локальная память](https://cmh95209.github.io/Amadeus-L/memory/) | Почему Amadeus-L помнит месяцы общения, документы, видео с YouTube и доверие приватно на вашем ПК |
| [Руководство по железу и установке](https://cmh95209.github.io/Amadeus-L/guide/) | Требования к GPU/ОЗУ и выбор между локальным и облачным ИИ |

**Лицензия:** Amadeus-L это свободное программное обеспечение с открытым исходным кодом под лицензией [GNU AGPL-3.0-or-later](../../LICENSE) с исключением раздела 7 для Live2D Cubism SDK (см. [NOTICE](../../NOTICE) и [docs/license.md](../license.md)). Создано как независимое продолжение оригинального проекта Amadeus от reflectors02. Интеллектуальные права на персонажей *Steins;Gate* и *Steins;Gate 0* принадлежат MAGES Inc. и соответствующим правообладателям; проект предназначен исключительно для личного некоммерческого использования.
