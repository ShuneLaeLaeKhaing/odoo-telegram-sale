# Telegram Sale Quotation (Odoo 19)

The module `telegram_sale` turns an order message into a draft sale quotation, then lets you read that quotation's id and total.

## How it works

Odoo listens on `POST /telegram/webhook`. The body can be plain order JSON, or a normal Telegram update whose message text holds the order. The text is read line by line. Each line is a label, a colon, and a value:

```text
Customer Name: John Doe
Product Name: Odoo Custom Service
QTY: 2
Unit Price: 50
Note: Urgent delivery required
```

`Customer Name`, `Product Name`, `QTY`, and `Unit Price` are required. `Note` is optional. The same fields can be sent as JSON (`customer_name`, `product_name`, `quantity`, `unit_price`, `note`).

Odoo finds the customer by that exact name, or creates one. It does the same for the product, saved as a service with no taxes. It then creates a sale order in state `draft`. The salesperson and the creator are the internal user **Telegram** (`telegram_bot`). The form shows **Created from Telegram**, and the chatter says the quotation was created via Telegram. When the body is a Telegram update, the chatter also records the Telegram user and chat. The total is quantity times unit price.

There is no separate menu. Open **Sales**, then **Orders**, then **Quotations**.

`GET /api/sale_order/<id>` and `POST /api/sale_order` return only `id` and `amount_total`. Those two routes accept the header `X-Api-Key: telegram-demo-key`. The webhook accepts that same key, or the header `X-Telegram-Bot-Api-Secret-Token` when a live bot is connected. A missing or wrong key returns 401. An unknown order id returns 404.

## Install

Docker Compose is required. From this folder:

```sh
docker compose up -d db
docker compose run --rm web odoo -d telegram -i telegram_sale --without-demo=all --stop-after-init
docker compose up -d
```

Open http://localhost:8069

- Database: `telegram`
- Login: `admin`
- Password: `admin`

## Test on this computer

This does not need a bot or a public address.

```sh
curl -X POST http://localhost:8069/telegram/webhook \
  -H "Content-Type: application/json" \
  -H "X-Api-Key: telegram-demo-key" \
  -d '{"customer_name":"John Doe","product_name":"Odoo Custom Service","quantity":2,"unit_price":50.00,"note":"Urgent delivery required"}'
```

```json
{"sale_order_id": 1, "name": "S00001", "state": "draft", "amount_total": 100.0}
```

Refresh **Sales → Orders → Quotations**. Open that quotation and confirm the customer, the line, **Created from Telegram**, and the note in the chatter.

Read the total with the id from the response:

```sh
curl http://localhost:8069/api/sale_order/1 \
  -H "X-Api-Key: telegram-demo-key"
```

```json
{"id": 1, "amount_total": 100.0}
```

## Test with a Telegram bot

Telegram cannot call `localhost`. This uses [localhost.run](https://localhost.run/docs/), which prints a public HTTPS address and forwards it to Odoo on port 8069. ngrok is not used.

1. In BotFather, create a bot and copy its token.
2. Copy `.env-example` to `.env`. Set `TELEGRAM_BOT_TOKEN` to that token. Set `TELEGRAM_WEBHOOK_SECRET` to a secret you invent: 1 to 256 characters, only letters, numbers, `_`, and `-`. Telegram calls this `secret_token` on [setWebhook](https://core.telegram.org/bots/api#setwebhook) and sends it back as `X-Telegram-Bot-Api-Secret-Token`.
3. Load the secret into the container:

```sh
docker compose up -d
```

4. Keep this running. It prints an address such as `https://something.app.lhr.life`:

```sh
ssh -T -R 80:127.0.0.1:8069 nokey@localhost.run
```

5. Register that address. Replace the host with the one just printed, and use the values from `.env`:

```sh
curl "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/setWebhook" \
  -d "url=https://YOUR-HOST.app.lhr.life/telegram/webhook" \
  -d "secret_token=${TELEGRAM_WEBHOOK_SECRET}"
```

Telegram answers `{"ok":true,"result":true,"description":"Webhook was set"}`.

6. Open the bot in Telegram and send one message:

```text
Customer Name: John Doe
Product Name: Odoo Custom Service
QTY: 2
Unit Price: 50
Note: Urgent delivery required
```

7. Refresh **Quotations**. A new draft appears, created by **Telegram**, with **Created from Telegram** checked. The chatter names the Telegram user who sent it.

Leave the `ssh` window open while you test. When it closes, the address dies. Start it again and call `setWebhook` with the new host. Do not commit `.env`.

## Stop

```sh
docker compose down
```

`docker compose down -v` also deletes the database volume.
