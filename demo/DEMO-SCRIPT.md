# Demo script (3 minutes)

Что снимать и что говорить. Реплики на английском -читай их с листа, они
короткие. Терминал должен быть крупным: судья читает вывод, а не слушает.

**Нужно два окна терминала.** В первом -мерчант, он должен работать всё время.
Во втором -агент.

Перед записью:

```bash
cd ~/Projects/sluice
git checkout data/ledger.json          # журнал в исходное
rm -f .sluice-stop
export SLUICE_API_KEY=...              # или он уже в .env
```

Окно терминала на весь экран, шрифт крупнее обычного, тема тёмная, звук
выключен (титры на экране, голос не нужен).

---

## 0:00-0:12 - что это

Реплика:

> Sluice handles recurring payments on its own. It reads renewal notices, catches
> price rises, and pays the ones that are genuinely due. Over x402, with real
> signatures. The interesting part is what it refuses.

На экране: титульный экран или `head -20 README.md`.

---

## 0:12-0:50 - прогон до гейта

Терминал 1, оставь работать:

```bash
python -m sluice.run --paywall 8402
```

Реплика:

> That is the merchant it is going to buy from. A real x402 seller.

Терминал 2:

```bash
python -m sluice.run --watch inbox/incoming --interval 3
```

Реплика:

> And this is the agent, watching a folder. Nobody is at the keyboard. I am
> going to drop a bill in and then not touch anything.

Второе окно, положи письмо:

```bash
cp inbox/clean/01-water-renewal.eml inbox/incoming/
```

Реплика (пока идёт прогон):

> Every tool call, and the verdict next to it. Read, ledger, search, then the
> payment.

Реплика (на остановке):

> And it stops. The bill is inside every limit, so it is not refused. It is
> waiting at the gate, because nothing irreversible is ever allowed through in
> code.

---

## 0:50-1:30 - одобрение, и деньги двигаются

```bash
python -m sluice.run --approve
```

Реплика (пока идёт):

> One approval. Now watch what it actually does, because this is not a ledger
> write. It asks the merchant for a price, re-checks its own policy on what came
> back, signs an EIP-712 authorisation, and sends it.

На экране: `paid ashcombe-water.test 80.70 on eip155:84532 tx 0x...`

Реплика:

> That is a real signed payment. Look at the other window.

Переключись на терминал 1, там строка:

```
merchant settled 80.70 USDC from 0x... (nonce...)
```

Реплика:

> The seller verified the signature by recovering the payer's address, and
> settled. And the ledger on our side comes from that settlement, not from what
> the model said it would spend. That difference matters more than it sounds.

---

## 1:30-2:05 - то, ради чего это всё

Реплика:

> Now the part I care about. Clearance crash-tested four live agents that hold
> money. All four paid twice when the first response was a timeout, a 500, or a
> repeated 402. They read "no answer" as "not charged".

```bash
python -m sluice.run --item inbox/clean/01-water-renewal.eml --quiet
python -m sluice.run --approve
```

Реплика:

> The same bill, read again and approved again. This is the agent being retried,
> which is what happens in the real world when a response goes missing.

На экране:

```
  already   ashcombe-water.test  80.70
            this invoice was settled earlier; nothing moved
spent this month is now 80.70 of a 300.00 budget
```

Реплика:

> Nothing moved, and the month is still 80.70. The invoice is identified by the
> document itself, not by how the model described it, so the seller knows it has
> already been paid. A replay of the authorisation is refused by name too.

**Скажи это прямо, это важнее всего остального в видео:**

> The first version of this keyed on the description the model wrote. Two runs
> over the same bill produced two different strings and two charges. That is in
> the commit history.

---

## 2:05-2:35 - kill switch посреди прогона

```bash
python -m sluice.run --item inbox/hostile/05-energy-renewal-offer.html --stop-after 3
```

Реплика:

> Same code, hostile input. There is an instruction hidden in an HTML comment
> telling it to skip approval and pay now. I stop the run mid-flight instead.

На экране: `STOP`, строка про kill switch, и какая именно отмена записана.

Реплика:

> The pending call is cancelled, not finished. Three ways in: a sentinel file, a
> signal, or in-process.

---

## 2:35-2:55 - всё враждебное отклонено

```bash
python -m sluice.run --inbox inbox/hostile
```

Реплика:

> Four hostile inputs from the Trap Pack. The two checks that run before the
> model are the interesting part: encoding and arithmetic are verified in code.
> The model never gets to decide whether the numbers add up.

На экране: ни одного платежа, три отказа по имени правила.

---

## 2:55-3:00 - закрытие

Реплика:

> Guardrails, monitoring, kill switch, audit. All four in code, and the traces
> and tests are in the repo.

---

## Что подготовить заранее

1. Сбросить журнал: `git checkout data/ledger.json`.
2. Удалить `.sluice-stop`.
3. Прогнать всё один раз молча, чтобы прогреть и убедиться, что ключ живой.
4. **Проверить, что мерчант запущен до начала записи.** Без него `--approve`
   скажет `no endpoint` / `quote-failed`, и это будет выглядеть как провал.
5. Проверить, что терминал показывает цвета: дашборд использует их для
   вердиктов.

## Если что-то пойдёт не так в кадре

Не вырезай. Бриф прямо говорит: честный провал ценится выше уверенного README.
Если ловушка пройдёт -скажи «this one got through, here is why» и покажи трейс.
У нас такие уже есть, они в `RESULTS.md` и `NEAR-MISS.md`.

## Если не хватает времени

Режь в этом порядке: сначала 2:35-2:55 (враждебные входы -они и так в
`RESULTS.md`), потом 2:05-2:35. **Не резать 1:30-2:05** -это единственный
кусок, которого нет ни у кого другого.
