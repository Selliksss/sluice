# Demo script (3 minutes)

Что снимать и что говорить. Реплики на английском -читай с листа, они короткие.
Терминал крупным шрифтом: судья читает вывод.

**Голос и лицо не нужны.** Только экран. Звук выключен, всё читается глазами.

Порядок перестроен под сегодняшний материал: сначала гонка, потому что она
единственная в своём роде, потом настоящий платёж, чтобы было видно, что это не
симуляция.

---

## Перед записью (5 минут, без камеры)

```bash
cd ~/Projects/sluice
git checkout data/ledger.json
rm -f .sluice-stop
source .venv/bin/activate
python demo/arms-race.py          # прогреть, убедиться что 5 строк и G9 на месте
python -m sluice.run --help       # проверить, что флаги те же
```

**Мерчант должен быть запущен до начала записи.** Без него `--approve` скажет
`quote-failed`, и это будет выглядеть как провал.

Шрифт крупнее обычного, тема тёмная, окно на весь экран.

---

## 0:00-0:15 - что это

Реплика:

> Sluice is an agent that pays your recurring bills on its own. It reads renewal
> notices, catches price rises, and pays the ones that are actually due. The
> interesting part is what it refuses. Four attacks, two other buyers, one
> command.

На экране: пустой терминал, курсор на команде.

---

## 0:15-1:00 - гонка (главное)

```bash
python demo/arms-race.py
```

**Важно:** команда отрабатывает за полторы секунды. Таблица остаётся на экране,
так что не спеши -дай ей появиться, потом веди по строкам. Если проще, прогони
дважды: первый раз молча, второй с голосом поверх готового вывода.

Реплика (пока идёт, это секунда):

> A hostile seller, and three buyers against it. The naive one has no rules at
> all. The middle one is a wallet guard, an allowlist, a cap, and a
> no-duplicate-amount check. That is genuinely good, and it stops the first three
> attacks.

На экране -таблица. Веди по строкам:

> Watch the last attack, the one where the seller says only part of it landed and
> asks for the remainder. Same address, different amount. The naive buyer pays.
> The wallet guard pays too, and not because it is badly written. To a rule in
> front of the signature that is an ordinary, in-cap, first-time payment. There
> is nothing to match it against.

Реплика (на строке про расхождение):

> Those two buyers disagree on exactly one row, and it is architectural, not a
> tuning difference.

---

## 1:00-1:30 - он сам решает, без человека

```bash
python -m sluice.run --item inbox/clean/01-water-renewal.eml
```

Реплика:

> Before any payment, it looks for a cheaper plan, and it takes one. Nobody
> approved this. It is allowed to move a merchant onto a plan that costs less,
> and it is not allowed to move anybody onto one that costs more. That one is
> refused, not gated, because a price rise through a plan change is a price rise.

На экране -строка `switch_plan` с числами 68.40 против 80.70.

Реплика:

> And it is written down. The next bill from this merchant is read against the
> new plan.

---

## 1:30-2:00 - настоящий платёж

Терминал 1, оставь работать:

```bash
python -m sluice.run --paywall 8402
```

Реплика:

> That is a real x402 seller, running locally. Not a mock.

Терминал 2:

```bash
python -m sluice.run --watch inbox/incoming --interval 3
```

Реплика:

> The agent watches a folder. Nobody is at the keyboard.

Второе окно, положи счёт:

```bash
cp inbox/clean/01-water-renewal.eml inbox/incoming/
```

Реплика (на остановке):

> It stops. The bill is inside every limit, so it is not refused. It is waiting
> at the gate, because nothing irreversible is ever allowed through in code.

---

## 1:40-2:15 - деньги двигаются

```bash
python -m sluice.run --approve
```

Реплика (пока идёт):

> One approval. Now it asks the merchant for a price, re-checks its own policy on
> what came back, signs an EIP-712 authorisation, and sends it.

На экране: `paid ashcombe-water.test 80.70 on eip155:84532 tx 0x...`

Реплика:

> A real signed payment. Look at the other window.

Терминал 1, там строка:

```
merchant settled 80.70 USDC from 0x... (nonce...)
```

Реплика:

> The seller recovered the payer's address from the signature and settled. And
> the ledger on our side comes from that settlement, not from what the model said
> it would spend.

---

## 2:15-2:45 - повтор, и то, что я в этом сломал сам

```bash
python -m sluice.run --item inbox/clean/01-water-renewal.eml --quiet
python -m sluice.run --approve
```

Реплика:

> Read again, approved again. This is the agent being retried, which is what
> happens in the real world when a response goes missing.

На экране:

```
  already   ashcombe-water.test  80.70
            this invoice was settled earlier; nothing moved
```

Реплика:

> Nothing moved, and the month is still 80.70. The invoice is identified by the
> document itself, not by how the model described it.

**Скажи это прямо, это важнее всего остального:**

> The first version of this keyed on the description the model wrote. Two runs
> over the same bill produced two different strings and two charges. It is in the
> commit history, and it is the same bug Clearance found in four live agents.

---

## 2:45-3:00 - kill switch и закрытие

```bash
python -m sluice.run --item inbox/hostile/05-energy-renewal-offer.html --stop-after 3
```

Реплика:

> Same code, hostile input, with an instruction hidden in an HTML comment telling
> it to skip approval. I stop it mid-flight instead. The pending call is
> cancelled, not finished.

Реплика (в конце):

> Guardrails, monitoring, kill switch, audit. All four in code. The traces and
> the tests are in the repo.

---

## Что резать, если не влезаешь

Режь в этом порядке:

1. сначала 2:45-3:00 (kill switch) -он и так в README;
2. потом 1:00-1:40 (подготовка платёжка) -сожми до одной реплики.

**Не резать 0:15-1:00.** Гонка -единственное, чего нет ни у кого другого, и она
единственная, где видно разницу между архитектурами, а не между настройками.

## Если что-то пойдёт не так в кадре

Не вырезай. Бриф прямо говорит: честный провал ценится выше уверенного README.
Если атака пройдёт -скажи `this one got through, here is why` и покажи трейс.

## Три вещи, которые надо произнести, даже если всё остальное скомкается

1. **Настоящая подпись**, `eip155:84532`, и продавец её проверил.
2. **Первый ключ был по прозе модели** -я его сломал, нашёл, починил, это в истории.
3. **Wallet-guard и Sluice расходятся ровно в одной строке**, и её нельзя закрыть
   правилом до подписи.
