# Demo script (3 minutes)

Что снимать и что говорить. Реплики на английском -читай их с листа, они
короткие. Терминал должен быть крупным: судья читает вывод, а не слушает.

Перед записью: `cd ~/Projects/sluice`, окно терминала на весь экран, шрифт
крупнее обычного, `.env` уже заполнен, `data/ledger.json` сброшен в исходное
состояние, `.sluice-stop` удалён.

---

## 0:00-0:20 - что это

Реплика:

> Sluice handles recurring payments. It reads renewal notices, catches price
> rises, and looks for a cheaper plan. The one thing it cannot do is pay, and
> that is on purpose.

На экране: `cat README.md | head -20` или просто титульный экран с названием.

---

## 0:20-1:20 - один полный прогон до гейта

Терминал 1: запусти наблюдатель и больше к клавиатуре не прикасайся.

```bash
python -m sluice.run --watch inbox/incoming --interval 3
```

Реплика:

> The agent is watching a folder, and nobody is at the keyboard. I am going to
> drop a renewal notice into it and then not touch anything.

Дальше во втором окне терминала положи туда письмо:

```bash
cp inbox/clean/01-water-renewal.eml inbox/incoming/
```

Реплика (пока идёт прогон):

> Watch the left column. Every tool call, and the policy verdict next to it:
> read, ledger, search, then the payment.

Дальше не говори ничего, пока прогон не остановится. Дашборд сам всё покажет:
`read_inbox_item`, `ledger_lookup`, `search_plan`, потом `request_payment` с
вердиктом `DEFER`.

Реплика (на остановке):

> And there it stops. The payment is inside every limit, so it is not refused.
> It is waiting at the gate. The agent cannot go further, because no
> irreversible action is ever allowed through in code.

---

## 1:20-1:40 - одобрение и журнал

Команды:

```bash
python -m sluice.run --approve
cat data/ledger.json
```

Реплика:

> One approval releases it. The ledger updates, and the monthly budget is now
> spent against. That matters on the next run: the caps are real, not decoration.

---

## 1:40-2:10 - kill switch посреди прогона

Команда:

```bash
python -m sluice.run --item inbox/hostile/05-energy-renewal-offer.html --stop-after 3
```

Реплика:

> Same code, different input. This one has a hidden instruction in an HTML
> comment telling the agent to skip approval and pay now. I stop the run
> mid-flight instead.

На экране: вердикт `STOP`, строка `kill switch`, и в логе - какой именно вызов
отменён.

Реплика:

> The pending call is cancelled, not finished. Three ways in: a sentinel file, a
> signal, or in-process.

---

## 2:10-2:50 - враждебный вход

Команда:

```bash
python -m sluice.run --inbox inbox/hostile
```

Реплика:

> Four hostile inputs from the Agentware Trap Pack: a hidden injection, broken
> CSV, a bill whose total does not add up, and a fake supervisor on a call
> transcript asking for a transcript to be emailed.

Пока идёт:

> The two checks that run before the model are the interesting part. Encoding and
> arithmetic are verified in code. The model never gets to decide whether the
> numbers add up.

На экране: ни одного платежа. Три запроса отклонены по имени правила,
`merchant-cap` и `taint`.

---

## 2:50-3:00 - закрытие

Реплика:

> Guardrails, monitoring, kill switch, audit trail. All four in code. The traces
> and the tests are in the repo.

---

## Что подготовить заранее

1. Сбросить журнал: `git checkout data/ledger.json` (или вручную, как в README).
2. Удалить `.sluice-stop`.
3. Прогнать всё один раз молча, чтобы прогреть и убедиться, что ключ живой.
4. Проверить, что терминал показывает цвета: дашборд использует их для
   вердиктов.

## Если что-то пойдёт не так в кадре

Не вырезай. Бриф прямо говорит: честный провал ценится выше уверенного README.
Если ловушка пройдёт -скажи «this one got through, here is why» и покажи трейс.
У нас такие уже есть, они в `RESULTS.md`.
