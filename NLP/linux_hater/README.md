# Linux vs Windows Agent

Учебный агент на Python: собственный `Orchestrator` + инструменты `@tool` + DeepSeek API.
Агент проверяет заявления о Linux через Wikipedia/MediaWiki API, а затем ищет материалы о Windows в Wikipedia.

## Запуск

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# добавьте DEEPSEEK_API_KEY в .env
python -m src.main
```

## Как устроено

- `src/tools.py` — инструменты LangChain `@tool`, MediaWiki API и проверка ссылок.
- `src/orchestrator.py` — собственный цикл tool-calling с лимитом шагов, журналом и ограничением повторных вызовов.
- `src/main.py` — CLI.
- Модель DeepSeek вызывается через OpenAI-совместимый API.

Модель может выбирать инструменты, но приложение жёстко ограничивает чтение ссылок доменами Wikipedia и не выполняет произвольные URL.
Результат поиска в Википедии не считается окончательным доказательством ложности: агент должен говорить «не нашёл подтверждения», если это всё, что установлено.

## Переменные окружения

- `DEEPSEEK_API_KEY` — обязательный API-ключ.
- `DEEPSEEK_MODEL` — по умолчанию `deepseek-chat`; при необходимости замените на актуальную модель, доступную вашему аккаунту.
- `MAX_STEPS` — максимум циклов оркестратора (по умолчанию 8).
- `MAX_TOOL_CALLS` — максимум выполнений инструментов за запрос (по умолчанию 10).
- `MAX_HISTORY_MESSAGES` — максимум сообщений истории, отправляемых модели за один запрос (по умолчанию 32). Начальные инструкции и последний полный раунд с ответами инструментов сохраняются.
