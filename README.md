# Наблюдаемость агента в Langfuse

Сервис из урока по метрикам и деплою: граф с паузой (`interrupt`), стрим и resume. Промпты, золотые сеты и прогоны смотрят в [Langfuse](https://langfuse.com). Клиент модели тот же, что в уроке:

```python
OpenAI(api_key=GIGACHAT_KEY, base_url="https://foundation-models.api.cloud.ru/v1")
```

По умолчанию модель урока `GigaChat/GigaChat-3-Pro`. Для сравнения на том же каталоге, где есть function calling:

- `GigaChat/GigaChat-3-Pro` — модель из `llm_call` и судья
- `ai-sage/GigaChat3-10B-A1.8B`
- `ai-sage/GigaChat3.5-432B-A28B`

Токенизатор `ai-sage/GigaChat3.5-432B-A28B-Reasoning` из ноутбука по API не вызывается.

Судья всегда отвечает моделью урока, даже если агент шёл другой. Оценка `answer_quality`: `0`, `0.5` или `1`.

## Ключи

```bash
cp .env.example .env
```

Свои ключи в `.env`, в git их нет.

- `GIGACHAT_KEY` — ключ cloud.ru
- `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL` — проект Langfuse. Для облака EU это `https://cloud.langfuse.com`
- `LESSON_API_TOKEN` — токен, который Langfuse и `lesson.ps1` передают сервису. Пока переменная пустая, локальные `/stream` и `/resume` открыты
- `LESSON_BASE_URL` — адрес уже запущенного сервиса для `lesson.ps1`. Свой компьютер: `http://127.0.0.1:8000`. Чужой сервис с префиксом `/bench`: `https://<ваш-сервис>/bench`
- `LANGFUSE_WEBHOOK_SECRET` — секрет подписи `x-langfuse-signature`, если в датасете включена подпись вебхука

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

Без ключа модели:

```bash
set USE_STUB=1
python experiment.py
```

Заглушка не ходит в GigaChat. На тональности она повторяет ответы из ноутбука, F1 остаётся 0.84. На графе с паузой финальный текст повторяет запрос и реплику человека, чтобы проверка фраз была выполнима.

## Что нажать в Langfuse

### 1. Соединение с моделью

Project Settings → LLM Connections → адаптер OpenAI.

- API key: ключ cloud.ru
- Base URL: `https://foundation-models.api.cloud.ru/v1`
- Default models выключить
- Custom models: три id выше

Этим соединением Langfuse сам вызывает один промпт в Playground и в Prompt Experiment. До вашего компьютера он не ходит.

### 2. Промпты и золотые сеты

```bash
python seed.py
```

Скрипт создаёт промпты `hitl-need`, `cot`, `discriminator`, `generator`, `sentiment`, `answer-quality` с меткой `production` и два датасета. Повторный запуск не дублирует уже загруженные элементы.

Те же сеты лежат в CSV, их можно залить руками: Datasets → Upload CSV, колонки `input`, `expected_output`, `metadata`.

- `datasets/sentiment-lesson.csv` — 19 фраз урока, эталон `true` или `false`
- `datasets/hitl-lesson.csv` — дырявые и полные запросы. В эталоне `should_clarify`, готовая реплика человека и фразы, которые должны оказаться в финале

В `input` есть и `user_input`, и `user_query`: граф читает первое, промпт уточнения — второе. Для prompt experiment ключи должны совпадать с `{{переменными}}` промпта.

### 3. Один узел

Prompts → `hitl-need` → Playground. Подставьте `user_query`, выберите модель из списка и нажмите Submit. Так проверяется только вопрос «нужно ли уточнение», не весь граф.

Datasets → `sentiment-lesson` → Run experiment → via User Interface. Выберите промпт `sentiment` и модель. Повторите с другой моделью: на экране экспериментов прогоны сравниваются.

Судья для таких прогонов заводится в Langfuse, а не в сервисе. Evaluators → New evaluator → LLM-as-a-Judge. Вставьте текст из `prompts/answer_quality.txt`. Тип оценки Numeric, имя `answer_quality`. Переменные `{{input}}` и `{{output}}`. Модель судьи — `GigaChat/GigaChat-3-Pro`. Привяжите его к prompt experiment.

Правило на все живые следы не включайте. Готовый ответ сервиса уже получает `answer_quality` из кода, вторая оценка на тот же финал не нужна.

Для тональности можно добавить code evaluator: точное совпадение ответа с `expected_output`. Precision, recall и F1 по всему прогону считает `experiment.py`, Langfuse хранит их как scores прогона.

### 4. Весь граф

Langfuse Cloud не открывает `localhost`. Пока сервис на вашей машине, паузу вызывают так:

```bash
uvicorn app:app --port 8000
```

```bash
curl -X POST http://127.0.0.1:8000/stream -H "Content-Type: application/json" -d "{\"user_input\":\"Напиши сказку\",\"reflector_cycles\":1,\"thread_id\":\"letter-1\",\"model\":\"GigaChat/GigaChat-3-Pro\"}"
```

С своего компьютера тот же вызов делает `lesson.ps1`. Он читает `LESSON_BASE_URL` и `LESSON_API_TOKEN` из `.env` рядом со скриптом. Ключи в репозиторий не кладутся.

```powershell
powershell -ExecutionPolicy Bypass -File .\lesson.ps1 "Напиши сказку"
powershell -ExecutionPolicy Bypass -File .\lesson.ps1 -Resume -Thread my-1 "Про гнома Гигасика, который побеждает мировое зло"
```

Свой тред: `-Thread story-2`. Другая модель: `-Model ai-sage/GigaChat3-10B-A1.8B`.

В потоке NDJSON придёт `__interrupt__` с вопросом. Продолжение:

```bash
curl -X POST http://127.0.0.1:8000/resume -H "Content-Type: application/json" -d "{\"thread_id\":\"letter-1\",\"answer\":\"Про гнома Гигасика, который побеждает мировое зло\"}"
```

Последняя строка успешного ответа:

```json
{"done": true, "final_answer": "...", "answer_quality": 1, "judge_comment": "..."}
```

`model` можно сменить на любой id из списка. Нет поля — берётся модель урока. `reflector_cycles` в бенчмарке равен 1. Temperature живого сервиса равна 0, как в уроке.

Чтобы дёргать тот же граф из Playground, сервис должен быть доступен по публичному https. Второе LLM connection:

- Base URL: `https://<ваш-сервис>/v1`
- API key: значение `LESSON_API_TOKEN`
- Custom models: те же три id GigaChat

Поле `model` из Playground уходит во все узлы этого прогона. В GigaChat сервис ходит уже своим `GIGACHAT_KEY`.

Диалог без мока tool call:

1. Одно сообщение пользователя и Submit.
2. Если граф остановился, в ответе вопрос и последняя строка `thread_id: ...`.
3. Добавьте этот текст как сообщение ассистента и следом своё сообщение с настоящим ответом.
4. Второй Submit продолжает тот же тред.

Оба шага попадают в одну сессию Langfuse: `session_id` равен `thread_id`. Корень следа называется `hitl-service`. На завершающем шаге у него полный вход и `final_answer`. Узлы графа и вызовы модели вложены внутрь. Время и токены смотрите на генерациях. Время человека остаётся между двумя запросами, а не внутри вызова модели.

Перезапуск процесса забывает незакрытые паузы: чекпоинтер в памяти.

### 5. Бенчмарк из датасета

На датасете: Run experiment → via Webhook. URL: `https://<ваш-сервис>/experiment`.

Тело по умолчанию:

```json
{"model": "all"}
```

Сервис сразу отвечает `2xx` и в фоне прогоняет датасет. `all` запускает отдельный experiment на каждую модель из списка. Одна модель в `payload` запускает только её. Сервер uvicorn должен оставаться запущенным.

Для `hitl-lesson` реплика человека берётся из эталона: в пакетном прогоне никто не сидит у экрана. Живой диалог в Playground этой репликой не подменяется.

На прогон пишутся `asked_correctly`, `final_ok`, `answer_quality`, а на весь прогон `precision`, `recall`, `f1`, `pass_at_1`, `mean_answer_quality`, `schema_errors`. Успех для pass@1: верная пауза и все обязательные фразы. Формула урока при одном запуске: `1`, если пример успешен, и `0`, если нет. Если модель не вернула `tool_calls`, падает этот пример, остальные идут дальше.

`sentiment-lesson` на том же вебхуке считает точность тональности без судьи.

Локально, когда ключи Langfuse и GigaChat уже лежат в `.env`:

```bash
python experiment.py
```

Без ключей Langfuse команда печатает метрики заглушки и ничего не отправляет.
