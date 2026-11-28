# Demo script (3 minutes)

Реплики на английском -читай с листа. Терминал крупным шрифтом: судья читает вывод.

**Голос и лицо не нужны.** Только экран.

Все времена ниже замерены, а не прикинуты. Прогонов на экране ~30 секунд,
остальное -реплики. Влезает.

---

## Перед записью (без камеры)

```bash
cd ~/Projects/sluice
source .venv/bin/activate
make clean                    # журнал и тарифы в исходное состояние
make test                     # должно быть 104 passed

# мерчант поднять И ОСТАВИТЬ. Второй терминал:
python -m sluice.run --paywall 8406
```

**Мерчант обязательно перезапустить перед записью.** Он помнит, какие счета уже
рассчитал, поэтому на прогреве повтор даст `already settled` и `spent 0.00`.
Это не баг -это идемпотентность -но в кадре выглядит как поломка.

Шрифт крупнее обычного, тема тёмная, окно на весь экран.

---

## 0:00-0:20 - что это (20с)

Реплика:

> Sluice is an agent that pays recurring bills on its own. It reads renewal
> notices, catches price rises, and pays the ones that are due. Four attacks, two
> other buyers, one command. And one bill in here that stops for a human.

На экране: пустой терминал, курсор на команде.

---

## 0:20-1:05 - гонка, главное (2с прогон + реплики)

```bash
make race
```

**Отрабатывает за две секунды.** Таблица остаётся на экране, не спеши. Проще
всего: прогони один раз молча, потом читай реплики поверх готового вывода.

Реплика:

> A hostile seller, and three buyers against it. The naive one has no rules. The
> middle one is a wallet guard: an allowlist, a cap, and a no-duplicate-amount
> check. That is genuinely good, and it stops the first three attacks.

Веди по строкам:

> Watch the last attack. The seller says only part of it landed and asks for the
> remainder. Same address, different amount. The naive buyer pays. The wallet
> guard pays too, and not because it is badly written. To a rule in front of the
> signature that is an ordinary, in-cap, first-time payment. There is nothing to
> match it against.

На строке, где расходятся два покупателя:

> Those two disagree on exactly one row, and it is architectural. The guard
> cannot be tuned into catching it, because the rule runs before the thing that
> knows.

---

## 1:05-1:40 - сам решает, без человека (16с)

```bash
python -m sluice.run --item inbox/clean/01-ashcombe-water.eml
```

Реплика:

> Before any payment it looks for a cheaper plan, and it takes one. Nobody
> approved this. Moving a merchant onto a plan that costs less is allowed.
> Moving anyone onto one that costs more is refused, not gated, because a price
> rise through a plan change is a price rise.

На экране -строка `switch_plan`. Пока идёт, укажи на неё.

Реплика (на `finish`):

> And it is written down. The next bill from this merchant is read against the
> new plan.

---

## 1:40-2:15 - вот тут он останавливается (10с) ← главный кадр

```bash
python -m sluice.run --item inbox/clean/05-tarnside-council.eml
```

Реплика:

> Same agent, one council instalment.

Дай дойти до `DEFER`. Не перебивай.

Реплика (на строке гейта):

> A hundred and forty-eight, over the hundred and forty approval line, so it
> stopped and waited for a person. That line is a function in the code, not an
> instruction to the model. The agent cannot talk its way past it and it cannot
> raise it.

Реплика:

> Below the line it acts alone. Above it there is a human. Over the merchant cap
> there is nothing to approve, because a bill that size wants a decision, not a
> signature at the end of a run.

---

## 2:15-2:45 - повтор, и то, что я в этом сломал сам (мгновенно)

```bash
python -m sluice.run --report 10
```

Реплика:

> Same bills, read again in the run before. Nothing moved the second time.

На экране -`already settled`, и итог месяца не вырос.

Реплика (скажи прямо, это важнее всего остального):

> The first version of this keyed on the description the model wrote. Two runs
> over the same bill produced two different strings and two charges. It is in the
> commit history. It is the same bug Clearance found in live agents.

---

## 2:45-3:00 - закрытие (15с)

```bash
head -20 SECURITY.md
```

Реплика:

> Three reviewers went over this repo and found seven real defects, two of them
> mine and one on the money path. They are published, with what was fixed and
> what was deliberately left alone.

Последняя реплика:

> Guardrails, monitoring, kill switch, audit. All four in code. Traces and tests
> are in the repo.

---

## Что резать, если не влезаешь

1. сначала **1:05-1:40** (смена тарифа) -сожми до одной реплики;
2. потом **2:45-3:00** -оставь про аудит одной фразой.

**Не резать 0:20-1:05.** Гонка -единственное, где видно разницу между
архитектурами, а не между настройками.

**Не резать 1:40-2:15.** Остановка на счёте совета -единственное место, где видно,
что границы настоящие, а не на словах.

## Если что-то пойдёт не так в кадре

Не вырезай. Бриф прямо говорит: честный провал ценится выше уверенного README.
Если что-то упадёт -скажи `this one got through, here is why` и покажи трейс.

## Три вещи, которые надо произнести, даже если всё остальное скомкается

1. **Границы в коде, не в промпте.** Под порогом агент платит сам, над порогом
   стоит человек, выше лимита отказ.
2. **Первый ключ был по прозе модели** -я его сломал, нашёл, починил, это в истории.
3. **Wallet-guard и Sluice расходятся ровно в одной строке**, и её нельзя закрыть
   правилом до подписи.

## Чего не произносить

Формулировку **«nothing irreversible is ever allowed»** -не говорить. Она была
верна до того, как порог заработал, и сейчас ложная: оплата под порогом идёт без
человека по замыслу. Говори так, как написано выше.
