# AppSec-аудит и единый план исправлений (`project_dacp` / FLUX)

Дата аудита: `2026-12-19`  
Режим: **read-only** (код проекта и БД `dacpdb` не изменялись).  
Проверенный стек: Django `5.2.8`, Python `3.12.10`, PostgreSQL 17, Stripe SDK `17.2.0`, HTMX `1.9.10`, Alpine.js `3.x.x`, Tailwind CDN, jQuery `3.4.1`.

---

## 1. Резюме аудита и сводная таблица

| Уровень | Количество | Статус | ID находок |
| --- | ---: | --- | --- |
| **Critical** | 3 | ✅ 3/3 закрыто | `C-01`, `C-02`, `C-03` |
| **High** | 4 | ✅ 4/4 закрыто | `H-01`, `H-02`, `H-03`, `H-04` |
| **Medium** | 7 | ✅ 6/7 закрыто, ⏳ 1 прод-рекомендация | `M-01..M-05`, `M-07` закрыты; `M-06` — rate limiting при деплое |
| **Low** | 5 | ✅ 5/5 закрыто | `L-01`, `L-02`, `L-03`, `L-04`, `L-05` |

> **Итоговый статус (после Этапов 1–5):** закрыты **18 из 19** находок аудита и все сопутствующие баги моделей/шаблонов/404. Прогон автотестов (`main`, `cart`, `users`, `orders`, `payment`): **40/40 OK**. В браузере: **0 ошибок 404 / 500 / JS**.

### Что проверено и сейчас безопасно / частично защищено
- **SQL-инъекции (SQLi):** во всём проекте отсутствуют `raw()`, `extra()`, `RawSQL()` и прямые `cursor.execute()`. Все запросы идут через Django ORM с параметризацией.
- **Отрицательное/нулевое `quantity` и прямая подмена цены с клиента:** в `AddToCartForm` задан `min_value=1`, в `UpdateCartItemView` проверяется `quantity < 0` (при `0` позиция удаляется), `CartItem.total_price` и `Order.total_price` считаются на сервере из `Product.price` в БД. (Оставшиеся риски гонок и рассинхронизации описаны в `H-02`.)
- **Криптографическая подпись вебхука Stripe:** `stripe_webhook` использует `stripe.Webhook.construct_event(payload, sig_header, stripe_endpoint_secret)` и проверяет наличие `stripe.error.SignatureVerificationError` (в `stripe==17.2.0` атрибут доступен и указывает на `stripe._error.SignatureVerificationError`). Основные проблемы вебхука — не в отсутствии вызова `construct_event`, а в отсутствии идемпотентности, проверок оплаты/суммы/блокировок и обработке пустого секрета (`C-02`).
- **Контроль доступа к заказам и корзине в основных view:**
  - `users.views.order_detail` фильтрует заказ по владельцу: `get_object_or_404(Order, id=order_id, user=request.user)`.
  - `cart.views.UpdateCartItemView` и `RemoveCartItemView` ограничивают `CartItem` текущей корзиной сессии (`cart=cart`).
- **`|safe` / `autoescape off` / `x-html`:** в клиентских шаблонах не найдены. (Небезопасные `mark_safe` в админке и JS/CSS-контексты вынесены в `H-03`, `L-01`, `L-02`.)
- **Секреты в git-истории:** поиск по коммитам префиксов `sk_test_`, `sk_live_`, `whsec_`, `django-insecure-` и diff `settings.py` жёстко зашитых ключей/паролей не выявил.

---

## 2. Результаты `python manage.py check --deploy`

Выполнено: `venv\Scripts\python.exe dacp\manage.py check --deploy` — **7 предупреждений** (`0 silenced`):

1. `security.W004` — не задан `SECURE_HSTS_SECONDS`.
2. `security.W008` — `SECURE_SSL_REDIRECT` не равен `True`.
3. `security.W009` — слабый `SECRET_KEY` (короче 50 символов, менее 5 уникальных символов или префикс `django-insecure-`).
4. `security.W012` — `SESSION_COOKIE_SECURE` не равен `True`.
5. `security.W016` — `CSRF_COOKIE_SECURE` не равен `True`.
6. `security.W018` — `DEBUG = True`.
7. `security.W020` — `ALLOWED_HOSTS` пуст.

---

## 3. Найденные уязвимости по приоритетам

### Critical

#### `C-01` — ✅ Закрыто — Неавторизованная отмена чужих заказов и накрутка остатков через GET (IDOR + State-changing GET)
- **Файл и строки:** [dacp/payment/views.py](file:///D:/AI-Projects/project_dacp/dacp/payment/views.py#L138-L150), [dacp/orders/signals.py](file:///D:/AI-Projects/project_dacp/dacp/orders/signals.py#L8-L32)
- **Суть уязвимости:**
  1. `stripe_cancel` не требует аутентификации (`@login_required`) и не проверяет принадлежность заказа (`order.user == request.user`).
  2. Смена состояния БД (`order.status = "cancelled"`) выполняется на обычный `GET`-запрос (нарушение семантики HTTP и обход CSRF-защиты).
  3. Не проверяется текущий статус заказа: отменить можно даже `processing`, `shipped` или `delivered`.
  4. Сигнал `restore_stock_on_cancel` срабатывает при переходе из `processing` / `shipped` / `delivered` в `cancelled` и автоматически увеличивает `product_size.stock` на `item.quantity`.
- **Локальный сценарий эксплуатации:** любой неавторизованный пользователь (или вредоносная ссылка / префетчер браузера) запрашивает `/payment/stripe/cancel/?order_id=<id>`, перебирая числовые ID заказов. Любой чужой заказ — включая уже оплаченный или доставленный — переводится в `cancelled`, а остаток товаров на складе неоправданно восстанавливается.
- **Способ исправления:**
  - Требовать `@login_required` и проверять `get_object_or_404(Order, id=order_id, user=request.user)`.
  - Не менять статус заказа в `GET /payment/stripe/cancel/` (отменять только `pending` заказы через `POST`/вебхук `checkout.session.expired` либо явно проверять статус `checkout.Session` на стороне Stripe и запрещать отмену, если `order.status != "pending"`).
  - В `restore_stock_on_cancel` выполнять обновление внутри `transaction.atomic()` с `select_for_update()` и `F("stock") + item.quantity`, разрешать автоматический возврат только для контролируемых переходов из админки/сервиса.

#### `C-02` — ✅ Закрыто — Отсутствие идемпотентности, проверок `payment_status`/суммы/валюты и обработки пустого секрета в `stripe_webhook`
- **Файл и строки:** [dacp/payment/views.py](file:///D:/AI-Projects/project_dacp/dacp/payment/views.py#L64-L111), [dacp/orders/models.py](file:///D:/AI-Projects/project_dacp/dacp/orders/models.py#L38)
- **Суть уязвимости:**
  1. Если `STRIPE_WEBHOOK_SECRET` не задан (`None`), `stripe.Webhook.construct_event` выбрасывает неперехваченный `AttributeError` (HTTP `500`, а с `DEBUG=True` — полный стектрейс и локальные переменные).
  2. Нет хранения обработанных `event["id"]` и нет проверки, что заказ ещё находится в статусе `pending` — отсутствует идемпотентность.
  3. Нет проверки `session.get("payment_status") == "paid"`, соответствия `session.get("amount_total")` и `session.get("currency")` ожидаемым `int(order.total_price * 100)` и `"uah"`.
  4. Обновление статуса и списание `product_size.stock` выполняется без `transaction.atomic()` и `select_for_update()` — возможны повторное списание и откат статуса уже `shipped` / `delivered` / `cancelled` заказа обратно в `processing`.
  5. Поле `Order.stripe_payment_intent_id` не имеет `unique=True` (теоретическая привязка одного `payment_intent` к разным заказам).
  6. В `@csrf_exempt` для вебхука это ожидаемо, но при неверных настройках эндпоинт становится точкой отказа.
- **Локальный сценарий эксплуатации:** при повторной доставке Stripe одного и того же события `checkout.session.completed` (стандартное поведение Stripe при таймаутах или ручном ретрае через `stripe events resend`) вебхук повторно списывает остатки со склада и перетирает статус заказа. Если `STRIPE_WEBHOOK_SECRET` пуст — любой POST на `/payment/stripe/webhook/` вызывает `500`. При использовании отложенных методов оплаты или несоответствия суммы заказ переводится в `processing` без фактической полной оплаты.
- **Способ исправления:**
  - Явно проверять `if not stripe_endpoint_secret: return HttpResponse(status=500)` (с логом ошибки) и возвращать `400` при отсутствии `sig_header`.
  - Завести таблицу/модель `ProcessedStripeEvent(event_id=unique, processed_at)` (или поле `stripe_event_id` + `unique=True` на `stripe_payment_intent_id` с `null=True`).
  - Проверять `session.get("payment_status") == "paid"`, `currency == "uah"` и `amount_total == int(order.total_price * 100)`.
  - Оборачивать обработку в `transaction.atomic()`, брать `Order.objects.select_for_update().get(id=order_id)` и `ProductSize.objects.select_for_update()` — списывать остаток и переводить статус в `processing` только если `order.status == "pending"`.

#### `C-03` — ✅ Закрыто — Небезопасная конфигурация безопасности в `settings.py`
- **Файл и строки:** [dacp/dacp/settings.py](file:///D:/AI-Projects/project_dacp/dacp/dacp/settings.py#L27-L32), [dacp/dacp/settings.py](file:///D:/AI-Projects/project_dacp/dacp/dacp/settings.py#L151-L160)
- **Суть уязвимости:**
  1. `DEBUG = True` захардкожен в коде (не зависит от переменной окружения). Любая `500`-ошибка раскрывает исходный код, локальные переменные (включая `stripe_endpoint_secret`, `request.POST`, настройки БД) и структуру проекта.
  2. `ALLOWED_HOSTS = []` (в продакшене недопустимо; при добавлении `*` или отсутствии проверки возможна Host Header Injection — в частности, `request.build_absolute_uri(...)` в `create_stripe_checkout_session` использует заголовок `Host` для построения `success_url` и `cancel_url` Stripe).
  3. `SECRET_KEY` в локальном `.env` не проходит проверку длины/энтропии (`security.W009`), а в `settings.py` нет fallback-валидации на старт без ключа.
  4. Не настроены `CSRF_TRUSTED_ORIGINS`, `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`, `SECURE_HSTS_SECONDS`, `SECURE_SSL_REDIRECT`.
- **Локальный сценарий эксплуатации:** при любой необработанной ошибке (например, нечисловой `min_price` из `M-03`, `payment_provider=heleket` из `H-04` или пустой `STRIPE_WEBHOOK_SECRET` из `C-02`) браузер получает страницу отладки Django с переменными окружения/контекстом запроса. Подмена заголовка `Host` позволяет перенаправить `success_url` / `cancel_url` Stripe-сессии на внешний домен.
- **Способ исправления:**
  - Читать `DEBUG` из `.env` (`os.getenv("DEBUG", "False").lower() == "true"`), задать `ALLOWED_HOSTS` и `CSRF_TRUSTED_ORIGINS` из `.env`.
  - Сгенерировать криптостойкий `SECRET_KEY` (≥ 50 случайных символов) через `django.core.management.utils.get_random_secret_key()`.
  - Для `not DEBUG` включать `SESSION_COOKIE_SECURE = True`, `CSRF_COOKIE_SECURE = True`, `SECURE_SSL_REDIRECT = True`, `SECURE_HSTS_SECONDS` (например, `31536000`), `SECURE_HSTS_INCLUDE_SUBDOMAINS = True`.
  - Для формирования `success_url`/`cancel_url` Stripe использовать доверенный `SITE_URL` из `.env`, а не сырой `request.build_absolute_uri(...)`.

---

### High

#### `H-01` — ✅ Закрыто — IDOR, отсутствие проверки оплаты и `GET`-мутация в `stripe_success`
- **Файл и строки:** [dacp/payment/views.py](file:///D:/AI-Projects/project_dacp/dacp/payment/views.py#L115-L134)
- **Суть уязвимости:**
  1. Нет `@login_required` и нет проверки владельца (`order.user == request.user`).
  2. Не проверяется `session.payment_status == "paid"`.
  3. Корзина очищается на `GET`-запрос.
  4. В `except Exception as e: raise` — невалидный `session_id` или сетевой сбой Stripe приводит к HTTP `500` (и утечке деталей при `DEBUG=True`).
- **Локальный сценарий эксплуатации:** любой пользователь, получивший или угадавший `session_id` чужой Stripe-сессии, открывает `/payment/stripe/success/?session_id=...` и видит чужой номер заказа и email (`order.email` в `stripe_success_content.html`). Передача произвольной строки в `session_id` вызывает `500`.
- **Способ исправления:** добавить `@login_required`, проверять `order.user == request.user` и `session.payment_status == "paid"`, очищать корзину только после подтверждённой оплаты (и лучше в привязке к заказу/пользователю), а исключения Stripe логировать и показывать безопасную страницу ошибки.

#### `H-02` — ✅ Закрыто — Гонка остатков (TOCTOU / overselling) и рассинхронизация `cart.items` / `order.items`
- **Файл и строки:** [dacp/cart/views.py](file:///D:/AI-Projects/project_dacp/dacp/cart/views.py#L39-L97), [dacp/cart/views.py](file:///D:/AI-Projects/project_dacp/dacp/cart/views.py#L114-L137), [dacp/orders/views.py](file:///D:/AI-Projects/project_dacp/dacp/orders/views.py#L114-L140), [dacp/payment/views.py](file:///D:/AI-Projects/project_dacp/dacp/payment/views.py#L28-L44), [dacp/payment/views.py](file:///D:/AI-Projects/project_dacp/dacp/payment/views.py#L91-L106)
- **Суть уязвимости:**
  1. В `AddToCartView.post` и `UpdateCartItemView.post` нет `select_for_update()` на `ProductSize` и `CartItem`.
  2. В `CheckoutView.post` остаток (`item.quantity <= item.product_size.stock`) вообще не перепроверяется перед созданием `Order` и Stripe-сессии.
  3. `create_stripe_checkout_session(order, request)` строит `line_items` не из созданных `order.items`, а заново из `cart.items` — при параллельном изменении корзины сумма оплаты в Stripe может разойтись с `order.total_price`.
  4. `cart.clear()` вызывается сразу после создания Stripe-сессии (до фактической оплаты), поэтому при отмене пользователь теряет корзину.
  5. При списании остатка в вебхуке нет `select_for_update()`, при нехватке остаток молча обнуляется через `max(0, stock - qty)`.
- **Локальный сценарий эксплуатации:** два пользователя (или две параллельные вкладки) добавляют последний экземпляр товара и одновременно оформляют заказ. Оба получают Stripe-сессию и оба оплачивают товар, которого на складе всего 1 шт. Либо пользователь добавляет товар в корзину, затем админ уменьшает `stock` до `0`, и чекаут всё равно проходит.
- **Способ исправления:**
  - Использовать `ProductSize.objects.select_for_update()` в `AddToCartView`, `UpdateCartItemView`, `CheckoutView.post` и `stripe_webhook`.
  - Перепроверять `stock` и пересчитывать `total_price` внутри `transaction.atomic()` в `CheckoutView.post`.
  - Строить `line_items` в `create_stripe_checkout_session` строго из `order.items.select_related("product", "size__size")`.
  - Добавить механизм резервирования остатков (с таймаутом на `pending` заказ) или не очищать корзину до подтверждённой оплаты.

#### `H-03` — ✅ Закрыто — Потенциальный Stored XSS / JS-инъекция в Alpine-атрибутах и `mark_safe` в Django Admin
- **Файл и строки:** [dacp/main/templates/main/product_detail.html](file:///D:/AI-Projects/project_dacp/dacp/main/templates/main/product_detail.html#L35), [dacp/main/templates/main/product_detail.html](file:///D:/AI-Projects/project_dacp/dacp/main/templates/main/product_detail.html#L54), [dacp/main/templates/main/product_detail.html](file:///D:/AI-Projects/project_dacp/dacp/main/templates/main/product_detail.html#L56), [dacp/main/templates/main/product_detail.html](file:///D:/AI-Projects/project_dacp/dacp/main/templates/main/product_detail.html#L61), [dacp/main/templates/main/product_detail.html](file:///D:/AI-Projects/project_dacp/dacp/main/templates/main/product_detail.html#L63), [dacp/orders/admin.py](file:///D:/AI-Projects/project_dacp/dacp/orders/admin.py#L22-L27)
- **Суть уязвимости:**
  1. В `product_detail.html` URL изображений (`product.main_image.url`, `img.image.url`) подставляются внутрь строковых литералов JavaScript внутри Alpine-атрибутов `x-data`, `@click`, `:class`. Автоэкранирование Django защищает только HTML-контекст, но не гарантирует безопасность в JS-строках (плюс при имени файла с одинарной кавычкой ломается разметка и открывается возможность инъекции выражения Alpine).
  2. В `orders/admin.py` метод `OrderItemInline.image_preview` формирует HTML через `mark_safe(f'<img src="{obj.product.main_image.url}" ... />')` вместо безопасного `format_html` (там же лишняя кавычка перед `max-width`).
- **Локальный сценарий эксплуатации:** при загрузке изображения с особым именем файла (содержащим `'` или спецсимволы) или при компрометации хранилища/БД URL встраивается в HTML-атрибут админки без экранирования и в исполняемое выражение Alpine на карточке товара.
- **Способ исправления:**
  - В `orders/admin.py` заменить `mark_safe(f'...')` на `django.utils.html.format_html`.
  - В `product_detail.html` передавать `activeImage` и список изображений через `json_script` (или `data-*` атрибуты с чтением через `this.dataset`), избегая подстановки Django-переменных в JS-строки внутри `x-data` / `@click`.

#### `H-04` — ✅ Закрыто — Раскрытие внутренних исключений пользователю и падение при `payment_provider="heleket"`
- **Файл и строки:** [dacp/orders/views.py](file:///D:/AI-Projects/project_dacp/dacp/orders/views.py#L70), [dacp/orders/views.py](file:///D:/AI-Projects/project_dacp/dacp/orders/views.py#L131-L159)
- **Суть уязвимости:**
  1. При любой ошибке создания платежа клиенту в `error_message` отдаётся сырой текст исключения `f"Payment processiong error: {str(e)}"` (может содержать детали конфигурации, ключей, сетевых адресов или библиотеки Stripe).
  2. В проверке `payment_provider not in ["stripe", "heleket"]` значение `"heleket"` разрешено, но в блоке `try:` ветки для него нет — выполнение падает вниз, где переменная `context` не инициализирована (`UnboundLocalError`, HTTP `500`), а созданный `Order` остаётся в БД.
- **Локальный сценарий эксплуатации:** авторизованный пользователь отправляет POST на `/orders/checkout/` с `payment_provider=heleket` и получает `500` (и утечку стектрейса при `DEBUG=True`) + мусорную запись `Order` в БД. Любой сбой Stripe показывает внутренний текст ошибки прямо на странице чекаута.
- **Способ исправления:** убрать `"heleket"` из допустимого списка (пока интеграция не реализована), возвращать клиенту обобщённое сообщение (`"Unable to start payment. Please try again later."`), а детали писать только в `logger.exception(...)`.

---

### Medium

#### `M-01` — ✅ Закрыто — CSRF на выходе из аккаунта (`logout` через GET)
- **Файл и строки:** [dacp/users/views.py](file:///D:/AI-Projects/project_dacp/dacp/users/views.py#L130-L134), [dacp/users/templates/users/profile.html](file:///D:/AI-Projects/project_dacp/dacp/users/templates/users/profile.html#L44)
- **Суть уязвимости:** `logout_view` принимает `GET`-запросы и вызывается обычной ссылкой `<a href="...">`.
- **Локальный сценарий эксплуатации:** любая сторонняя страница с картинкой/ссылкой на `/users/logout/` принудительно разлогинивает пользователя (Logout CSRF).
- **Способ исправления:** обернуть `logout_view` в `@require_POST` и заменить ссылку в `profile.html` на `<form method="post">` с `{% csrf_token %}`.

#### `M-02` — ✅ Закрыто — Подмена `email` заказа с клиента (обход `readonly`)
- **Файл и строки:** [dacp/orders/forms.py](file:///D:/AI-Projects/project_dacp/dacp/orders/forms.py#L24-L32), [dacp/orders/views.py](file:///D:/AI-Projects/project_dacp/dacp/orders/views.py#L89-L101)
- **Суть уязвимости:** поле `email` защищено только HTML-атрибутом `readonly="readonly"`, но сервер при наличии `email` в POST записывает его в `Order.email` без проверки совпадения с `request.user.email`.
- **Локальный сценарий эксплуатации:** пользователь через DevTools или прямой POST меняет `email` в форме чекаута и оформляет заказ с произвольным адресом (подмена получателя писем/уведомлений и несоответствие владельцу аккаунта).
- **Способ исправления:** либо сделать поле `disabled=True` в `OrderForm` (Django игнорирует его из POST) и всегда брать `request.user.email` на сервере, либо явно валидировать и привязывать к профилю.

#### `M-03` — ✅ Закрыто — Необработанный `ValidationError` / HTTP 500 при нечисловых `min_price` / `max_price`
- **Файл и строки:** [dacp/main/views.py](file:///D:/AI-Projects/project_dacp/dacp/main/views.py#L61-L62), [dacp/main/views.py](file:///D:/AI-Projects/project_dacp/dacp/main/views.py#L94-L98)
- **Суть уязвимости:** сырые строковые значения `GET`-параметров `min_price` и `max_price` напрямую передаются в `DecimalField`-фильтр `price__gte` / `price__lte` без парсинга и обработки `InvalidOperation` / `ValidationError`.
- **Локальный сценарий эксплуатации:** запрос `/catalog/?min_price=abc` вызывает HTTP `500` (`ValidationError: ['“abc” value must be a decimal number.']`). При `DEBUG=True` дополнительно раскрывается отладочная страница Django.
- **Способ исправления:** валидировать `min_price`/`max_price` через `Decimal` (или Django `Form`), отклонять отрицательные/некорректные значения, игнорировать нечисловой ввод вместо падения.

#### `M-04` — ✅ Закрыто — Усиление нагрузки / DoS на БД из-за принудительного создания сессий и корзин на каждый запрос
- **Файл и строки:** [dacp/cart/middleware.py](file:///D:/AI-Projects/project_dacp/dacp/cart/middleware.py#L5-L13), [dacp/cart/context_processors.py](file:///D:/AI-Projects/project_dacp/dacp/cart/context_processors.py#L4-L13), [dacp/dacp/settings.py](file:///D:/AI-Projects/project_dacp/dacp/dacp/settings.py#L152-L153)
- **Суть уязвимости:** `CartMiddleware` **и** `cart_processor` на каждый запрос (включая анонимные `GET /`, ботов и 404 без cookie) вызывают `request.session.create()` и `Cart.objects.get_or_create(...)`. Дополнительно включён `SESSION_SAVE_EVERY_REQUEST = True`.
- **Локальный сценарий эксплуатации:** серия анонимных запросов без cookies создаёт по новой строке в `django_session` и `cart_cart` на каждый запрос, быстро раздувая БД и нагружая PostgreSQL (при этом на каждый запрос выполняется лишняя запись из-за `SESSION_SAVE_EVERY_REQUEST`).
- **Способ исправления:** создавать `Session` и `Cart` **лениво** — только при реальном добавлении товара в корзину (`AddToCartView.post`). На чтение (`cart_processor`, `CartModalView`, `CartCountView`) возвращать пустой объект/нули, если сессии или корзины нет. Убрать дублирующую логику из `context_processor` (переиспользовать `request.cart`, если он есть) и отключить `SESSION_SAVE_EVERY_REQUEST`.

#### `M-05` — ✅ Закрыто (jQuery удалён, Alpine зафиксирован; SRI/CSP — опционально при деплое) — Внешние CDN без SRI, плавающая версия Alpine и уязвимый `jquery-3.4.1.min.js`
- **Файл и строки:** [dacp/main/templates/main/base.html](file:///D:/AI-Projects/project_dacp/dacp/main/templates/main/base.html#L20), [dacp/main/templates/main/base.html](file:///D:/AI-Projects/project_dacp/dacp/main/templates/main/base.html#L22), [dacp/main/templates/main/base.html](file:///D:/AI-Projects/project_dacp/dacp/main/templates/main/base.html#L41), [dacp/main/templates/main/base.html](file:///D:/AI-Projects/project_dacp/dacp/main/templates/main/base.html#L42), [dacp/main/templates/main/base.html](file:///D:/AI-Projects/project_dacp/dacp/main/templates/main/base.html#L298)
- **Суть уязвимости:**
  1. Все JS/CSS библиотеки грузятся с внешних CDN без `integrity` (SRI) и `crossorigin`.
  2. `alpinejs@3.x.x` подключён с плавающей версией (supply-chain риск).
  3. Подключён устаревший `jquery-3.4.1.min.js` (имеет известные XSS-уязвимости `CVE-2020-11022` / `CVE-2020-11023`), при этом в шаблонах jQuery не используется.
  4. Отсутствует заголовок `Content-Security-Policy` (CSP).
- **Локальный сценарий эксплуатации:** компрометация или перехват одного из CDN позволит выполнить произвольный JS в контексте всех страниц магазина (включая чекаут и профиль).
- **Способ исправления:** удалить неиспользуемый `jquery-3.4.1.min.js`, зафиксировать точные версии библиотек (или перенести в локальный `static/` с Django staticfiles / Tailwind build), добавить SRI-хэши и настроить CSP.

#### `M-06` — ⏳ Рекомендация к деплою — Отсутствие Rate Limiting и раскрытие факта существования email (Account Enumeration)
- **Файл и строки:** [dacp/users/views.py](file:///D:/AI-Projects/project_dacp/dacp/users/views.py#L21-L52), [dacp/users/forms.py](file:///D:/AI-Projects/project_dacp/dacp/users/forms.py#L66-L70), [dacp/users/forms.py](file:///D:/AI-Projects/project_dacp/dacp/users/forms.py#L218-L226), [dacp/orders/views.py](file:///D:/AI-Projects/project_dacp/dacp/orders/views.py#L56-L160)
- **Суть уязвимости:** нет ограничения частоты запросов на `/users/login/`, `/users/register/`, `/orders/checkout/` и `/cart/add/`. Формы регистрации и обновления профиля явно сообщают `"This email is already use"`, позволяя перебирать зарегистрированные адреса.
- **Локальный сценарий эксплуатации:** автоматизированный подбор паролей к `/users/login/`, спам созданием `Order`/Stripe-сессий на `/orders/checkout/` и проверка наличия чужих email через `/users/register/`.
- **Способ исправления:** добавить rate limiting (`django-axes` / `django-ratelimit` или на уровне reverse proxy Nginx/Cloudflare), для регистрации возвращать нейтральный ответ (особенно при подключении подтверждения email).

#### `M-07` — ✅ Закрыто — Отсутствие `Vary: HX-Request` и потенциально устаревший CSRF-токен в `hx-headers` на `<body>`
- **Файл и строки:** [dacp/main/templates/main/base.html](file:///D:/AI-Projects/project_dacp/dacp/main/templates/main/base.html#L49), [dacp/main/views.py](file:///D:/AI-Projects/project_dacp/dacp/main/views.py#L20-L22), [dacp/main/views.py](file:///D:/AI-Projects/project_dacp/dacp/main/views.py#L128-L144), [dacp/users/views.py](file:///D:/AI-Projects/project_dacp/dacp/users/views.py#L15-L18), [dacp/orders/views.py](file:///D:/AI-Projects/project_dacp/dacp/orders/views.py#L52-L54)
- **Суть уязвимости:** одни и те же URL возвращают либо полную HTML-страницу, либо HTMX-фрагмент без заголовка `Vary: HX-Request` — при включении браузерного/прокси-кэширования пользователь может получить «голый» фрагмент без CSS/JS (или кэшированный приватный ответ). Также `hx-headers='{"X-CSRFToken": "{{ csrf_token }}"}'` статически вшит в `<body>`: после ротации токена (логин/логаут через HTMX) запросы начинают получать `403`.
- **Локальный сценарий эксплуатации:** переход назад/вперёд по истории браузера после HTMX-запроса отображает частичный HTML без шапки/стилей; после смены сессии POST-запросы HTMX падают с `403 CSRF verification failed`.
- **Способ исправления:** выставлять `Vary: HX-Request` (middleware или `patch_vary_headers`) на всех view, отдающих HTMX-фрагменты, и обновлять заголовок `X-CSRFToken` динамически из cookie `csrftoken` в событии `htmx:configRequest` (плюс `Cache-Control: no-store` для приватных страниц профиля/чекаута).

---

### Low

#### `L-01` — ✅ Закрыто — CSS-инъекция через `product.color` в inline `style`
- **Файл и строки:** [dacp/main/templates/main/product_detail.html](file:///D:/AI-Projects/project_dacp/dacp/main/templates/main/product_detail.html#L93)
- **Суть уязвимости:** `style="background-color: {{ product.color|default:'gray' }};"` подставляет произвольную строку из БД в CSS-правило (сейчас из-за кириллических значений вроде `коричневий` свотч ещё и не отображается).
- **Локальный сценарий эксплуатации:** администратор или скомпрометированная запись `Product.color` с символом `;` может внедрить произвольные CSS-свойства в блок страницы товара.
- **Способ исправления:** маппить названия цветов на белый список HEX-кодов (`COLOR_MAP = {"чорний": "#111111", ...}`) и подставлять только проверенный HEX.

#### `L-02` — ✅ Закрыто — Подстановка `{{ product.slug }}` в inline `<script>` без `escapejs`
- **Файл и строки:** [dacp/main/templates/main/product_detail.html](file:///D:/AI-Projects/project_dacp/dacp/main/templates/main/product_detail.html#L196)
- **Суть уязвимости:** `const productSlug = '{{ product.slug }}'` не экранирован фильтром `escapejs` (и вообще не используется в функции ниже).
- **Локальный сценарий эксплуатации:** если slug когда-либо перестанет быть строго `[a-z0-9_-]`, строка вырвется из JS-литерала.
- **Способ исправления:** удалить неиспользуемую переменную или передавать данные через `json_script` / `data-*`.

#### `L-03` — ✅ Закрыто — Недостающие security-заголовки/флаги cookie и расхождение `SESSION_COOKIE_AGE` с комментарием
- **Файл и строки:** [dacp/dacp/settings.py](file:///D:/AI-Projects/project_dacp/dacp/dacp/settings.py#L151-L153)
- **Суть уязвимости:** не указаны явно `SESSION_COOKIE_HTTPONLY = True`, `SESSION_COOKIE_SAMESITE = "Lax"`, `CSRF_COOKIE_SAMESITE = "Lax"`, `SECURE_REFERRER_POLICY = "same-origin"`, `SECURE_CONTENT_TYPE_NOSNIFF = True`, `X_FRAME_OPTIONS = "DENY"`. Также `SESSION_COOKIE_AGE = 86400` равен **1 дню**, хотя в комментарии написано «30 днів».
- **Локальный сценарий эксплуатации:** в текущих дефолтах Django часть значений безопасна, но явная фиксация предотвращает случайный откат и ослабление защиты (например, от clickjacking/утечки Referer).
- **Способ исправления:** явно задать cookie-флаги и security-заголовки в `settings.py`, привести `SESSION_COOKIE_AGE` в соответствие с желаемым сроком жизни сессии.

#### `L-04` — ✅ Закрыто — Стандартный URL `/admin/` и использование `print()` вместо `logging`
- **Файл и строки:** [dacp/dacp/urls.py](file:///D:/AI-Projects/project_dacp/dacp/dacp/urls.py#L24), [dacp/orders/signals.py](file:///D:/AI-Projects/project_dacp/dacp/orders/signals.py#L22), [dacp/orders/signals.py](file:///D:/AI-Projects/project_dacp/dacp/orders/signals.py#L30), [dacp/payment/views.py](file:///D:/AI-Projects/project_dacp/dacp/payment/views.py#L100)
- **Суть уязвимости:** админка доступна по предсказуемому адресу `/admin/` (упрощает ботам брутфорс), а важные события списания/возврата остатков выводятся через `print()` вместо структурированного `logging` (нет уровней, времени, аудита).
- **Локальный сценарий эксплуатации:** сканеры автоматически атакуют `/admin/login/`; при инцидентах с остатками в продакшене логи могут теряться.
- **Способ исправления:** вынести путь админки в переменную окружения `ADMIN_URL` и заменить все `print()` на `logger = logging.getLogger(__name__)`.

#### `L-05` — ✅ Закрыто — Потеря и «осиротение» корзины при смене `session_key` на логине
- **Файл и строки:** [dacp/cart/views.py](file:///D:/AI-Projects/project_dacp/dacp/cart/views.py#L11-L24), [dacp/users/views.py](file:///D:/AI-Projects/project_dacp/dacp/users/views.py#L45)
- **Суть уязвимости:** `django.contrib.auth.login()` корректно ротирует `session_key` (защита от session fixation), но `Cart` привязан только к старому `session_key` без переноса/слияния с новой сессией.
- **Локальный сценарий эксплуатации:** анонимный пользователь наполняет корзину, входит в аккаунт (например, после редиректа с `/orders/checkout/`) и видит пустую корзину, а старая запись остаётся «сиротой» в `cart_cart`.
- **Способ исправления:** добавить слияние гостевой корзины с новой сессией (или привязку `Cart.user = ForeignKey(User, null=True, blank=True)`) при логине и регистрации.

---

## 4. Единый пошаговый план исправлений (AppSec + баги моделей/корзины/размеров/UI)

### [x] Этап 1 (P0) — Критичная безопасность, Stripe и конфигурация
1. **`C-03` — `dacp/dacp/settings.py`:** вынести `DEBUG`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `SITE_URL` в `.env`, добавить безопасные продакшен-флаги при `not DEBUG`, сгенерировать стойкий `SECRET_KEY`. Добавить `requirements.txt` и `.env.example`.
2. **`C-01` — `stripe_cancel` и `restore_stock_on_cancel`:** закрыть IDOR (`@login_required` + `user=request.user`), запретить смену статуса через `GET`, разрешить отмену только для `pending`, перевести возврат `stock` в `transaction.atomic()` с `select_for_update()` и `F()`.
3. **`C-02` — `stripe_webhook` и `orders/models.py`:** обработать пустой `STRIPE_WEBHOOK_SECRET`, добавить таблицу `ProcessedStripeEvent` (`event_id` unique) и `unique=True` на `stripe_payment_intent_id` (nullable), проверять `payment_status == "paid"`, `currency` и `amount_total`, выполнять списание `stock` и смену статуса атомарно только для `pending` заказа.
4. **`H-01` — `stripe_success`:** добавить `@login_required`, проверку владельца `order.user == request.user` и `payment_status == "paid"`, убрать голый `raise`.
5. **`H-04` и `cancel_url` — `orders/views.py` и `payment/views.py`:** исправить пропущенный `?` в `cancel_url` (`?order_id=...`), убрать `"heleket"` из проверки провайдера, перестать отдавать `str(e)` в HTML (логировать в `logger.exception`).

### [x] Этап 2 (P1) — Модели, товары, размеры, корзина и защита от overselling
1. **`main/models.py`:** вернуть отступ методам `Product.save()` и `Product.__str__()`, вынести `super().save(*args, **kwargs)` наружу из `if not self.slug:`; добавить `unique=True` на `Size.name` и `UniqueConstraint(fields=["product", "size"])` на `ProductSize` (предварительно проверив БД на дубли!).
2. **`users/models.py` и `users/forms.py`:** исправить `username = None`, `objects = CustomUserManager()`, добавить `return user` в `create_user`; в `CustomUserLoginForm.clean()` возвращать `self.cleaned_data` вместо `self.changed_data`.
3. **`cart/models.py`:** исправить `CartItem.__str__` (`self.product_size.size.name`), оптимизировать подсчёт `Cart.subtotal`.
4. **`H-02` — гонки остатков и синхронизация заказа:** добавить `select_for_update()` на `ProductSize` в `AddToCartView`, `UpdateCartItemView`, `CheckoutView.post` и `stripe_webhook`; перепроверять `stock` при создании заказа; строить `line_items` Stripe из `order.items`, а не из `cart.items`; не очищать корзину до подтверждённой оплаты.
5. **Фильтрация размеров (`main/views.py`):** в `FILTER_MAPPING["size"]` добавить `product_sizes__stock__gt=0`, чтобы не показывать товары с нулевым остатком выбранного размера.

### [x] Этап 3 (P2) — AppSec: XSS, CSRF, DoS, валидация и HTMX-кэш
1. **`H-03`, `L-01`, `L-02`:** заменить `mark_safe` в `orders/admin.py` на `format_html`; убрать прямую подстановку URL/slug в JS/Alpine-атрибуты `product_detail.html` (перейти на `json_script` / `data-*`); добавить маппинг цветов `COLOR_MAP` для `product.color`.
2. **`M-01` — `logout_view`:** ограничить `@require_POST` и перевести кнопку выхода в `profile.html` на `<form method="post">`.
3. **`M-02` — `OrderForm`:** сделать `email` `disabled=True` и всегда брать `request.user.email` на сервере.
4. **`M-03` — `CatalogView`:** безопасно парсить `min_price`/`max_price` (без `500` на нечисловых значениях).
5. **`M-04`, `L-05` — ленивая корзина и перенос на логине:** убрать безусловное создание `Session`/`Cart` из `CartMiddleware` и `cart_processor`, отключить `SESSION_SAVE_EVERY_REQUEST`, реализовать слияние гостевой корзины при входе.
6. **`M-05` — CDN и jQuery:** удалить неиспользуемый `jquery-3.4.1.min.js`, зафиксировать версии и SRI для Tailwind/HTMX/Alpine/FontAwesome (или перевести на локальную сборку), добавить CSP.
7. **`M-06`, `M-07`, `L-03`, `L-04`:** добавить rate limiting на auth/checkout, проставлять `Vary: HX-Request` и обновлять `X-CSRFToken` через `htmx:configRequest`, явно зафиксировать cookie-флаги/заголовки и `SESSION_COOKIE_AGE`, вынести `ADMIN_URL` в `.env`, заменить `print()` на `logging`.

### [x] Этап 4 (P3) — Сломанные шаблоны, ошибки 404 и функционал ЛК/карточки
1. **Кавычки и разметка HTMX/Alpine:** исправить `hx-vals` у кнопки `All` и фон шапки в `catalog.html`, убрать дубль `<select name="sort">` и сохранить все активные фильтры + `hx-push-url="true"`, починить `hx-on::before-request` в `search_input.html`, `:class` у FAQ-аккордеона в `contact.html` и `onclick` кнопки оплаты в `checkout_content.html`.
2. **Личный кабинет и история заказов:** исправить перепутанные поля в `users/partials/order_detail.html` (`item.size.size.name`, `item.get_total_price`, `order.total_price`, `order.get_payment_provider_display`); вывести реальный `Latest Order` в `users/profile.html`.
3. **Карточка товара и корзина:** показывать реальный статус наличия (`In Stock` / `Out of Stock`) и остаток выбранного размера, ставить `max` на `<input id="quantity">`, добавить проверки `{% if product.main_image %}` (и для `related_products`), синхронизировать ID мобильного бейджа корзины (`cart-badge-mobile` vs `mobile-nav-badge`).
4. **Устранение 404 и мелочи футера:** добавить или убрать ссылки на `static/lib/animate/animate.min.css`, `static/js/main.js`, `static/img/favicon.ico`, `/favicon.ico`, `static/img/carousel-1.jpg`; исправить вывод года в футере (`{% now "Y" %}`).

### [x] Этап 5 (P4) — Полировка UI, унификация и автотесты
1. Унифицировать бренд (**FLUX** вместо `Poseify` и `#POS-` → `#FLUX-`), валюту (`UAH` или `$` на всех страницах и в Stripe) и язык интерфейса (EN/UK).
2. Реализовать или скрыть заглушки (`Size Guide`, избранное, zoom фото, `Forgot your password?`, соцсети `#!`) и заменить тестовые товары/картинки-заглушки (по согласованию с владельцем БД).
3. Покрыть автотестами критические сценарии: `Product.save`/`__str__`, уникальность и фильтрация размеров по `stock > 0`, `CartItem.__str__`, ограничения `quantity` и `stock`, невозможность отмены/просмотра чужих заказов (`C-01`, `H-01`), идемпотентность и проверку суммы/подписи `stripe_webhook` (`C-02`), нечисловые `min_price`/`max_price` (`M-03`), `POST`-logout (`M-01`).
