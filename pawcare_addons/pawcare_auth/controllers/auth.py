# -*- coding: utf-8 -*-
import re
from urllib.parse import quote_plus
from odoo import http, _
from odoo.http import request
from odoo.exceptions import AccessDenied
from odoo.addons.web.controllers.home import Home
from ..models.res_users import pawcare_safe_redirect_url

EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
PHONE_RE = re.compile(r'^[+\d\s\-()]{10,18}$')


def _client_ip():
    return request.httprequest.environ.get('HTTP_X_FORWARDED_FOR', request.httprequest.remote_addr or '').split(',')[0].strip()


def _password_strength_ok(pw):
    return (
        len(pw) >= 8
        and any(c.isupper() for c in pw)
        and any(c.islower() for c in pw)
        and any(c.isdigit() for c in pw)
    )


class PawcareHomeRedirect(Home):
    """Ensure native /web/login also enforces server-side role-based redirects."""

    def _login_redirect(self, uid, redirect=None):
        safe = pawcare_safe_redirect_url(redirect)
        if safe:
            return safe
        user = request.env['res.users'].sudo().browse(uid).exists()
        if user:
            return user.pawcare_get_landing_url()
        return super()._login_redirect(uid, redirect=redirect)


class PawcareAuthController(http.Controller):

    def _send_mail_safe(self, email_to, subject, body_html):
        try:
            mail = request.env['mail.mail'].sudo().create({
                'subject': subject,
                'email_to': email_to,
                'body_html': body_html,
            })
            mail.send()
            return True
        except Exception:
            return False

    # ============================================================
    # PAGE 1: LOGIN (+ inline Forgot Password / Reset Token)
    # ============================================================
    @http.route(['/pawcare/login'], type='http', auth='public', website=True, methods=['GET', 'POST'], csrf=True)
    def pawcare_login(self, **post):
        raw_next = post.get('redirect') or request.params.get('redirect') or ''
        safe_next = pawcare_safe_redirect_url(raw_next)

        if request.httprequest.method == 'GET':
            if request.session.uid and not request.env.user._is_public():
                return request.redirect(safe_next or request.env.user.pawcare_get_landing_url())
            return request.render('pawcare_auth.login_page', {
                'redirect': safe_next,
                'error': post.get('error') or '',
                'success': (
                    'Email verified! You can now sign in.' if post.get('verified')
                    else ('You have been signed out safely.' if post.get('logged_out')
                          else ('Password reset successfully. Please sign in.' if post.get('reset_ok') else ''))
                ),
                'mode': 'login',
                'login_val': '',
            })

        login = (post.get('login') or '').strip()
        password = post.get('password') or ''
        remember = bool(post.get('remember_me'))
        ip = _client_ip()
        AuthLog = request.env['pawcare.auth.log'].sudo()

        if not login or not password:
            return request.render('pawcare_auth.login_page', {
                'redirect': safe_next,
                'error': 'Please enter both your email/username and password.',
                'success': '',
                'mode': 'login',
                'login_val': login,
            })

        if AuthLog.is_rate_limited(login_identifier=login, ip_address=ip):
            AuthLog.log_event('login_blocked', login, ip, notes='Too many failed attempts')
            return request.render('pawcare_auth.login_page', {
                'redirect': safe_next,
                'error': 'Too many failed login attempts. Please wait 15 minutes or reset your password.',
                'success': '',
                'mode': 'login',
                'login_val': login,
            })

        try:
            credential = {'login': login, 'password': password, 'type': 'password'}
            auth_info = request.session.authenticate(request.env, credential)
            uid = auth_info['uid']
            user = request.env['res.users'].sudo().browse(uid)

            # Optionally enforce email verification for public signups when configured
            require_verify = request.env['ir.config_parameter'].sudo().get_param('pawcare.require_email_verification', 'False') == 'True'
            if require_verify and not user.pawcare_email_verified and user.has_group('base.group_portal'):
                request.session.logout(keep_db=True)
                return request.render('pawcare_auth.login_page', {
                    'redirect': safe_next,
                    'error': 'Please verify your email address using the link sent to your inbox before signing in.',
                    'success': '',
                    'mode': 'login',
                    'login_val': login,
                })

            if remember:
                request.session.lifetime = 60 * 60 * 24 * 14  # 14 days

            AuthLog.log_event('login_success', login, ip, user_id=uid, notes='Authenticated via /pawcare/login')
            target = safe_next or user.pawcare_get_landing_url()
            return request.redirect(target)
        except AccessDenied:
            AuthLog.log_event('login_failed', login, ip, notes='Invalid credentials')
            return request.render('pawcare_auth.login_page', {
                'redirect': safe_next,
                'error': 'Invalid email/username or password. Please try again.',
                'success': '',
                'mode': 'login',
                'login_val': login,
            })

    @http.route(['/pawcare/forgot-password'], type='http', auth='public', website=True, methods=['POST'], csrf=True)
    def pawcare_forgot_password(self, **post):
        email = (post.get('email') or '').strip().lower()
        ip = _client_ip()
        AuthLog = request.env['pawcare.auth.log'].sudo()
        # Always return generic message so attackers cannot enumerate accounts
        generic_msg = 'If an account matches that email, a single-use password reset link has been sent (valid for 30 minutes).'

        if not email or not EMAIL_RE.match(email):
            return request.render('pawcare_auth.login_page', {
                'redirect': '',
                'error': 'Please enter a valid email address.',
                'success': '',
                'mode': 'forgot',
                'login_val': '',
            })

        user = request.env['res.users'].sudo().search([('login', '=ilike', email)], limit=1)
        if not user:
            user = request.env['res.users'].sudo().search([('partner_id.email', '=ilike', email)], limit=1)
        if user:
            raw_tok = request.env['pawcare.auth.token'].issue_reset_token(user, ttl_minutes=30)
            base_url = request.env['ir.config_parameter'].sudo().get_param('web.base.url', '')
            reset_url = f'{base_url}/pawcare/reset-password?token={raw_tok}'
            self._send_mail_safe(
                user.email or email,
                'PawCare Password Reset Request',
                f'<p>Hello {user.name},</p><p>Click below to reset your PawCare password (link expires in 30 minutes and can be used once):</p><p><a href="{reset_url}">Reset My Password</a></p>',
            )
            AuthLog.log_event('password_reset_req', email, ip, user_id=user.id)

        return request.render('pawcare_auth.login_page', {
            'redirect': '',
            'error': '',
            'success': generic_msg,
            'mode': 'login',
            'login_val': '',
        })

    @http.route(['/pawcare/reset-password'], type='http', auth='public', website=True, methods=['GET', 'POST'], csrf=True)
    def pawcare_reset_password(self, **post):
        token = (post.get('token') or request.params.get('token') or '').strip()
        tok_rec = request.env['pawcare.auth.token'].validate_reset_token(token)
        if not tok_rec:
            return request.render('pawcare_auth.login_page', {
                'redirect': '',
                'error': 'This password reset link is invalid or has expired. Please request a new one.',
                'success': '',
                'mode': 'forgot',
                'login_val': '',
            })

        if request.httprequest.method == 'GET':
            return request.render('pawcare_auth.login_page', {
                'redirect': '',
                'error': '',
                'success': '',
                'mode': 'reset',
                'reset_token': token,
                'login_val': '',
            })

        pw = post.get('password') or ''
        pw2 = post.get('confirm_password') or ''
        if pw != pw2:
            return request.render('pawcare_auth.login_page', {
                'redirect': '',
                'error': 'Passwords do not match.',
                'success': '',
                'mode': 'reset',
                'reset_token': token,
                'login_val': '',
            })
        if not _password_strength_ok(pw):
            return request.render('pawcare_auth.login_page', {
                'redirect': '',
                'error': 'Password must be at least 8 characters with uppercase, lowercase, and a number.',
                'success': '',
                'mode': 'reset',
                'reset_token': token,
                'login_val': '',
            })

        user = tok_rec.user_id
        user.sudo().write({'password': pw})
        tok_rec.mark_used()
        request.env['pawcare.auth.log'].log_event('password_reset_done', user.login, _client_ip(), user_id=user.id)
        return request.redirect('/pawcare/login?reset_ok=1')

    # ============================================================
    # PAGE 2: PUBLIC SIGN UP (Strictly Pet Parent / Customer ONLY)
    # ============================================================
    @http.route(['/pawcare/signup'], type='http', auth='public', website=True, methods=['GET', 'POST'], csrf=True)
    def pawcare_signup(self, **post):
        if request.httprequest.method == 'GET':
            if request.session.uid and not request.env.user._is_public():
                return request.redirect(request.env.user.pawcare_get_landing_url())
            return request.render('pawcare_auth.signup_page', {
                'error': '',
                'success': '',
                'form': {},
            })

        full_name = (post.get('full_name') or '').strip()
        email = (post.get('email') or '').strip().lower()
        mobile = (post.get('mobile') or '').strip()
        address = (post.get('address') or '').strip()
        password = post.get('password') or ''
        confirm_password = post.get('confirm_password') or ''
        terms = bool(post.get('terms'))
        form_keep = {'full_name': full_name, 'email': email, 'mobile': mobile, 'address': address}

        # Server-side validations (intentionally ignores any client-supplied role/group field!)
        if len(full_name) < 2:
            return request.render('pawcare_auth.signup_page', {'error': 'Please enter your full name.', 'success': '', 'form': form_keep})
        if not EMAIL_RE.match(email):
            return request.render('pawcare_auth.signup_page', {'error': 'Please enter a valid email address.', 'success': '', 'form': form_keep})
        if not PHONE_RE.match(mobile):
            return request.render('pawcare_auth.signup_page', {'error': 'Please enter a valid mobile number (10–15 digits).', 'success': '', 'form': form_keep})
        if not _password_strength_ok(password):
            return request.render('pawcare_auth.signup_page', {'error': 'Password must be at least 8 characters with uppercase, lowercase, and a number.', 'success': '', 'form': form_keep})
        if password != confirm_password:
            return request.render('pawcare_auth.signup_page', {'error': 'Password and Confirm Password do not match.', 'success': '', 'form': form_keep})
        if not terms:
            return request.render('pawcare_auth.signup_page', {'error': 'Please accept the Terms & Conditions to create your account.', 'success': '', 'form': form_keep})

        Users = request.env['res.users'].sudo()
        if Users.search([('login', '=ilike', email)], limit=1):
            return request.render('pawcare_auth.signup_page', {'error': 'An account with this email already exists. Please sign in or reset your password.', 'success': '', 'form': form_keep})

        # Reuse unlinked existing customer res.partner if matching email, avoiding duplicate contacts
        Partner = request.env['res.partner'].sudo()
        existing_partner = Partner.search([('email', '=ilike', email)], limit=1)
        if existing_partner and Users.search([('partner_id', '=', existing_partner.id)], limit=1):
            return request.render('pawcare_auth.signup_page', {'error': 'An account is already linked to this email. Please sign in.', 'success': '', 'form': form_keep})

        if existing_partner:
            partner = existing_partner
            partner.write({
                'name': full_name,
                'phone': mobile,
                'street': address or partner.street,
                'is_pet_parent': True,
            })
        else:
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
        base_url = request.env['ir.config_parameter'].sudo().get_param('web.base.url', '')
        verify_url = f'{base_url}/pawcare/verify-email?token={verify_token}'
        self._send_mail_safe(
            email,
            'Welcome to PawCare — Verify Your Email',
            f'<p>Welcome to the PawCare Family, {full_name}!</p><p>Please verify your email address:</p><p><a href="{verify_url}">Verify Email Address</a></p>',
        )
        request.env['pawcare.auth.log'].log_event('signup', email, _client_ip(), user_id=user.id, notes='Public customer portal signup')

        return request.render('pawcare_auth.signup_page', {
            'error': '',
            'success': 'Account created successfully! Please check your email to verify your account, then sign in.',
            'form': {},
        })

    @http.route(['/pawcare/verify-email'], type='http', auth='public', website=True)
    def pawcare_verify_email(self, token='', **kw):
        user = request.env['res.users'].pawcare_consume_verify_token(token)
        if not user:
            return request.redirect('/pawcare/login?error=' + quote_plus('Verification link is invalid or expired.'))
        request.env['pawcare.auth.log'].log_event('email_verified', user.login, _client_ip(), user_id=user.id)
        return request.redirect('/pawcare/login?verified=1')

    @http.route(['/pawcare/logout'], type='http', auth='public', website=True)
    def pawcare_logout(self, **kw):
        if request.session.uid:
            request.env['pawcare.auth.log'].log_event('logout', request.env.user.login, _client_ip(), user_id=request.session.uid)
        request.session.logout(keep_db=True)
        return request.redirect('/pawcare/login?logged_out=1')
