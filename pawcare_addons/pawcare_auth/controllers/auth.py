# -*- coding: utf-8 -*-
import re
from urllib.parse import quote_plus
from markupsafe import escape
from odoo import http
from odoo.http import request
from odoo.exceptions import AccessDenied
from odoo.addons.web.controllers.home import Home
from odoo.addons.auth_signup.controllers.main import AuthSignupHome
from ..models.res_users import pawcare_safe_redirect_url

EMAIL_RE = re.compile(r'^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$')
PHONE_ALLOWED_RE = re.compile(r'^[+\d\s\-()]+$')
_COMMON_WEAK_PASSWORDS = {
    'password', 'password1', 'password123', 'pass1234', 'admin123', 'welcome1',
    'welcome123', 'qwerty123', 'letmein123', 'pawcare123', '12345678', '123456789',
}

_SAFE_ERROR_MAP = {
    'verify_invalid': 'Verification link is invalid or expired. You can request a new link below.',
    'reset_invalid': 'This password reset link is invalid or has expired. Please request a new one.',
    'session_expired': 'Your session has expired. Please sign in again.',
    'unauthorized': 'Please sign in with an authorized account to access that page.',
}


_ROLE_LABELS = {
    'auto': 'Auto-detect Role',
    'admin': 'Admin / Clinic Manager',
    'front_desk': 'Front Desk',
    'vet': 'Veterinarian',
    'groomer': 'Groomer',
    'caretaker': 'Boarding Caretaker',
    'pharmacy': 'Pharmacist',
    'pet_parent': 'Pet Parent',
}


_SIGNUP_ROLE_OPTIONS = (
    ('pet_parent', 'Pet Parent (Instant Portal Access)'),
    ('front_desk', 'Front Desk Staff (Admin Approval Required)'),
    ('vet', 'Veterinarian (Admin Approval Required)'),
    ('groomer', 'Groomer (Admin Approval Required)'),
    ('caretaker', 'Boarding Caretaker (Admin Approval Required)'),
    ('pharmacy', 'Pharmacist (Admin Approval Required)'),
    ('manager', 'Clinic Manager / Admin (Admin Approval Required)'),
)
_STAFF_REQUEST_ROLES = {'front_desk', 'vet', 'groomer', 'caretaker', 'pharmacy', 'manager'}


def _role_matches_tab(selected_role, actual_role):
    if not selected_role or selected_role == 'auto':
        return True
    if selected_role == 'admin':
        return actual_role in ('admin', 'manager')
    return selected_role == actual_role


def _client_ip():
    return request.httprequest.environ.get('HTTP_X_FORWARDED_FOR', request.httprequest.remote_addr or '').split(',')[0].strip()


def _clean_text(val, max_len=120):
    s = re.sub(r'[\x00-\x1f\x7f]+', ' ', str(val or '')).strip()
    return s[:max_len]


def _phone_digits_ok(mobile):
    if not mobile or not PHONE_ALLOWED_RE.match(mobile):
        return False
    digits = re.sub(r'\D', '', mobile)
    return 10 <= len(digits) <= 15


def _password_strength_ok(pw, email=''):
    if not pw or len(pw) < 8 or len(pw) > 128:
        return False
    if pw.strip() != pw and len(pw.strip()) < 8:
        return False
    if not (any(c.isupper() for c in pw) and any(c.islower() for c in pw) and any(c.isdigit() for c in pw)):
        return False
    low = pw.lower()
    if low in _COMMON_WEAK_PASSWORDS:
        return False
    if email and '@' in email:
        local = email.split('@', 1)[0].lower()
        if len(local) >= 4 and local in low:
            return False
    return True


class PawcareHomeRedirect(Home):
    """Ensure root / and native /web/login enforce PawCare auth and role-based redirects."""

    @http.route('/', type='http', auth='public', website=True)
    def index(self, **kw):
        if request.session.uid and not request.env.user._is_public():
            return request.redirect(request.env.user.pawcare_get_landing_url())
        return request.redirect('/pawcare/login')

    def _login_redirect(self, uid, redirect=None):
        user = request.env['res.users'].sudo().browse(uid).exists()
        safe = pawcare_safe_redirect_url(redirect, user=user)
        if safe:
            return safe
        if user:
            return user.pawcare_get_landing_url()
        return super()._login_redirect(uid, redirect=redirect)


class PawcareAuthSignupOverride(AuthSignupHome):
    """Route uninvited public /web/signup traffic through PawCare Pet Parent-only signup."""

    @http.route()
    def web_auth_signup(self, *args, **kw):
        if not kw.get('token') and not request.params.get('token'):
            return request.redirect('/pawcare/signup')
        return super().web_auth_signup(*args, **kw)


class PawcareAuthController(http.Controller):

    def _send_mail_safe(self, email_to, subject, body_html, login_id=''):
        try:
            mail = request.env['mail.mail'].sudo().create({
                'subject': subject,
                'email_to': email_to,
                'body_html': body_html,
            })
            mail.send()
            state = mail.state or 'unknown'
            accepted = state in ('sent', 'received')
            if not accepted:
                request.env['pawcare.auth.log'].log_event(
                    'mail_failed', login_id or email_to, _client_ip(),
                    notes=f'Mail state={state}',
                )
            return {'accepted': accepted, 'state': state}
        except Exception:
            request.env['pawcare.auth.log'].log_event(
                'mail_failed', login_id or email_to, _client_ip(),
                notes='Mail send raised exception',
            )
            return {'accepted': False, 'state': 'exception'}

    def _render_login(self, mode='login', error='', success='', redirect_url='', login_val='', reset_token='', selected_role='auto'):
        role_key = selected_role if selected_role in _ROLE_LABELS else 'auto'
        resp = request.render('pawcare_auth.login_page', {
            'redirect': redirect_url,
            'error': error,
            'success': success,
            'mode': mode,
            'login_val': login_val,
            'reset_token': reset_token,
            'selected_role': role_key,
        })
        resp.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
        resp.headers['Pragma'] = 'no-cache'
        return resp

    # ============================================================
    # PAGE 1: LOGIN (+ inline Forgot Password / Reset / Resend Verify)
    # ============================================================
    @http.route(['/pawcare/login'], type='http', auth='public', website=True, methods=['GET', 'POST'], csrf=True)
    def pawcare_login(self, **post):
        raw_next = post.get('redirect') or request.params.get('redirect') or ''

        if request.httprequest.method == 'GET':
            if request.session.uid and not request.env.user._is_public():
                safe_authed = pawcare_safe_redirect_url(raw_next, user=request.env.user)
                return request.redirect(safe_authed or request.env.user.pawcare_get_landing_url())
            safe_next = pawcare_safe_redirect_url(raw_next)
            err_code = (post.get('err') or '').strip()
            reg_code = (post.get('registered') or '').strip()
            role_param = (post.get('role') or 'auto').strip()
            if role_param == 'manager':
                role_param = 'admin'
            if role_param not in _ROLE_LABELS:
                role_param = 'auto'
            success_msg = (
                'Account created successfully! Please check your email to verify your account, then sign in.' if reg_code == '1'
                else ('Account created successfully! You can sign in below.' if reg_code == 'mail_pending'
                      else ('Staff access request submitted! Once a Clinic Administrator approves and activates your account, sign in below.' if reg_code == 'staff_pending'
                            else ('Email verified! You can now sign in.' if post.get('verified')
                                  else ('You have been signed out safely.' if post.get('logged_out')
                                        else ('Password reset successfully. Please sign in.' if post.get('reset_ok') else '')))))
            )
            return self._render_login(
                mode='login',
                error=_SAFE_ERROR_MAP.get(err_code, ''),
                success=success_msg,
                redirect_url=safe_next,
                selected_role=role_param,
            )

        login = _clean_text(post.get('login'), max_len=120)
        password = post.get('password') or ''
        remember = bool(post.get('remember_me'))
        selected_role = (post.get('selected_role') or 'auto').strip()
        if selected_role not in _ROLE_LABELS:
            selected_role = 'auto'
        ip = _client_ip()
        AuthLog = request.env['pawcare.auth.log'].sudo()
        safe_next = pawcare_safe_redirect_url(raw_next)

        if not login or not password:
            return self._render_login(
                error='Please enter both your email/username and password.',
                redirect_url=safe_next,
                login_val=login,
                selected_role=selected_role,
            )

        if AuthLog.is_rate_limited(login_identifier=login, ip_address=ip):
            AuthLog.log_event('login_blocked', login, ip, notes='Too many failed attempts')
            return self._render_login(
                error='Too many failed login attempts. Please wait 15 minutes or reset your password.',
                redirect_url=safe_next,
                login_val=login,
                selected_role=selected_role,
            )

        try:
            credential = {'login': login, 'password': password, 'type': 'password'}
            auth_info = request.session.authenticate(request.env, credential)
            uid = auth_info['uid']
            user = request.env['res.users'].sudo().browse(uid)
            actual_role = user.pawcare_get_primary_role()

            # Server-side role-tab check: never trust client role; never grant extra privileges
            if not _role_matches_tab(selected_role, actual_role):
                request.session.logout(keep_db=True)
                AuthLog.log_event('login_failed', login, ip, user_id=uid, notes=f'Role tab mismatch: selected={selected_role}')
                return self._render_login(
                    error=f'This account does not have access to the "{_ROLE_LABELS[selected_role]}" workspace. Choose the correct role or select "All Roles".',
                    redirect_url=safe_next,
                    login_val=login,
                    selected_role=selected_role,
                )

            require_verify = request.env['ir.config_parameter'].sudo().get_param('pawcare.require_email_verification', 'False') == 'True'
            if require_verify and not user.pawcare_email_verified and user.has_group('base.group_portal'):
                request.session.logout(keep_db=True)
                return self._render_login(
                    error='Please verify your email address before signing in. You can resend the verification link below.',
                    redirect_url=safe_next,
                    login_val=login,
                    selected_role=selected_role,
                )

            AuthLog.log_event('login_success', login, ip, user_id=uid, notes=f'role={actual_role}; via /pawcare/login')
            target = pawcare_safe_redirect_url(raw_next, user=user) or user.pawcare_get_landing_url()
            response = request.redirect(target)
            if remember:
                # Odoo 19 Session has no .lifetime attribute; persist cookie securely on response
                response.set_cookie(
                    'session_id',
                    request.session.sid,
                    max_age=60 * 60 * 24 * 14,  # 14 days
                    httponly=True,
                    samesite='Lax',
                    secure=request.httprequest.is_secure,
                )
            return response
        except AccessDenied:
            AuthLog.log_event('login_failed', login, ip, notes='Invalid credentials or inactive account')
            return self._render_login(
                error='Invalid email/username or password. Please try again.',
                redirect_url=safe_next,
                login_val=login,
                selected_role=selected_role,
            )

    @http.route(['/pawcare/forgot-password'], type='http', auth='public', website=True, methods=['POST'], csrf=True)
    def pawcare_forgot_password(self, **post):
        email = _clean_text(post.get('email'), max_len=120).lower()
        ip = _client_ip()
        AuthLog = request.env['pawcare.auth.log'].sudo()
        generic_msg = 'If an account matches that email, a single-use password reset link has been requested (valid for 30 minutes).'

        if not email or not EMAIL_RE.match(email):
            return self._render_login(mode='forgot', error='Please enter a valid email address.')

        if AuthLog.is_event_rate_limited(('password_reset_req', 'forgot_blocked'), login_identifier=email, ip_address=ip, max_attempts=3, window_minutes=15, ip_multiplier=3):
            AuthLog.log_event('forgot_blocked', email, ip, notes='Reset request rate limit exceeded')
            return self._render_login(mode='login', success=generic_msg)

        user = request.env['res.users'].sudo().search([('active', '=', True), ('login', '=ilike', email)], limit=1)
        if not user:
            user = request.env['res.users'].sudo().search([('active', '=', True), ('partner_id.email', '=ilike', email)], limit=1)
        if user:
            raw_tok = request.env['pawcare.auth.token'].issue_reset_token(user, ttl_minutes=30)
            base_url = request.env['ir.config_parameter'].sudo().get_param('web.base.url', '').rstrip('/')
            reset_url = f'{base_url}/pawcare/reset-password?token={quote_plus(raw_tok)}'
            self._send_mail_safe(
                user.email or email,
                'PawCare Password Reset Request',
                f'<p>Hello {escape(user.name)},</p><p>Click below to reset your PawCare password (link expires in 30 minutes and can be used once):</p><p><a href="{escape(reset_url)}">Reset My Password</a></p>',
                login_id=user.login,
            )
            AuthLog.log_event('password_reset_req', email, ip, user_id=user.id)

        return self._render_login(mode='login', success=generic_msg)

    @http.route(['/pawcare/resend-verification'], type='http', auth='public', website=True, methods=['POST'], csrf=True)
    def pawcare_resend_verification(self, **post):
        email = _clean_text(post.get('email'), max_len=120).lower()
        ip = _client_ip()
        AuthLog = request.env['pawcare.auth.log'].sudo()
        generic_msg = 'If an unverified Pet Parent account matches that email, a fresh verification link has been requested.'

        if not email or not EMAIL_RE.match(email):
            return self._render_login(mode='resend', error='Please enter a valid email address.')

        if AuthLog.is_event_rate_limited('resend_verify', login_identifier=email, ip_address=ip, max_attempts=3, window_minutes=30, ip_multiplier=2):
            return self._render_login(mode='login', success=generic_msg)

        user = request.env['res.users'].sudo().search([
            ('active', '=', True),
            ('login', '=ilike', email),
            ('pawcare_email_verified', '=', False),
        ], limit=1)
        if user and user.has_group('base.group_portal'):
            raw_tok = user.pawcare_issue_verify_token(ttl_hours=24)
            base_url = request.env['ir.config_parameter'].sudo().get_param('web.base.url', '').rstrip('/')
            verify_url = f'{base_url}/pawcare/verify-email?token={quote_plus(raw_tok)}'
            self._send_mail_safe(
                user.email or email,
                'PawCare — Verify Your Email Address',
                f'<p>Hello {escape(user.name)},</p><p>Please verify your PawCare email address:</p><p><a href="{escape(verify_url)}">Verify Email Address</a></p>',
                login_id=user.login,
            )
            AuthLog.log_event('resend_verify', email, ip, user_id=user.id)

        return self._render_login(mode='login', success=generic_msg)

    @http.route(['/pawcare/reset-password'], type='http', auth='public', website=True, methods=['GET', 'POST'], csrf=True)
    def pawcare_reset_password(self, **post):
        ip = _client_ip()
        AuthLog = request.env['pawcare.auth.log'].sudo()
        if AuthLog.is_event_rate_limited('reset_blocked', ip_address=ip, max_attempts=10, window_minutes=15, ip_multiplier=1):
            return self._render_login(
                mode='forgot',
                error='Too many invalid password reset attempts. Please try again later.',
            )

        token = (post.get('token') or request.params.get('token') or '').strip()
        tok_rec = request.env['pawcare.auth.token'].validate_reset_token(token)
        if not tok_rec:
            AuthLog.log_event('reset_blocked', '', ip, notes='Invalid or expired reset token')
            return self._render_login(mode='forgot', error=_SAFE_ERROR_MAP['reset_invalid'])

        if request.httprequest.method == 'GET':
            return self._render_login(mode='reset', reset_token=token)

        pw = post.get('password') or ''
        pw2 = post.get('confirm_password') or ''
        if pw != pw2:
            return self._render_login(mode='reset', error='Passwords do not match.', reset_token=token)
        user = tok_rec.user_id
        if not _password_strength_ok(pw, email=user.login):
            return self._render_login(
                mode='reset',
                error='Use 8–128 characters with uppercase, lowercase, a number, and do not reuse common words or your email.',
                reset_token=token,
            )

        user.sudo().write({'password': pw})
        request.env['pawcare.auth.token'].invalidate_user_tokens(user)
        AuthLog.log_event('password_reset_done', user.login, ip, user_id=user.id)
        if request.session.uid:
            request.session.logout(keep_db=True)
        return request.redirect('/pawcare/login?reset_ok=1')

    # ============================================================
    # PAGE 2: PUBLIC SIGN UP (Strictly Pet Parent / Customer ONLY)
    # ============================================================
    @http.route(['/pawcare/signup'], type='http', auth='public', website=True, methods=['GET', 'POST'], csrf=True)
    def pawcare_signup(self, **post):
        if request.httprequest.method == 'GET':
            if request.session.uid and not request.env.user._is_public():
                return request.redirect(request.env.user.pawcare_get_landing_url())
            resp = request.render('pawcare_auth.signup_page', {
                'error': '',
                'success': '',
                'form': {},
            })
            resp.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
            resp.headers['Pragma'] = 'no-cache'
            return resp

        ip = _client_ip()
        AuthLog = request.env['pawcare.auth.log'].sudo()

        # Honeypot anti-bot field (must stay empty for humans)
        if (post.get('website_url') or '').strip():
            AuthLog.log_event('signup_blocked', '', ip, notes='Honeypot triggered')
            return request.render('pawcare_auth.signup_page', {
                'error': '',
                'success': 'Registration request received. Please check your email if eligible.',
                'form': {},
            })

        if AuthLog.is_event_rate_limited(('signup', 'signup_blocked'), ip_address=ip, max_attempts=5, window_minutes=60, ip_multiplier=1):
            AuthLog.log_event('signup_blocked', '', ip, notes='Signup IP rate limit exceeded')
            return request.render('pawcare_auth.signup_page', {
                'error': 'Too many registration attempts from this network. Please try again later.',
                'success': '',
                'form': {},
            })

        full_name = _clean_text(post.get('full_name'), max_len=120)
        email = _clean_text(post.get('email'), max_len=120).lower()
        mobile = _clean_text(post.get('mobile'), max_len=24)
        address = _clean_text(post.get('address'), max_len=250)
        requested_role = (post.get('requested_role') or 'pet_parent').strip()
        if requested_role not in dict(_SIGNUP_ROLE_OPTIONS):
            requested_role = 'pet_parent'
        password = post.get('password') or ''
        confirm_password = post.get('confirm_password') or ''
        terms = bool(post.get('terms'))
        form_keep = {'full_name': full_name, 'email': email, 'mobile': mobile, 'address': address, 'requested_role': requested_role}

        # Server-side validations (NEVER grants staff/internal permissions from public signup!)
        if len(full_name) < 2:
            return request.render('pawcare_auth.signup_page', {'error': 'Please enter your full name (2–120 characters).', 'success': '', 'form': form_keep})
        if not EMAIL_RE.match(email):
            return request.render('pawcare_auth.signup_page', {'error': 'Please enter a valid email address.', 'success': '', 'form': form_keep})
        if not _phone_digits_ok(mobile):
            return request.render('pawcare_auth.signup_page', {'error': 'Please enter a valid mobile number (10–15 digits).', 'success': '', 'form': form_keep})
        if not _password_strength_ok(password, email=email):
            return request.render('pawcare_auth.signup_page', {'error': 'Password must be 8–128 characters with uppercase, lowercase, a number, and not match common words or your email.', 'success': '', 'form': form_keep})
        if password != confirm_password:
            return request.render('pawcare_auth.signup_page', {'error': 'Password and Confirm Password do not match.', 'success': '', 'form': form_keep})
        if not terms:
            return request.render('pawcare_auth.signup_page', {'error': 'Please accept the Terms & Conditions and Privacy Policy to create your account.', 'success': '', 'form': form_keep})

        # Staff role selected -> record approval request ONLY (never auto-create privileged account!)
        if requested_role in _STAFF_REQUEST_ROLES:
            AuthLog.log_event(
                'staff_access_req',
                email,
                ip,
                notes=f'Requested role={requested_role}; name={full_name}; phone={mobile}',
            )
            login_role_chip = 'admin' if requested_role == 'manager' else requested_role
            return request.redirect(f'/pawcare/login?registered=staff_pending&role={login_role_chip}')

        Users = request.env['res.users'].sudo()
        Partner = request.env['res.partner'].sudo()
        # Prevent duplicate accounts AND prevent hijacking existing unlinked clinic/staff res.partner records
        if Users.search_count([('login', '=ilike', email)]) or Partner.search_count([('email', '=ilike', email)]):
            AuthLog.log_event('signup_blocked', email, ip, notes='Duplicate email or existing contact conflict')
            return request.render('pawcare_auth.signup_page', {
                'error': 'We could not register with this email address. If you already have an account or clinic profile, please sign in, reset your password, or contact reception for a portal invitation.',
                'success': '',
                'form': form_keep,
            })

        partner = Partner.create({
            'name': full_name,
            'email': email,
            'phone': mobile,
            'street': address or False,
            'is_pet_parent': True,
        })

        # HARD-LOCKED customer portal groups only — never staff/manager/admin!
        portal_grp = request.env.ref('base.group_portal')
        pet_parent_grp = request.env.ref('pawcare_core.group_pawcare_pet_parent')
        user = Users.create({
            'name': full_name,
            'login': email,
            'email': email,
            'password': password,
            'partner_id': partner.id,
            'group_ids': [(6, 0, [portal_grp.id, pet_parent_grp.id])],
        })

        verify_token = user.pawcare_issue_verify_token(ttl_hours=24)
        base_url = request.env['ir.config_parameter'].sudo().get_param('web.base.url', '').rstrip('/')
        verify_url = f'{base_url}/pawcare/verify-email?token={quote_plus(verify_token)}'
        mail_res = self._send_mail_safe(
            email,
            'Welcome to PawCare — Verify Your Email',
            f'<p>Welcome to the PawCare Family, {escape(full_name)}!</p><p>Please verify your email address:</p><p><a href="{escape(verify_url)}">Verify Email Address</a></p>',
            login_id=email,
        )
        AuthLog.log_event('signup', email, ip, user_id=user.id, notes=f"Public portal signup; mail_accepted={mail_res['accepted']}")

        if mail_res['accepted']:
            return request.redirect('/pawcare/login?registered=1&role=pet_parent')
        return request.redirect('/pawcare/login?registered=mail_pending&role=pet_parent')

    @http.route(['/pawcare/verify-email'], type='http', auth='public', website=True)
    def pawcare_verify_email(self, token='', **kw):
        user = request.env['res.users'].pawcare_consume_verify_token(token)
        if not user:
            request.env['pawcare.auth.log'].log_event('verify_failed', '', _client_ip(), notes='Invalid or expired verify token')
            return request.redirect('/pawcare/login?err=verify_invalid')
        request.env['pawcare.auth.log'].log_event('email_verified', user.login, _client_ip(), user_id=user.id)
        return request.redirect('/pawcare/login?verified=1')

    @http.route(['/pawcare/logout'], type='http', auth='public', website=True, methods=['GET', 'POST'])
    def pawcare_logout(self, **kw):
        if request.session.uid:
            request.env['pawcare.auth.log'].log_event('logout', request.env.user.login, _client_ip(), user_id=request.session.uid)
        request.session.logout(keep_db=True)
        return request.redirect('/pawcare/login?logged_out=1')
