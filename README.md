# FLUX — Clothing E-Commerce Store (Django)

A modern clothing e-commerce web application (**FLUX**) featuring a Ukrainian-language storefront, prices in Ukrainian hryvnia (**UAH / грн**), dynamic page navigation without full reloads (**HTMX**), an interactive slide-over shopping cart (**Alpine.js**), and payment integration via **Stripe Checkout**.

## Tech Stack

- **Backend:** Python 3.12+, Django 5.2.8
- **Database:** PostgreSQL 17 (`psycopg2-binary`)
- **Frontend:** Tailwind CSS (CDN), HTMX 1.9.10, Alpine.js 3.14.9
- **Payments:** Stripe Checkout & Webhooks (`stripe==17.2.0`)
- **Media:** `Pillow`

## Application Structure

| App | Purpose |
| --- | --- |
| `main` | Home page (banners, collections, new arrivals), catalog with combined filters and sorting, product detail page with dynamic sizes/stock, About, Contact |
| `cart` | Server-side cart tied to `session_key` (lazy creation only when adding an item + guest cart merge upon login) |
| `users` | Registration, email login, `POST`-only logout, user account dashboard, profile editing, latest order summary, and order history |
| `orders` | Checkout flow (`CheckoutView`) with server-side total recalculation, inventory checks, and stock restoration signal on cancellation |
| `payment` | Stripe Checkout session creation, idempotent webhook handler (`ProcessedStripeEvent`), protected success/cancel views |

## Quick Local Setup

```powershell
# 1. Create and activate a virtual environment
python -m venv venv
.\venv\Scripts\Activate.ps1

# 2. Install dependencies
pip install -r requirements.txt

# 3. Copy the environment variables template and fill in your values
Copy-Item .env.example .env
# For local HTTP development, make sure DEBUG=True is set in .env

# 4. Apply database migrations
cd dacp
python manage.py migrate

# 5. Start the local development server
python manage.py runserver 127.0.0.1:8000
```

> By default, settings.py enforces secure production settings (DEBUG=False, SECURE_SSL_REDIRECT=True, SESSION_COOKIE_SECURE=True, CSRF_COOKIE_SECURE=True, SECURE_HSTS_SECONDS=31536000). For local HTTP development, explicitly set DEBUG=True in .env.

## Key Resolved Vulnerabilities & Bugs

C-01 (Critical): Fixed IDOR and state-changing GET on /payment/stripe/cancel/; enforced ownership verification and @login_required, and made stock restoration atomic (select_for_update + F()).

C-02 (Critical): Hardened stripe_webhook with idempotency (ProcessedStripeEvent), payment_status == "paid" verification, uah currency and amount_total checks, unique stripe_payment_intent_id constraint, empty secret handling, and Event.to_dict() conversion for stripe-python 17.x.

C-03 (Critical): Moved DEBUG, ALLOWED_HOSTS, CSRF_TRUSTED_ORIGINS, SITE_URL, SECURE_SSL_REDIRECT, cookie flags, and HSTS into .env with secure production defaults; startup is blocked if SECRET_KEY is missing.

H-01 / H-02 / H-03 / H-04 (High): Secured stripe_success, added select_for_update() and server-side stock checks during checkout (line_items built strictly from order.items), replaced mark_safe with format_html in Django Admin, moved Alpine data into data-* attributes, eliminated internal exception leaks, and removed the broken heleket provider.

M-01..M-05, M-07 (Medium): Enforced POST-only logout, set disabled=True on OrderForm.email, added safe parsing for min_price/max_price, implemented lazy cart creation to prevent session bloating for anonymous visitors, removed outdated jquery-3.4.1, pinned Alpine.js (3.14.9), and added Vary: HX-Request along with dynamic CSRF handling via htmx:configRequest.

L-01..L-05 (Low): Added a HEX color allowlist (Product.color_hex), removed productSlug from JS, hardened cookie flags and security headers, moved ADMIN_URL to .env, replaced print() calls with logging, and implemented guest-to-user cart merging on login (merge_session_cart).

Production Recommendation (M-06): Configure rate limiting (e.g., at the Nginx/Cloudflare layer or via django-axes) on login, registration, and checkout endpoints.

### Verification & Automated Tests

```powershell
cd dacp

# Run the full test suite (main, cart, users, orders, payment)
python manage.py test main cart users orders payment --verbosity=2

# Verify production configuration (requires DEBUG=False, ALLOWED_HOSTS, and a 50+ char SECRET_KEY)
python manage.py check --deploy
```
