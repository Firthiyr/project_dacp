# FLUX — Інтернет-магазин одягу (Django)

Інтернет-магазин сучасного одягу **FLUX** з україномовним інтерфейсом, цінами у гривні (**UAH / грн**), динамічною навігацією без повного перезавантаження сторінок (**HTMX**), інтерактивною кошиком-шторкою (**Alpine.js**) та інтеграцією оплати через **Stripe Checkout**.

## Стек технологій

- **Backend:** Python 3.12+, Django 5.2.8
- **База даних:** PostgreSQL 17 (`psycopg2-binary`)
- **Frontend:** Tailwind CSS (CDN), HTMX 1.9.10, Alpine.js 3.14.9
- **Оплата:** Stripe Checkout & Webhooks (`stripe==17.2.0`)
- **Медіа:** `Pillow`

## Структура застосунків

| Застосунок | Призначення |
| --- | --- |
| `main` | Головна (банери, колекції, новинки), каталог із комбінованими фільтрами та сортуванням, картка товару з динамічними розмірами/залишками, «Про нас», «Контакти» |
| `cart` | Серверний кошик за `session_key` (ліниве створення лише при додаванні товару + злиття гостьового кошика при вході) |
| `users` | Реєстрація, вхід за email, `POST`-вихід, особистий кабінет, редагування профілю, останнє замовлення та історія замовлень |
| `orders` | Оформлення замовлення (`CheckoutView`) із серверним перерахунком суми, перевіркою залишків та сигналом повернення `stock` при скасуванні |
| `payment` | Створення сесії Stripe Checkout, ідемпотентний webhook (`ProcessedStripeEvent`), захищені сторінки успіху/скасування |

## Швидкий локальний запуск

```powershell
# 1. Створити та активувати віртуальне середовище
python -m venv venv
.\venv\Scripts\Activate.ps1

# 2. Встановити залежності
pip install -r requirements.txt

# 3. Скопіювати шаблон змінних середовища та заповнити значення
Copy-Item .env.example .env
# Для локального HTTP-запуску переконайтеся, що у .env вказано DEBUG=True

# 4. Застосувати міграції
cd dacp
python manage.py migrate

# 5. Запустити локальний сервер розробки
python manage.py runserver 127.0.0.1:8000
```

> За замовчуванням у `settings.py` увімкнено безпечний продакшен-режим (`DEBUG=False`, `SECURE_SSL_REDIRECT=True`, `SESSION_COOKIE_SECURE=True`, `CSRF_COOKIE_SECURE=True`, `SECURE_HSTS_SECONDS=31536000`). Для локальної розробки по HTTP явно вказуйте `DEBUG=True` у `.env`.

## AppSec-аудит і безпека

Проєкт пройшов повний AppSec-аудит та серію виправлень. Повний звіт зі списком знахідок, сценаріями перевірки та статусами виправлень міститься у файлі [AUDIT.md](AUDIT.md).

### Ключові закриті вразливості та баги
- **`C-01` (Critical):** закрито IDOR та зміну стану на `GET /payment/stripe/cancel/`; додано перевірку власника та `@login_required`, повернення залишків зроблено атомарним (`select_for_update` + `F()`).
- **`C-02` (Critical):** `stripe_webhook` отримав ідемпотентність (`ProcessedStripeEvent`), перевірки `payment_status == "paid"`, валюти `uah`, суми `amount_total`, унікальність `stripe_payment_intent_id`, обробку порожнього секрету та конвертацію `Event.to_dict()` для `stripe-python 17.x`.
- **`C-03` (Critical):** `DEBUG`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `SITE_URL`, `SECURE_SSL_REDIRECT`, cookie-прапори та HSTS винесено у `.env` із безпечними дефолтами для продакшену; порожній `SECRET_KEY` блокує старт.
- **`H-01` / `H-02` / `H-03` / `H-04` (High):** захищено `stripe_success`, додано `select_for_update()` і перевірку залишків на чекауті (`line_items` формуються з `order.items`), замінено `mark_safe` на `format_html` в адмінці, винесено дані Alpine у `data-*`, прибрано витік внутрішніх виключень і зламаний `heleket`.
- **`M-01..M-05`, `M-07` (Medium):** `POST`-logout, `disabled=True` для `OrderForm.email`, безпечний парсинг `min_price`/`max_price`, лінивий кошик без зайвих сесій для гостей, видалено застарілий `jquery-3.4.1`, зафіксовано версію Alpine (`3.14.9`), додано `Vary: HX-Request` та динамічний CSRF у `htmx:configRequest`.
- **`L-01..L-05` (Low):** білий список HEX-кольорів (`Product.color_hex`), прибрано `productSlug` із JS, зафіксовано cookie-прапори та заголовки безпеки, `ADMIN_URL` винесено у `.env`, `print()` замінено на `logging`, додано перенесення гостьового кошика при вході (`merge_session_cart`).
- **Рекомендація для продакшену (`M-06`):** налаштувати rate limiting (наприклад, на рівні Nginx/Cloudflare або `django-axes`) на ендпоінтах входу, реєстрації та чекауту.

### Перевірка та автотести

```powershell
cd dacp

# Запуск усіх автотестів (main, cart, users, orders, payment)
python manage.py test main cart users orders payment --verbosity=2

# Перевірка продакшен-конфігурації (при DEBUG=False, ALLOWED_HOSTS і 50+ символ. SECRET_KEY)
python manage.py check --deploy
```
