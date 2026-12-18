
# VORTEX VPN – LIVE USAGE CHECKER ULTIMATE PRO

A self-hosted VPN subscription and live traffic monitoring platform built with Python, Flask and 3X-UI API compatibility adapters.

## Features

- Passwordless customer access links
- Secure subscription URL storage
- Encrypted 3X-UI panel credentials
- Customer-specific panel and client mapping
- Live upload and download traffic monitoring
- Traffic speed calculation from counter differences
- Traffic history storage
- 3X-UI API adapter architecture
- Responsive VORTEX dashboard
- SQLite database
- Docker deployment
- Ubuntu and Debian installer
- GitHub Actions automated tests

## Architecture

```text
Customer
   |
   v
Subscription URL
   |
   v
VORTEX Backend
   |
   +---- Encrypted Subscription Storage
   |
   +---- Secret Access Token
   |
   +---- Customer Panel Connection
   |
   +---- 3X-UI Compatibility Adapter
   |
   v
Traffic Monitoring
   |
   v
VORTEX Dashboard
```

## Requirements

- Ubuntu or Debian server
- Python 3.12 or Docker
- Public HTTPS domain
- 3X-UI panel with supported API access
- Valid subscription URL
- Public DNS pointing to your server

## Quick Installation

Run the installer as root:

```bash
bash <(curl -fsSL https://raw.githubusercontent.com/Haanee0/vortex-live-usage-checker/main/install.sh)
```

The installer asks for:

1. Usage checker domain
2. SSL certificate email

It installs Docker, Nginx, configures HTTPS and starts the application.

**Important:** The installer has not yet been verified on a production VPS. Test it on a clean server before using it for customers.

## Manual Docker Installation

Clone the repository:

```bash
git clone https://github.com/Haanee0/vortex-live-usage-checker.git

cd vortex-live-usage-checker
```

Create environment configuration:

```bash
cp .env.example .env
```

Generate encryption keys:

```bash
python3 -c "import secrets; print(secrets.token_hex(48))"
```

Generate Fernet keys:

```bash
python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Set separate values for:

```env
SECRET_KEY=
SUBSCRIPTION_ENCRYPTION_KEY=
PANEL_ENCRYPTION_KEY=

PUBLIC_BASE_URL=https://usage.example.com

APP_ENV=production
DEBUG=false
```

Never commit real secrets to GitHub.

Start the application:

```bash
docker compose up -d --build
```

Check application health:

```bash
curl http://127.0.0.1:5000/api/health
```

## API Endpoints

| Endpoint | Method | Description |
|---|---|---|
| `/` | GET | Dashboard |
| `/api/health` | GET | Backend health |
| `/api/config` | GET | Public application configuration |
| `/api/subscription/connect` | POST | Connect subscription |
| `/api/panel/connect/<token>` | POST | Connect 3X-UI panel |
| `/api/usage/<token>/live` | GET | Live usage |
| `/api/usage/<token>/history` | GET | Traffic history |
| `/usage/<token>` | GET | Direct customer dashboard |

## Security

- Passwordless secret access tokens
- SHA-256 token hash storage
- Fernet encryption for stored credentials
- Customer ownership verification
- HTTPS-only panel connections
- Private and reserved IP validation
- Redirect blocking
- Response size limits
- No-cache headers for sensitive endpoints

Anyone who possesses a customer's secret access URL may access that customer's dashboard. Keep these URLs private.

## 3X-UI Compatibility

VORTEX uses a version-adapter architecture.

Compatibility depends on the actual 3X-UI build, API response format, authentication behavior and traffic endpoint.

Not every 3X-UI version has been tested. Verify compatibility before production use.

Subscription links alone do not provide reliable live traffic counters. A working panel connection and client mapping are required.

## Automated Tests

Run:

```bash
python -m unittest discover -s tests -v
```

GitHub Actions runs the configured tests on pushes and pull requests to `main`.

## Project Structure

```text
vortex-live-usage-checker/
├── api/
├── core/
├── database/
├── deploy/
├── static/
│   ├── css/
│   ├── js/
│   └── images/
├── templates/
├── tests/
├── .github/
│   └── workflows/
├── app.py
├── config.py
├── requirements.txt
├── Dockerfile
├── docker-compose.yml
├── install.sh
├── uninstall.sh
├── README.md
└── LICENSE
```

## Support

Telegram: [@VORTEX_VPN_AD](https://t.me/VORTEX_VPN_AD)

## License

This project is licensed under the MIT License. See `LICENSE`.
