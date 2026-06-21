from django.shortcuts import render, redirect
from django.contrib.auth import authenticate, login, logout
from .forms import CustomerSignupForm, TrainerSignupForm
from .models import Trainer, Profile, Customer, OTPVerification, TrainerRegistration
from django.contrib.auth.models import User
import secrets
import hmac

from django.utils import timezone
from django.core.mail import send_mail
from django.contrib import messages
from django.db import IntegrityError
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_POST, require_http_methods
from django.contrib.auth.decorators import login_required
from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import ValidationError
from django.conf import settings

from .validators import (
    validate_first_name,
    validate_last_name,
    validate_signup_username,
    validate_trainer_registration_email,
    validate_password_strength,
    validate_password_confirmation,
    validate_phone_e164,
    validate_trainer_address,
)

import logging

logger = logging.getLogger(__name__)

OTP_PURPOSE_SIGNUP = 'signup'


def generate_otp_code():
    """Generate a cryptographically secure 6-digit OTP."""
    return str(secrets.randbelow(900000) + 100000)


def create_signup_otp(email):
    """Create a new OTP record for signup, replacing any existing ones."""
    OTPVerification.objects.filter(email=email, purpose=OTP_PURPOSE_SIGNUP).delete()
    otp_code = generate_otp_code()
    OTPVerification.objects.create(
        email=email,
        otp_code=otp_code,
        purpose=OTP_PURPOSE_SIGNUP,
    )
    return otp_code


def get_signup_data(request):
    return request.session.get('signup_data')


def clear_signup_session(request):
    for key in ('signup_data', 'otp_resend_count', 'otp_last_resend_at'):
        request.session.pop(key, None)


def can_resend_otp(request):
    """Enforce resend cooldown and maximum resend count."""
    resend_count = request.session.get('otp_resend_count', 0)
    max_resends = getattr(settings, 'OTP_MAX_RESENDS', 3)
    if resend_count >= max_resends:
        return False, 'Maximum OTP resend limit reached. Please start signup again.'

    last_resend = request.session.get('otp_last_resend_at')
    cooldown = getattr(settings, 'OTP_RESEND_COOLDOWN_SECONDS', 60)
    if last_resend:
        from datetime import datetime
        last_dt = datetime.fromisoformat(last_resend)
        if timezone.is_naive(last_dt):
            last_dt = timezone.make_aware(last_dt)
        elapsed = (timezone.now() - last_dt).total_seconds()
        if elapsed < cooldown:
            remaining = int(cooldown - elapsed)
            return False, f'Please wait {remaining} seconds before requesting another OTP.'

    return True, None


def record_otp_resend(request):
    request.session['otp_resend_count'] = request.session.get('otp_resend_count', 0) + 1
    request.session['otp_last_resend_at'] = timezone.now().isoformat()


def process_signup_form(request, form, role, template_name, extra_session=None):
    """Validate signup form, send OTP, and redirect to verification."""
    if request.method != 'POST':
        return render(request, template_name, {'form': form})

    form = form.__class__(request.POST)
    if not form.is_valid():
        return render(request, template_name, {'form': form})

    session_data = form.get_signup_session_data(role=role, extra=extra_session)
    request.session['signup_data'] = session_data
    request.session['otp_resend_count'] = 0
    request.session.pop('otp_last_resend_at', None)

    otp_code = create_signup_otp(session_data['email'])
    success, message = send_otp_email(
        session_data['email'],
        otp_code,
        session_data['first_name'],
    )

    if success:
        messages.success(request, f"OTP sent to {session_data['email']}. Please check your inbox.")
        return redirect('verify_otp')

    messages.error(request, f"Failed to send OTP: {message}")
    logger.error("OTP sending failed for %s: %s", session_data['email'], message)
    return render(request, template_name, {'form': form})

def send_otp_email(email, otp_code, display_name=""):
    """Send OTP email with proper error handling"""
    try:
        # Email subject and content
        subject = 'Your Fitness Hub Verification Code'
        
        # Create email content
        html_message = f"""
        <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto;">
            <div style="background: linear-gradient(135deg, #32cd32, #228b22); padding: 20px; text-align: center;">
                <h1 style="color: white; margin: 0;">Fitness Hub</h1>
                <p style="color: white; margin: 5px 0;">Your Fitness Journey Starts Here</p>
            </div>
            
            <div style="padding: 30px; background-color: #f9f9f9;">
                <h2 style="color: #333;">Verification Code</h2>
                <p>Hello {display_name or 'there'},</p>
                <p>Your verification code for Fitness Hub is:</p>
                
                <div style="background-color: #32cd32; color: white; font-size: 24px; font-weight: bold; 
                           text-align: center; padding: 15px; margin: 20px 0; border-radius: 5px; letter-spacing: 3px;">
                    {otp_code}
                </div>
                
                <p style="color: #666;">This code will expire in {settings.OTP_EXPIRY_MINUTES} minutes for security reasons.</p>
                <p style="color: #666;">If you didn't request this code, please ignore this email.</p>
                
                <hr style="border: 1px solid #eee; margin: 30px 0;">
                <p style="color: #999; font-size: 12px; text-align: center;">
                    © 2025 Fitness Hub. All rights reserved.
                </p>
            </div>
        </div>
        """
        
        # Plain text version
        plain_message = f"""
        Fitness Hub - Verification Code
        
        Hello {display_name or 'there'},
        
        Your verification code is: {otp_code}
        
        This code will expire in {settings.OTP_EXPIRY_MINUTES} minutes.
        
        If you didn't request this code, please ignore this email.
        
        © 2025 Fitness Hub
        """
        
        # Send email
        result = send_mail(
            subject=subject,
            message=plain_message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[email],
            html_message=html_message,
            fail_silently=False
        )
        
        if result:
            logger.info(f"OTP email sent successfully to {email}")
            return True, "OTP sent successfully"
        else:
            logger.error(f"Failed to send OTP email to {email}")
            return False, "Failed to send email"
            
    except Exception as e:
        logger.error(f"Error sending OTP email to {email}: {str(e)}")
        return False, f"Email error: {str(e)}"


def send_welcome_email(email, username):
    """Send welcome email after successful registration"""
    try:
        subject = 'Welcome to Fitness Hub!'
        
        html_message = f"""
        <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto;">
            <div style="background: linear-gradient(135deg, #32cd32, #228b22); padding: 20px; text-align: center;">
                <h1 style="color: white; margin: 0;">Welcome to Fitness Hub!</h1>
                <p style="color: white; margin: 5px 0;">Your Fitness Journey Starts Now</p>
            </div>
            
            <div style="padding: 30px; background-color: #f9f9f9;">
                <h2 style="color: #333;">Hello {username}!</h2>
                <p>Congratulations! Your Fitness Hub account has been created successfully.</p>
                
                <p>You can now:</p>
                <ul style="color: #666;">
                    <li>Access personalized workout plans</li>
                    <li>Track your fitness progress</li>
                    <li>Connect with certified trainers</li>
                    <li>Join our fitness community</li>
                </ul>
                
                <div style="text-align: center; margin: 30px 0;">
                    <a href="#" style="background-color: #32cd32; color: white; padding: 15px 30px; 
                       text-decoration: none; border-radius: 5px; font-weight: bold;">
                        Start Your Journey
                    </a>
                </div>
                
                <p style="color: #666;">If you have any questions, feel free to contact our support team.</p>
                
                <hr style="border: 1px solid #eee; margin: 30px 0;">
                <p style="color: #999; font-size: 12px; text-align: center;">
                    © 2025 Fitness Hub. All rights reserved.
                </p>
            </div>
        </div>
        """
        
        plain_message = f"""
        Welcome to Fitness Hub!
        
        Hello {username}!
        
        Congratulations! Your Fitness Hub account has been created successfully.
        
        You can now access personalized workout plans, track your progress, and connect with trainers.
        
        If you have any questions, contact our support team.
        
        © 2025 Fitness Hub
        """
        
        send_mail(
            subject=subject,
            message=plain_message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[email],
            html_message=html_message,
            fail_silently=True
        )
        
        logger.info(f"Welcome email sent to {email}")
    except Exception as e:
        logger.error(f"Failed to send welcome email to {email}: {str(e)}")


@csrf_protect
def trainer_signup(request):
    """Handle trainer registration (admin approval flow)."""
    template_name = 'accounts/signup_trainer_registration.html'

    if request.method == 'POST':
        first_name = request.POST.get('first_name', '').strip()
        last_name = request.POST.get('last_name', '').strip()
        username = request.POST.get('username', '').strip()
        email = request.POST.get('email', '').strip().lower()
        password = request.POST.get('password', '')
        password2 = request.POST.get('password2', '')
        phone = request.POST.get('phone', '').strip()
        address = request.POST.get('address', '').strip()

        errors = []
        validators = [
            lambda: validate_first_name(first_name),
            lambda: validate_last_name(last_name),
            lambda: validate_signup_username(username),
            lambda: validate_trainer_registration_email(email),
            lambda: validate_password_strength(password),
            lambda: validate_password_confirmation(password, password2),
            lambda: validate_phone_e164(phone),
            lambda: validate_trainer_address(address),
        ]
        for validator in validators:
            try:
                validator()
            except ValidationError as exc:
                errors.extend(getattr(exc, 'messages', [str(exc)]))

        if TrainerRegistration.objects.filter(email=email).exists():
            errors.append('This email is already registered. Please use a different email address.')

        form_data = {
            'first_name': first_name,
            'last_name': last_name,
            'username': username,
            'email': email,
            'phone': phone,
            'address': address,
        }

        if errors:
            for error in errors:
                messages.error(request, error)
            return render(request, template_name, {'form_data': form_data})

        try:
            display_name = f'{first_name} {last_name}'.strip()
            trainer_registration = TrainerRegistration(
                email=email,
                username=display_name or username,
                phone=phone,
                address=address,
                password=password,
                status='pending',
            )
            trainer_registration.save()

            messages.success(
                request,
                'Registration successful! Your application has been submitted for review. '
                'You will receive an email confirmation once approved.',
            )
            return redirect('trainer_signup')

        except IntegrityError:
            messages.error(request, 'This email is already registered.')
        except Exception as e:
            messages.error(request, f'An error occurred: {str(e)}')

        return render(request, template_name, {'form_data': form_data})

    return render(request, template_name)


def check_email_availability(request):
    """AJAX endpoint to check if email is available."""
    if request.method != 'GET':
        return JsonResponse({'error': 'Invalid request method'}, status=405)

    email = request.GET.get('email', '').strip().lower()
    if not email:
        return JsonResponse({
            'available': False,
            'message': 'Please enter an email address',
        })

    exists = (
        TrainerRegistration.objects.filter(email=email).exists()
        or User.objects.filter(email__iexact=email).exists()
    )
    return JsonResponse({
        'available': not exists,
        'message': 'Email is already registered' if exists else 'Email is available',
    })


@require_http_methods(['GET'])
def check_username_availability(request):
    """AJAX endpoint to check if username is available."""
    username = request.GET.get('username', '').strip()
    if not username:
        return JsonResponse({
            'available': False,
            'message': 'Please enter a username',
        })

    try:
        validate_signup_username(username)
        return JsonResponse({
            'available': True,
            'message': 'Username is available',
        })
    except ValidationError as exc:
        message = exc.messages[0] if getattr(exc, 'messages', None) else str(exc)
        return JsonResponse({
            'available': False,
            'message': message,
        })


def registration_status(request):
    """Check registration status by email"""
    if request.method == 'POST':
        email = request.POST.get('email', '').strip().lower()
        
        try:
            registration = TrainerRegistration.objects.get(email=email)
            
            status_messages = {
                'pending': 'Your registration is pending admin approval.',
                'approved': 'Your registration has been approved! You can now log in.',
                'rejected': f'Your registration was rejected. Reason: {registration.rejection_reason or "Not specified"}'
            }
            
            return JsonResponse({
                'status': registration.status,
                'message': status_messages.get(registration.status, 'Unknown status'),
                'created_at': registration.created_at.strftime('%Y-%m-%d %H:%M'),
                'approval_date': registration.approval_date.strftime('%Y-%m-%d %H:%M') if registration.approval_date else None
            })
            
        except TrainerRegistration.DoesNotExist:
            return JsonResponse({
                'status': 'not_found',
                'message': 'No registration found with this email address.'
            })
    
    return render(request, 'accounts/check_status.html')


def pending_registrations_count(request):
    """API endpoint to get count of pending registrations (for admin)"""
    if request.user.is_staff:
        count = TrainerRegistration.objects.filter(status='pending').count()
        return JsonResponse({'count': count})
    
    return JsonResponse({'error': 'Unauthorized'}, status=403)


def home(request):
    return render(request, 'index.html')


def signup_customer(request):
    return process_signup_form(
        request,
        CustomerSignupForm(),
        role='customer',
        template_name='accounts/signup_customer.html',
    )


def signup_trainer(request):
    return process_signup_form(
        request,
        TrainerSignupForm(),
        role='trainer',
        template_name='accounts/signup_trainer.html',
    )


def verify_otp(request):
    signup_data = get_signup_data(request)

    if not signup_data:
        messages.error(request, 'Session expired. Please sign up again.')
        return redirect('select_signup')

    try:
        otp_record = OTPVerification.objects.get(
            email=signup_data['email'],
            purpose=OTP_PURPOSE_SIGNUP,
            is_verified=False,
        )
    except OTPVerification.DoesNotExist:
        messages.error(request, 'OTP not found. Please request a new one.')
        return redirect('select_signup')

    if request.method == 'POST':
        entered_otp = request.POST.get('otp', '').strip()

        if otp_record.is_expired():
            messages.error(request, 'OTP expired. Please resend OTP.')
            return render(request, 'accounts/verify-otp.html', {
                'otp_expiry': otp_record.expires_at.isoformat(),
                'user_email': signup_data['email'],
            })

        if otp_record.is_max_attempts_reached():
            messages.error(request, 'Too many failed attempts. Please start again.')
            otp_record.delete()
            clear_signup_session(request)
            return redirect('select_signup')

        if not hmac.compare_digest(entered_otp, otp_record.otp_code):
            otp_record.attempts += 1
            otp_record.save()
            return render(request, 'accounts/verify-otp.html', {
                'invalid_otp': True,
                'entered_otp': entered_otp,
                'otp_expiry': otp_record.expires_at.isoformat(),
                'user_email': signup_data['email'],
            })

        if User.objects.filter(username__iexact=signup_data['username']).exists():
            messages.error(request, 'Username already exists. Please choose another.')
            clear_signup_session(request)
            return redirect('select_signup')

        if User.objects.filter(email__iexact=signup_data['email']).exists():
            messages.error(request, 'Email already registered. Please login or use a different one.')
            clear_signup_session(request)
            return redirect('select_signup')

        user = User.objects.create_user(
            username=signup_data['username'],
            email=signup_data['email'],
            password=signup_data['password'],
            first_name=signup_data.get('first_name', ''),
            last_name=signup_data.get('last_name', ''),
        )

        profile = Profile.objects.create(
            user=user,
            phone=signup_data['phone'],
            role=signup_data['role'],
        )

        if signup_data['role'] == 'customer':
            Customer.objects.create(profile=profile)
        elif signup_data['role'] == 'trainer':
            Trainer.objects.create(profile=profile, address=signup_data.get('address', ''))

        send_welcome_email(signup_data['email'], signup_data.get('first_name') or signup_data['username'])

        otp_record.is_verified = True
        otp_record.save()
        clear_signup_session(request)

        messages.success(request, 'Account created successfully! Please login.')
        return redirect('login')

    return render(request, 'accounts/verify-otp.html', {
        'otp_expiry': otp_record.expires_at.isoformat(),
        'user_email': signup_data['email'],
    })


@require_POST
@csrf_protect
def resend_otp(request):
    signup_data = get_signup_data(request)
    if not signup_data:
        messages.error(request, 'Session expired.')
        return redirect('select_signup')

    allowed, error_message = can_resend_otp(request)
    if not allowed:
        messages.error(request, error_message)
        return redirect('verify_otp')

    otp_code = create_signup_otp(signup_data['email'])
    record_otp_resend(request)

    success, message = send_otp_email(
        signup_data['email'],
        otp_code,
        signup_data.get('first_name', signup_data.get('username', '')),
    )

    if success:
        messages.success(request, f'New OTP sent to {signup_data["email"]}.')
    else:
        messages.error(request, f'Failed to send OTP: {message}')

    return redirect('verify_otp')


def dashboard(request):
    role = request.user.profile.role
    if role == 'customer':
        return render(request, 'accounts/customer_dashboard.html')
    elif role == 'trainer':
        return render(request, 'accounts/trainer_dashboard.html')
    return redirect('login')


def logout_view(request):
    logout(request)
    return redirect('login')


def select_signup(request):
    return render(request, 'accounts/select_signup.html')


def login_view(request):
    if request.method == "POST":
        login_value = request.POST.get("username", "").strip()
        password = request.POST.get("password")

        user = authenticate(request, username=login_value, password=password)
        if user is not None:
            login(request, user)
            if user.is_staff or user.is_superuser:
                return redirect("/admin/")
            if hasattr(user, "profile"):
                role = getattr(user.profile, "role", "")
                if role == "trainer":
                    trainer = getattr(user.profile, "trainer", None)
                    if trainer and not trainer.is_verified:
                        logout(request)
                        messages.error(request, "Your account is pending admin approval.")
                        return redirect("login")
                    return redirect("trainer_dashboard")
                elif role == "customer":
                    return redirect("customer_dashboard")
            return redirect("/")
        else:
            messages.error(request, "Invalid email/username or password.")
            return redirect("login")

    return render(request, "accounts/login.html")



@staff_member_required
def test_email(request):
    """Test email sending functionality"""
    if request.method == 'POST':
        test_email = request.POST.get('email', '')
        
        try:
            success, message = send_otp_email(test_email, "123456", "Test User")
            if success:
                messages.success(request, f"Test email sent successfully to {test_email}")
            else:
                messages.error(request, f"Failed to send email: {message}")
        except Exception as e:
            messages.error(request, f"Error: {str(e)}")
    
    return render(request, 'accounts/test_email.html')