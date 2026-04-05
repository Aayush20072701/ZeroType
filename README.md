# ZeroType

ZeroType is a student-first local planner that turns natural language commands into structured tasks, reminders, notes, and next-step suggestions.

## What It Does

- Add tasks with deadlines and categories
- View tasks by `today`, `tomorrow`, `this_week`, `academic`, and `reminders`
- Detect same-time task conflicts and keep both tasks
- Mark tasks complete and show visible history
- Save notes and show them in the dashboard
- Provide a morning briefing and next-step suggestion
- Support browser voice input plus typed-command fallback for demo safety
- Draft business actions for email and report workflows
- Require approve/reject confirmation before dispatch
- Log every draft, approval, rejection, and dispatch event
- Dispatch approved business actions locally or to n8n via webhook

## Project Structure

- [generate_data.py](f:/ZeroType/generate_data.py): builds the JSONL fine-tuning dataset
- [finetune_oumi.py](f:/ZeroType/finetune_oumi.py): Oumi-based training notes and fallback Python trainer
- [pipeline.py](f:/ZeroType/pipeline.py): planner logic, SQLite storage, fallback intent parsing, optional SLM loading
- [app.py](f:/ZeroType/app.py): Flask UI and dashboard
- [zerotype-adapter](f:/ZeroType/zerotype-adapter): LoRA adapter trained in Colab

## Demo Mode

The live hackathon demo is designed to run fast on a laptop.

- Primary path: fallback parser in [pipeline.py](f:/ZeroType/pipeline.py)
- Optional ML path: Colab-trained adapter in [zerotype-adapter](f:/ZeroType/zerotype-adapter)
- Recommended demo command:

```powershell
& f:\ZeroType\.venv310\Scripts\Activate.ps1
python app.py
```

Then open `http://localhost:5000`.

## Business Agent Mode

ZeroType now includes an n8n-ready business agent layer on top of the student planner.

- Typed or spoken commands like `Email Priya about tomorrow's client review` create approval drafts
- Commands like `Prepare a weekly report for leadership` generate report drafts with a local preview
- Approving a draft sends it through the configured dispatcher path
- Rejecting a draft closes it without execution

If you want real n8n dispatch, set the webhook before launching:

```powershell
$env:ZEROTYPE_DB_PATH="$pwd\\zerotype-business-demo.db"
$env:ZEROTYPE_N8N_WEBHOOK_URL="https://your-n8n-host/webhook/zerotype-business"
python app.py
```

If `ZEROTYPE_N8N_WEBHOOK_URL` is not set, ZeroType uses local dispatcher mode for safe demos.
You can also set `ZEROTYPE_DB_PATH` alone if you want a separate SQLite file outside the default synced workspace database.

For direct SMTP email delivery instead of n8n:

```powershell
$env:ZEROTYPE_DB_PATH="$pwd\\zerotype-business-demo.db"
$env:ZEROTYPE_DELIVERY_MODE="smtp"
$env:ZEROTYPE_SMTP_HOST="smtp.gmail.com"
$env:ZEROTYPE_SMTP_PORT="465"
$env:ZEROTYPE_SMTP_USER="your@email.com"
$env:ZEROTYPE_SMTP_PASSWORD="app-password"
$env:ZEROTYPE_SMTP_FROM="your@email.com"
python app.py
```

Notes:
- Save contacts in the UI so names like `Priya` resolve to real addresses.
- Delivery state is now tracked per draft (`draft`, `approved`, `dispatching`, `sent`, `failed`, `resolution_required`, `executed_local`).
- Failed or unresolved drafts can be retried after configuration or contact fixes.

## Recommended Demo Script

1. `morning briefing`
2. `add task submit ML report by Friday 11 PM`
3. `remind me to join the lab at 4 PM`
4. `add note project demo in room 204`
5. `what are my tasks for Friday`
6. `what should I focus on next`
7. `mark complete submit ML report`

## ML Story

- Dataset generated locally from task-planning examples
- LoRA fine-tuning completed on Colab against `Qwen/Qwen2.5-3B-Instruct`
- Final adapter saved in [zerotype-adapter](f:/ZeroType/zerotype-adapter)
- Live demo uses the fast local planner path for reliability on low-resource hardware

## Notes

- Browser speech recognition is used for the web demo because it is the most stable live interface on this laptop.
- The backend still supports a local speech/model architecture path in [pipeline.py](f:/ZeroType/pipeline.py), but the hackathon-safe mode is the local fallback planner.
