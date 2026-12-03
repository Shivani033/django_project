"""Pure-Python Razorpay Orders API and HMAC-SHA256 signature verification helper."""

import base64
import hashlib
import hmac
import json
import urllib.error
import urllib.request
from decimal import Decimal

from django.conf import settings


def create_razorpay_order(amount_inr, receipt):
    """Create a Razorpay Order in INR paise via Razorpay REST API."""
    key_id = getattr(settings, 'RAZORPAY_KEY_ID', '').strip()
    key_secret = getattr(settings, 'RAZORPAY_KEY_SECRET', '').strip()
    if not key_id or not key_secret:
        return None, 'Razorpay API keys are not configured.'

    amount_paise = int((Decimal(amount_inr) * 100).quantize(Decimal('1')))
    payload = json.dumps({
        'amount': amount_paise,
        'currency': 'INR',
        'receipt': receipt[:40],
        'payment_capture': 1,
    }).encode('utf-8')

    creds = base64.b64encode(f'{key_id}:{key_secret}'.encode('utf-8')).decode('ascii')
    req = urllib.request.Request(
        'https://api.razorpay.com/v1/orders',
        data=payload,
        method='POST',
        headers={
            'Authorization': f'Basic {creds}',
            'Content-Type': 'application/json',
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            return data, None
    except urllib.error.HTTPError as exc:
        body = exc.read().decode('utf-8', errors='replace')
        return None, f'Razorpay error ({exc.code}): {body}'
    except Exception as exc:
        return None, f'Unable to reach Razorpay: {exc}'


def verify_razorpay_signature(order_id, payment_id, signature):
    """Verify Razorpay Checkout payment signature using HMAC-SHA256."""
    key_secret = getattr(settings, 'RAZORPAY_KEY_SECRET', '').strip()
    if not key_secret or not order_id or not payment_id or not signature:
        return False

    message = f'{order_id}|{payment_id}'.encode('utf-8')
    expected = hmac.new(key_secret.encode('utf-8'), message, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature.strip())
