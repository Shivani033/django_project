# NeighborCoop — Cooperative Gig Services Platform (Django)

A clean, pure-Django web platform for **Household & Community Cooperative Services** built strictly with Django's built-in features (no third-party packages or external frontend frameworks), aligned with **INT253: Web Development in Python Using Django**.

## Quick Start

```bash
# 1. Activate the virtual environment
source .venv/bin/activate

# 2. Apply database migrations
python manage.py migrate

# 3. Seed sample cooperative categories, members, gigs, and bookings
python manage.py seed_data

# 4. Run the automated test suite
python manage.py test

# 5. Start the development server
python manage.py runserver
```

Open `http://127.0.0.1:8000/` in your browser.

### Demo Accounts (from `seed_data`)
- **Admin (`/admin/`):** `coopadmin` / `Admin@1234`
- **Service Provider:** `ramesh` / `Coop@1234` (or `meera` / `Coop@1234`)
- **Community Member:** `ananya` / `Coop@1234`

## Project Structure

- `coop_gig/` — Project configuration (`settings.py`, `urls.py`, error handlers)
- `services/` — Core gig marketplace app (models, forms, views, URLs, admin, tests, `seed_data` command)
- `accounts/` — Member registration, login/logout, profiles, groups, sessions & cookies
- `templates/` — Base template inheritance, reusable includes, custom `403`/`404`/`500` pages
- `static/css/style.css` — Custom responsive CSS served via `django.contrib.staticfiles`

## INT253 Syllabus Mapping

| Unit / CO | Django Feature Demonstrated | Location |
|---|---|---|
| **Unit I / CO1** | Project & app setup, `manage.py` commands, `seed_data` | `coop_gig/`, `services/`, `accounts/` |
| **Unit II / CO2** | Function views, path params (`<int:gig_id>`, `<slug:category_slug>`), regex `re_path` (`/gigs/code/PL-101/`), `403`/`404`/`500` handlers | `services/urls.py`, `services/views.py` |
| **Unit III / CO3** | Template inheritance (`base.html`), `{% for %}`/`{% empty %}`, `{% if %}`, filters, `LOGGING`, `TestCase` | `templates/`, `services/tests.py`, `accounts/tests.py` |
| **Unit IV / CO4** | GET filter form, POST forms, `{% csrf_token %}`, POST-Redirect-GET, `clean_<field>()` validation | `services/forms.py`, `accounts/forms.py` |
| **Unit V / CO5** | Relational models with `ForeignKey`/`OneToOneField`, migrations, ORM (`annotate`/`aggregate`/`select_related`), Django Admin actions, `Providers`/`Members` groups & permissions, SQLite DB config | `services/models.py`, `services/admin.py`, `coop_gig/settings.py` |
| **Unit VI / CO6** | Browser cookies (`coop_area`), Django sessions (`recent_gigs`, `preferred_area`), user auth, `@login_required`, login/logout views | `accounts/views.py`, `services/views.py` |
