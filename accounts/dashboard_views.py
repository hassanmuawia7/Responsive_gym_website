# dashboard_views.py - Complete enhanced file with subscription workflow

from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse, HttpResponse, Http404
from django.views.decorators.http import require_http_methods
from django.contrib.auth import update_session_auth_hash, logout
from django.contrib.auth.forms import PasswordChangeForm
from django.core.paginator import Paginator
from django.utils import timezone
from django.db.models import Q, Sum, Count, Avg
from django.core.files.storage import default_storage
from django.core.files.base import ContentFile
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.conf import settings
import json
import mimetypes
import uuid
import time
import random
from datetime import datetime, timedelta

from .models import (
    Customer, SubscriptionPlan, CustomerSubscription, Payment, 
    TrainerAssignment, WorkoutProgress, Goal, Resource, ResourceCategory,
    Notification, TrainerMessage, Profile, Trainer, Session, TrainerRating
)
from .access_control import (
    customer_can_access_resource,
    customer_can_rate_trainer,
    customer_has_premium_access,
    get_active_trainer_assignment,
    get_customer_accessible_resources,
    share_resource_with_customers,
)

# Helper Functions
def get_customer_or_redirect(user):
    """Helper function to get customer or return redirect response"""
    try:
        if not hasattr(user, 'profile'):
            return None, redirect('login')
        
        if user.profile.role != 'customer':
            return None, redirect('login')
        
        if not hasattr(user.profile, 'customer'):
            return None, redirect('login')
        
        return user.profile.customer, None
    except Exception:
        return None, redirect('login')

# Main Dashboard Views
@login_required
def customer_dashboard(request):
    """Main customer dashboard with calculated statistics"""
    customer, redirect_response = get_customer_or_redirect(request.user)
    if redirect_response:
        messages.error(request, "Access denied. Customer account required.")
        return redirect_response
    
    try:
        # Get related objects safely
        current_subscription = getattr(customer, 'subscription', None)
        trainer_assignment = getattr(customer, 'trainer_assignment', None)
        
        # Calculate statistics for dashboard
        # Active goals (limit to first 3 for display)
        active_goals = customer.goals.filter(status='active')[:3]
        active_goals_count = customer.goals.filter(status='active').count()
        
        # Recent progress (last 5 entries) 
        recent_progress = customer.progress.all()[:5]
        recent_progress_count = customer.progress.count()
        
        # Notifications (unread only, limit to 5)
        recent_notifications = customer.notifications.filter(is_read=False)[:5]
        unread_notifications_count = customer.notifications.filter(is_read=False).count()
        
        # Recent messages (unread only, limit to 3)
        recent_messages = customer.trainer_messages.filter(is_read=False)[:3]
        unread_messages_count = customer.trainer_messages.filter(is_read=False).count()
        
        # Check for subscription expiry warnings
        subscription_warning = None
        if current_subscription and current_subscription.is_active:
            days_left = current_subscription.days_remaining
            if days_left <= 7 and days_left > 0:
                subscription_warning = f"Your subscription expires in {days_left} days!"
            elif days_left <= 0:
                subscription_warning = "Your subscription has expired!"
        
        context = {
            'customer': customer,
            'user': request.user,
            'current_subscription': current_subscription,
            'trainer_assignment': trainer_assignment,
            'active_goals': active_goals,
            'active_goals_count': active_goals_count,
            'recent_progress': recent_progress,
            'recent_progress_count': recent_progress_count,
            'recent_notifications': recent_notifications,
            'unread_notifications_count': unread_notifications_count,
            'recent_messages': recent_messages,
            'unread_messages_count': unread_messages_count,
            'subscription_warning': subscription_warning,
        }
        
        return render(request, 'accounts/dashboard/customer_dashboard.html', context)
        
    except Exception as e:
        messages.error(request, f"Dashboard error: {str(e)}")
        return redirect('login')

@login_required
def customer_profile(request):
    """Customer profile management"""
    customer, redirect_response = get_customer_or_redirect(request.user)
    if redirect_response:
        return redirect_response
    
    if request.method == 'POST':
        # Update profile information
        user = request.user
        profile = user.profile
        
        user.first_name = request.POST.get('first_name', '')
        user.last_name = request.POST.get('last_name', '')
        user.email = request.POST.get('email', '')
        profile.phone = request.POST.get('phone', '')
        
        # Customer specific fields
        customer.date_of_birth = request.POST.get('date_of_birth') or None
        customer.gender = request.POST.get('gender', '')
        customer.height = request.POST.get('height') or None
        customer.weight = request.POST.get('weight') or None
        customer.fitness_level = request.POST.get('fitness_level', 'beginner')
        customer.fitness_goals = request.POST.get('fitness_goals', '')
        customer.medical_conditions = request.POST.get('medical_conditions', '')
        
        # Handle profile picture upload
        if 'profile_picture' in request.FILES:
            profile.profile_picture = request.FILES['profile_picture']
        
        user.save()
        profile.save()
        customer.save()
        
        messages.success(request, "Profile updated successfully!")
        return redirect('customer_profile')
    
    # Calculate stats for the template
    try:
        total_goals = customer.goals.count()
        completed_goals = customer.goals.filter(status='completed').count()
        progress_entries = customer.progress.count()
        unread_notifications = customer.notifications.filter(is_read=False).count()
        current_subscription = getattr(customer, 'subscription', None)
    except Exception:
        total_goals = 0
        completed_goals = 0
        progress_entries = 0
        unread_notifications = 0
        current_subscription = None
    
    context = {
        'customer': customer,
        'user': request.user,
        'current_subscription': current_subscription,
        'total_goals': total_goals,
        'completed_goals': completed_goals,
        'progress_entries': progress_entries,
        'unread_notifications': unread_notifications,
    }
    
    return render(request, 'accounts/dashboard/customer_profile.html', context)

@login_required
def change_password(request):
    """Change password"""
    customer, redirect_response = get_customer_or_redirect(request.user)
    if redirect_response:
        return redirect_response
    
    if request.method == 'POST':
        form = PasswordChangeForm(request.user, request.POST)
        if form.is_valid():
            user = form.save()
            update_session_auth_hash(request, user)
            messages.success(request, 'Password changed successfully!')
            return redirect('customer_profile')
        else:
            messages.error(request, 'Please correct the errors below.')
    else:
        form = PasswordChangeForm(request.user)
    
    return render(request, 'accounts/dashboard/change_password.html', {'form': form, 'customer': customer})

# Subscription Management Views
@login_required
def subscription_details(request):
    """View subscription details"""
    customer, redirect_response = get_customer_or_redirect(request.user)
    if redirect_response:
        return redirect_response
    
    current_subscription = getattr(customer, 'subscription', None)
    available_plans = SubscriptionPlan.objects.filter(is_active=True)
    
    # Get subscription history
    subscription_history = CustomerSubscription.objects.filter(
        customer=customer
    ).exclude(id=current_subscription.id if current_subscription else None).order_by('-created_at')
    
    # Calculate monthly usage statistics if subscription exists
    monthly_sessions = 0
    monthly_downloads = 0
    monthly_messages = 0
    
    if current_subscription:
        now = timezone.now()
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        
        try:
            monthly_sessions = Session.objects.filter(
                customer=customer,
                session_date__gte=month_start.date(),
                status='completed'
            ).count()
            
            monthly_messages = TrainerMessage.objects.filter(
                customer=customer,
                created_at__gte=month_start
            ).count()
        except Exception:
            pass
    
    context = {
        'customer': customer,
        'current_subscription': current_subscription,
        'subscription_history': subscription_history,
        'available_plans': available_plans,
        'monthly_sessions': monthly_sessions,
        'monthly_downloads': monthly_downloads,
        'monthly_messages': monthly_messages,
    }
    
    return render(request, 'accounts/dashboard/subscription_details.html', context)

@login_required
def subscription_plans(request):
    """View and subscribe to plans with enhanced workflow"""
    customer, redirect_response = get_customer_or_redirect(request.user)
    if redirect_response:
        return redirect_response
    
    plans = SubscriptionPlan.objects.filter(is_active=True).order_by('price')
    current_subscription = getattr(customer, 'subscription', None)
    
    context = {
        'customer': customer,
        'plans': plans,
        'current_subscription': current_subscription,
    }
    
    return render(request, 'accounts/dashboard/subscription_plans.html', context)

@login_required
def subscribe_to_plan(request, plan_id):
    """Enhanced subscription process with email confirmations"""
    if request.method != 'POST':
        return redirect('subscription_plans')
    
    customer, redirect_response = get_customer_or_redirect(request.user)
    if redirect_response:
        return redirect_response
    
    plan = get_object_or_404(SubscriptionPlan, id=plan_id, is_active=True)
    
    try:
        # Step 1: Send confirmation email that subscription process started
        send_subscription_confirmation_email(customer, plan)
        
        # Create a temporary subscription record to track the process
        temp_subscription_id = str(uuid.uuid4())
        
        # Store subscription data in session for payment processing
        request.session['pending_subscription'] = {
            'plan_id': plan.id,
            'customer_id': customer.id,
            'temp_id': temp_subscription_id,
            'amount': float(plan.price),
            'timestamp': timezone.now().isoformat()
        }
        
        messages.success(request, f'Subscription process started for {plan.name}. Please proceed to payment.')
        
        # Redirect to payment simulation page
        return redirect('payment_simulation', temp_id=temp_subscription_id)
        
    except Exception as e:
        messages.error(request, f"Error starting subscription process: {str(e)}")
        return redirect('subscription_plans')

@login_required
def payment_simulation(request, temp_id):
    """Simulate payment processing page"""
    customer, redirect_response = get_customer_or_redirect(request.user)
    if redirect_response:
        return redirect_response
    
    # Get pending subscription from session
    pending_sub = request.session.get('pending_subscription')
    
    if not pending_sub or pending_sub.get('temp_id') != temp_id:
        messages.error(request, "Invalid payment session. Please try again.")
        return redirect('subscription_plans')
    
    try:
        plan = SubscriptionPlan.objects.get(id=pending_sub['plan_id'])
    except SubscriptionPlan.DoesNotExist:
        messages.error(request, "Invalid subscription plan.")
        return redirect('subscription_plans')
    
    context = {
        'customer': customer,
        'plan': plan,
        'amount': pending_sub['amount'],
        'temp_id': temp_id,
    }
    
    return render(request, 'accounts/dashboard/payment_simulation.html', context)

@login_required
def process_payment(request, temp_id):
    """Process the simulated payment"""
    if request.method != 'POST':
        return redirect('subscription_plans')

    customer, redirect_response = get_customer_or_redirect(request.user)
    if redirect_response:
        return redirect_response

    pending_sub = request.session.get('pending_subscription')

    if not pending_sub or pending_sub.get('temp_id') != temp_id:
        messages.error(request, 'Invalid payment session.')
        return redirect('subscription_plans')

    if pending_sub.get('status') == 'completed':
        messages.info(request, 'This payment has already been processed.')
        return redirect('subscription_details')

    if pending_sub.get('status') == 'processing':
        messages.warning(request, 'Payment is already being processed.')
        return redirect('payment_simulation', temp_id=temp_id)

    request.session['pending_subscription'] = {
        **pending_sub,
        'status': 'processing',
    }
    request.session.modified = True

    payment_method = request.POST.get('payment_method', 'card')
    simulate_failure = request.POST.get('simulate_failure') == 'true'

    try:
        plan = SubscriptionPlan.objects.get(id=pending_sub['plan_id'])

        if simulate_failure:
            transaction_id = f"FAIL_{timezone.now().strftime('%Y%m%d%H%M%S')}_{customer.id}_{temp_id[:8]}"
            Payment.objects.create(
                customer=customer,
                subscription=None,
                amount=plan.price,
                payment_method=payment_method,
                status='failed',
                transaction_id=transaction_id,
                notes=f'Simulated payment failure for {plan.name} subscription',
            )
            send_payment_failure_email(customer, plan, transaction_id)
            Notification.objects.create(
                customer=customer,
                title='Payment Failed',
                message=f'Payment for {plan.name} subscription failed. Please try again.',
                notification_type='payment',
            )
            request.session.pop('pending_subscription', None)
            messages.error(request, f'Payment failed for {plan.name} subscription. Please try again.')
            return redirect('payment_failed')

        transaction_id = f"TXN_{timezone.now().strftime('%Y%m%d%H%M%S')}_{customer.id}_{temp_id[:8]}"

        if Payment.objects.filter(transaction_id=transaction_id).exists():
            messages.info(request, 'This payment was already recorded.')
            return redirect('subscription_details')

        subscription, created = CustomerSubscription.objects.get_or_create(
            customer=customer,
            defaults={
                'plan': plan,
                'start_date': timezone.now(),
                'end_date': timezone.now() + timedelta(days=plan.duration_days),
                'is_active': True,
                'auto_renew': True,
            },
        )

        if not created:
            subscription.plan = plan
            subscription.start_date = timezone.now()
            subscription.end_date = timezone.now() + timedelta(days=plan.duration_days)
            subscription.is_active = True
            subscription.auto_renew = True
            subscription.save()

        payment = Payment.objects.create(
            customer=customer,
            subscription=subscription,
            amount=plan.price,
            payment_method=payment_method,
            status='completed',
            transaction_id=transaction_id,
            notes=f'Subscription to {plan.name} plan',
        )

        send_payment_success_email(customer, plan, subscription, payment)
        send_subscription_welcome_email(customer, plan, subscription)

        Notification.objects.create(
            customer=customer,
            title='Subscription Activated! 🎉',
            message=(
                f'Welcome to {plan.name}! Your subscription is now active and you have '
                'access to all premium features.'
            ),
            notification_type='subscription',
        )

        if plan.trainer_support:
            assign_trainer_for_subscription(customer, subscription)

        request.session.pop('pending_subscription', None)
        messages.success(request, f'Payment successful! Welcome to {plan.name}!')
        return redirect('payment_success', subscription_id=subscription.id)

    except Exception as e:
        request.session['pending_subscription'] = {
            **pending_sub,
            'status': 'pending',
        }
        request.session.modified = True
        messages.error(request, f'Error processing payment: {str(e)}')
        return redirect('payment_failed')

@login_required
def payment_success(request, subscription_id):
    """Payment success confirmation page"""
    customer, redirect_response = get_customer_or_redirect(request.user)
    if redirect_response:
        return redirect_response

    try:
        subscription = CustomerSubscription.objects.get(
            id=subscription_id,
            customer=customer,
        )

        latest_payment = Payment.objects.filter(
            customer=customer,
            subscription=subscription,
            status='completed',
        ).order_by('-payment_date').first()

        context = {
            'customer': customer,
            'subscription': subscription,
            'plan': subscription.plan,
            'payment': latest_payment,
        }

        return render(request, 'accounts/dashboard/payment_success.html', context)

    except CustomerSubscription.DoesNotExist:
        messages.error(request, 'Subscription not found.')
        return redirect('subscription_details')


@login_required
def payment_failed(request):
    """Payment failure page."""
    customer, redirect_response = get_customer_or_redirect(request.user)
    if redirect_response:
        return redirect_response

    latest_failed = Payment.objects.filter(
        customer=customer,
        status='failed',
    ).order_by('-payment_date').first()

    return render(request, 'accounts/dashboard/payment_failed.html', {
        'customer': customer,
        'payment': latest_failed,
    })


@login_required
def payment_cancel(request, temp_id):
    """Cancel an in-progress payment and return to plans."""
    customer, redirect_response = get_customer_or_redirect(request.user)
    if redirect_response:
        return redirect_response

    pending_sub = request.session.get('pending_subscription')
    if pending_sub and pending_sub.get('temp_id') == temp_id:
        request.session.pop('pending_subscription', None)

    messages.info(request, 'Payment cancelled. You can choose a plan again when ready.')
    return redirect('subscription_plans')

@login_required
def toggle_auto_renew(request):
    """Toggle auto-renewal for subscription"""
    if request.method != 'POST':
        return redirect('subscription_details')
    
    customer, redirect_response = get_customer_or_redirect(request.user)
    if redirect_response:
        return redirect_response
    
    subscription = getattr(customer, 'subscription', None)
    
    if subscription:
        subscription.auto_renew = not subscription.auto_renew
        subscription.save()
        
        status = "enabled" if subscription.auto_renew else "disabled"
        messages.success(request, f'Auto-renewal has been {status}.')
    else:
        messages.error(request, 'No active subscription found.')
    
    return redirect('subscription_details')

@login_required
def cancel_subscription(request):
    """Cancel current subscription"""
    if request.method != 'POST':
        return redirect('subscription_details')
    
    customer, redirect_response = get_customer_or_redirect(request.user)
    if redirect_response:
        return redirect_response
    
    subscription = getattr(customer, 'subscription', None)
    
    if subscription:
        subscription.auto_renew = False
        subscription.save()
        
        # Create notification about cancellation
        Notification.objects.create(
            customer=customer,
            title="Subscription Cancelled",
            message=f"Your {subscription.plan.name} subscription will not auto-renew. Access will continue until {subscription.end_date.date()}.",
            notification_type="subscription",
            is_read=False
        )
        
        messages.success(request, 'Your subscription has been cancelled. You will continue to have access until the end of your billing period.')
    else:
        messages.error(request, 'No active subscription found.')
    
    return redirect('subscription_details')

# Payment and History Views
@login_required
def payment_history(request):
    """Payment history with pagination and statistics"""
    customer, redirect_response = get_customer_or_redirect(request.user)
    if redirect_response:
        return redirect_response
    
    payments = customer.payments.all().order_by('-payment_date')
    
    # Calculate payment statistics
    try:
        total_amount = payments.aggregate(total=Sum('amount'))['total'] or 0
        completed_count = payments.filter(status='completed').count()
        pending_count = payments.filter(status='pending').count()
        failed_count = payments.filter(status='failed').count()
        refunded_count = payments.filter(status='refunded').count()
    except Exception:
        total_amount = 0
        completed_count = 0
        pending_count = 0
        failed_count = 0
        refunded_count = 0
    
    paginator = Paginator(payments, 10)  # 10 payments per page
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    
    context = {
        'customer': customer,
        'page_obj': page_obj,
        'total_amount': total_amount,
        'completed_count': completed_count,
        'pending_count': pending_count,
        'failed_count': failed_count,
        'refunded_count': refunded_count,
    }
    
    return render(request, 'accounts/dashboard/payment_history.html', context)

# Trainer Management Views
@login_required
def trainer_info(request):
    """View assigned trainer information"""
    customer, redirect_response = get_customer_or_redirect(request.user)
    if redirect_response:
        return redirect_response
    
    trainer_assignment = getattr(customer, 'trainer_assignment', None)
    current_subscription = getattr(customer, 'subscription', None)
    
    # Initialize context variables
    upcoming_sessions = []
    recent_messages = []
    total_sessions = 0
    monthly_sessions = 0
    attendance_rate = 0
    
    if trainer_assignment and trainer_assignment.is_active:
        try:
            # Get upcoming sessions
            upcoming_sessions = Session.objects.filter(
                customer=customer,
                trainer=trainer_assignment.trainer,
                session_date__gte=timezone.now().date(),
                status__in=['scheduled', 'confirmed']
            ).order_by('session_date', 'session_time')[:5]
            
            # Get recent messages with trainer
            recent_messages = TrainerMessage.objects.filter(
                customer=customer,
                trainer=trainer_assignment.trainer
            ).order_by('-created_at')[:5]
            
            # Calculate session statistics
            total_sessions = Session.objects.filter(
                customer=customer,
                trainer=trainer_assignment.trainer,
                status='completed'
            ).count()
            
            # Monthly sessions
            month_start = timezone.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
            monthly_sessions = Session.objects.filter(
                customer=customer,
                trainer=trainer_assignment.trainer,
                session_date__gte=month_start.date(),
                status='completed'
            ).count()
            
            # Calculate attendance rate
            scheduled_sessions = Session.objects.filter(
                customer=customer,
                trainer=trainer_assignment.trainer,
                session_date__lt=timezone.now().date()
            ).count()
            
            if scheduled_sessions > 0:
                attended_sessions = Session.objects.filter(
                    customer=customer,
                    trainer=trainer_assignment.trainer,
                    session_date__lt=timezone.now().date(),
                    status='completed'
                ).count()
                attendance_rate = int((attended_sessions / scheduled_sessions) * 100)
        except Exception:
            pass  # Keep default values
    
    context = {
        'customer': customer,
        'trainer_assignment': trainer_assignment,
        'current_subscription': current_subscription,
        'upcoming_sessions': upcoming_sessions,
        'recent_messages': recent_messages,
        'total_sessions': total_sessions,
        'monthly_sessions': monthly_sessions,
        'attendance_rate': attendance_rate,
    }
    
    return render(request, 'accounts/dashboard/trainer_info.html', context)

@login_required
def rate_trainer(request, trainer_id):
    """Rate and provide feedback for trainer"""
    if request.method != 'POST':
        return redirect('trainer_info')
    
    customer, redirect_response = get_customer_or_redirect(request.user)
    if redirect_response:
        return redirect_response
    
    trainer = get_object_or_404(Trainer, id=trainer_id)
    if not customer_can_rate_trainer(customer, trainer):
        messages.error(request, 'You can only rate your assigned trainer.')
        return redirect('trainer_info')
    rating_value = request.POST.get('rating')
    feedback = request.POST.get('feedback', '')
    
    if rating_value:
        try:
            # Create or update rating
            rating, created = TrainerRating.objects.get_or_create(
                customer=customer,
                trainer=trainer,
                defaults={
                    'rating': int(rating_value),
                    'feedback': feedback,
                }
            )
            
            if not created:
                rating.rating = int(rating_value)
                rating.feedback = feedback
                rating.save()
            
            # Update trainer's average rating
            avg_rating = TrainerRating.objects.filter(trainer=trainer).aggregate(
                avg=Avg('rating')
            )['avg']
            trainer.average_rating = avg_rating or 0
            trainer.save()
            
            messages.success(request, 'Thank you for rating your trainer!')
        except Exception as e:
            messages.error(request, f'Error saving rating: {str(e)}')
    else:
        messages.error(request, 'Please provide a rating.')
    
    return redirect('trainer_info')

# Progress and Goals Views
@login_required
def workout_progress(request):
    """Workout progress tracking with statistics"""
    customer, redirect_response = get_customer_or_redirect(request.user)
    if redirect_response:
        return redirect_response
    
    if request.method == 'POST':
        try:
            date_raw = request.POST.get('date', '').strip()
            if not date_raw:
                messages.error(request, 'Date is required.')
                return redirect('workout_progress')

            weight_raw = request.POST.get('weight', '').strip()
            bmi_raw = request.POST.get('bmi', '').strip()
            sessions_raw = request.POST.get('sessions_attended', '').strip()
            notes = request.POST.get('customer_notes', '').strip()

            progress, created = WorkoutProgress.objects.get_or_create(
                customer=customer,
                date=datetime.strptime(date_raw, '%Y-%m-%d').date(),
                defaults={
                    'weight': float(weight_raw) if weight_raw else None,
                    'bmi': float(bmi_raw) if bmi_raw else None,
                    'sessions_attended': int(sessions_raw) if sessions_raw else 0,
                    'customer_notes': notes,
                },
            )

            if not created:
                if weight_raw:
                    progress.weight = float(weight_raw)
                if bmi_raw:
                    progress.bmi = float(bmi_raw)
                progress.sessions_attended = int(sessions_raw) if sessions_raw else 0
                progress.customer_notes = notes
                progress.save()

            messages.success(request, 'Progress logged successfully!')
        except ValueError:
            messages.error(request, 'Invalid numeric value. Please check your entries.')
        except Exception as e:
            messages.error(request, f'Error updating progress: {str(e)}')

        return redirect('workout_progress')
    
    # Get progress data for charts
    progress_data = customer.progress.all()[:30]  # Last 30 entries
    
    # Calculate progress statistics
    try:
        total_entries = customer.progress.count()
        total_sessions = customer.progress.aggregate(total=Sum('sessions_attended'))['total'] or 0
        latest_weight = None
        latest_bmi = None
        
        if progress_data:
            latest_entry = progress_data[0]
            latest_weight = latest_entry.weight
            latest_bmi = latest_entry.bmi
    except Exception:
        total_entries = 0
        total_sessions = 0
        latest_weight = None
        latest_bmi = None
    
    # Prepare chart data
    chart_data = {
        'dates': [p.date.strftime('%Y-%m-%d') for p in reversed(progress_data)],
        'weights': [float(p.weight) if p.weight else 0 for p in reversed(progress_data)],
        'bmis': [float(p.bmi) if p.bmi else 0 for p in reversed(progress_data)],
        'sessions': [p.sessions_attended for p in reversed(progress_data)],
    }
    
    context = {
        'customer': customer,
        'progress_data': progress_data,
        'chart_data': json.dumps(chart_data),
        'total_entries': total_entries,
        'total_sessions': total_sessions,
        'latest_weight': latest_weight,
        'latest_bmi': latest_bmi,
        'today': timezone.now().date().isoformat(),
    }
    
    return render(request, 'accounts/dashboard/workout_progress.html', context)

@login_required
def goals_management(request):
    """Goals and milestones management"""
    customer, redirect_response = get_customer_or_redirect(request.user)
    if redirect_response:
        return redirect_response
    
    if request.method == 'POST':
        action = request.POST.get('action')
        if not action:
            if request.POST.get('title'):
                action = 'create'
            elif request.POST.get('goal_id') and request.POST.get('current_value') is not None:
                action = 'update_progress'
        
        try:
            if action == 'create':
                title = request.POST.get('title', '').strip()
                description = request.POST.get('description', '').strip()
                if not title or not description:
                    messages.error(request, "Title and description are required.")
                    return redirect('goals_management')

                target_raw = request.POST.get('target_value', '').strip()
                target_value = float(target_raw) if target_raw else None
                target_date_raw = request.POST.get('target_date', '').strip()

                Goal.objects.create(
                    customer=customer,
                    title=title,
                    description=description,
                    goal_type=request.POST.get('goal_type', 'other'),
                    target_value=target_value,
                    unit=request.POST.get('unit', '').strip(),
                    target_date=datetime.strptime(target_date_raw, '%Y-%m-%d').date() if target_date_raw else None,
                )
                messages.success(request, "Goal created successfully!")
                
            elif action == 'update_progress':
                goal_id = request.POST.get('goal_id')
                current_value = request.POST.get('current_value')
                goal = get_object_or_404(Goal, id=goal_id, customer=customer)
                goal.current_value = float(current_value)
                
                # Check if goal is completed
                if goal.target_value and goal.current_value >= goal.target_value:
                    goal.status = 'completed'
                    goal.completed_at = timezone.now()
                    
                    # Create notification
                    Notification.objects.create(
                        customer=customer,
                        title="Goal Completed! 🎉",
                        message=f"Congratulations! You've completed your goal: {goal.title}",
                        notification_type='general',
                    )
                
                goal.save()
                messages.success(request, "Goal progress updated!")
            
            elif action in ['pause', 'resume', 'cancel']:
                goal_id = request.POST.get('goal_id')
                goal = get_object_or_404(Goal, id=goal_id, customer=customer)
                
                if action == 'pause':
                    goal.status = 'paused'
                elif action == 'resume':
                    goal.status = 'active'
                elif action == 'cancel':
                    goal.status = 'cancelled'
                
                goal.save()
                messages.success(request, f"Goal {action}d successfully!")
                
        except Exception as e:
            messages.error(request, f"Error processing request: {str(e)}")
        
        return redirect('goals_management')
    
    goals = customer.goals.all().order_by('-created_at')
    
    # Calculate goal statistics
    try:
        total_goals = goals.count()
        active_goals_count = goals.filter(status='active').count()
        completed_goals_count = goals.filter(status='completed').count()
        paused_goals_count = goals.filter(status='paused').count()
        cancelled_goals_count = goals.filter(status='cancelled').count()
        
        # Calculate average progress for active goals
        active_goals_with_targets = goals.filter(status='active', target_value__isnull=False)
        avg_progress = 0
        if active_goals_with_targets.exists():
            total_progress = sum([goal.progress_percentage for goal in active_goals_with_targets])
            avg_progress = total_progress / active_goals_with_targets.count()
    except Exception:
        total_goals = 0
        active_goals_count = 0
        completed_goals_count = 0
        paused_goals_count = 0
        cancelled_goals_count = 0
        avg_progress = 0
    
    context = {
        'customer': customer,
        'goals': goals,
        'total_goals': total_goals,
        'active_goals_count': active_goals_count,
        'completed_goals_count': completed_goals_count,
        'paused_goals_count': paused_goals_count,
        'cancelled_goals_count': cancelled_goals_count,
        'avg_progress': avg_progress,
    }
    
    return render(request, 'accounts/dashboard/goals_management.html', context)

# Resources and Downloads Views
@login_required
def resources_downloads(request):
    """Training resources and downloads scoped to customer access."""
    customer, redirect_response = get_customer_or_redirect(request.user)
    if redirect_response:
        return redirect_response
    
    current_subscription = getattr(customer, 'subscription', None)
    has_active_subscription = bool(current_subscription and current_subscription.is_active)
    has_premium_access = customer_has_premium_access(customer)
    resources = get_customer_accessible_resources(customer)
    categories = ResourceCategory.objects.filter(is_active=True)
    
    context = {
        'customer': customer,
        'resources': resources,
        'categories': categories,
        'current_subscription': current_subscription,
        'has_active_subscription': has_active_subscription,
        'has_premium_access': has_premium_access,
    }
    
    return render(request, 'accounts/dashboard/resources_downloads.html', context)


def _resource_file_response(resource, *, as_attachment: bool):
    content_type = mimetypes.guess_type(resource.file.name)[0] or 'application/octet-stream'
    response = HttpResponse(resource.file.read(), content_type=content_type)
    filename = resource.file.name.split('/')[-1]
    disposition = 'attachment' if as_attachment else 'inline'
    response['Content-Disposition'] = f'{disposition}; filename="{filename}"'
    return response


@login_required
def preview_resource(request, resource_id):
    """Preview a resource in-browser when supported."""
    customer, redirect_response = get_customer_or_redirect(request.user)
    if redirect_response:
        return redirect_response

    resource = get_object_or_404(Resource, id=resource_id, is_active=True)
    if not customer_can_access_resource(customer, resource):
        messages.error(request, 'You do not have permission to access this resource.')
        return redirect('resources_downloads')

    if resource.external_url or resource.file_url:
        return redirect(resource.external_url or resource.file_url)

    if not resource.file:
        messages.error(request, 'Resource file not found.')
        return redirect('resources_downloads')

    inline_types = {'pdf', 'image', 'video', 'audio'}
    if resource.resource_type in inline_types:
        return render(
            request,
            'accounts/dashboard/resource_preview.html',
            {
                'resource': resource,
                'customer': customer,
                'inline_file_url': reverse('stream_resource', args=[resource.id]),
            },
        )

    return _resource_file_response(resource, as_attachment=False)


@login_required
def stream_resource(request, resource_id):
    """Stream resource file inline for browser preview (PDF, video, image, audio)."""
    customer, redirect_response = get_customer_or_redirect(request.user)
    if redirect_response:
        return redirect_response

    resource = get_object_or_404(Resource, id=resource_id, is_active=True)
    if not customer_can_access_resource(customer, resource):
        raise Http404

    if not resource.file:
        raise Http404

    return _resource_file_response(resource, as_attachment=False)


@login_required
def download_resource(request, resource_id):
    """Force-download a resource file."""
    customer, redirect_response = get_customer_or_redirect(request.user)
    if redirect_response:
        return redirect_response
    
    resource = get_object_or_404(Resource, id=resource_id, is_active=True)
    if not customer_can_access_resource(customer, resource):
        messages.error(request, 'You do not have permission to access this resource.')
        return redirect('resources_downloads')
    
    if resource.file:
        try:
            return _resource_file_response(resource, as_attachment=True)
        except Exception:
            messages.error(request, "Error downloading file.")
            return redirect('resources_downloads')
    elif resource.external_url or resource.file_url:
        return redirect(resource.external_url or resource.file_url)
    else:
        messages.error(request, "Resource file not found.")
        return redirect('resources_downloads')

# Notifications and Messages Views
@login_required
def notifications_list(request):
    """View all notifications with statistics"""
    customer, redirect_response = get_customer_or_redirect(request.user)
    if redirect_response:
        return redirect_response
    
    notifications = customer.notifications.all().order_by('-created_at')
    
    # Mark as read if requested
    if request.GET.get('mark_read'):
        notification_id = request.GET.get('mark_read')
        try:
            notification = get_object_or_404(Notification, id=notification_id, customer=customer)
            notification.is_read = True
            notification.save()
            return JsonResponse({'status': 'success'})
        except Exception:
            return JsonResponse({'status': 'error'})
    
    # Calculate notification statistics
    try:
        total_count = notifications.count()
        unread_count = notifications.filter(is_read=False).count()
        today_count = notifications.filter(created_at__date=timezone.now().date()).count()
        week_start = timezone.now() - timedelta(days=7)
        week_count = notifications.filter(created_at__gte=week_start).count()
    except Exception:
        total_count = 0
        unread_count = 0
        today_count = 0
        week_count = 0
    
    paginator = Paginator(notifications, 20)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    
    context = {
        'customer': customer,
        'page_obj': page_obj,
        'total_count': total_count,
        'unread_count': unread_count,
        'today_count': today_count,
        'week_count': week_count,
    }
    
    return render(request, 'accounts/dashboard/notifications_list.html', context)

@login_required
def customer_messages(request):
    """View messages from trainer with statistics"""
    customer, redirect_response = get_customer_or_redirect(request.user)
    if redirect_response:
        return redirect_response

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'mark_all_read':
            customer.trainer_messages.filter(is_read=False).update(is_read=True)
            messages.success(request, 'All messages marked as read.')
            return redirect('customer_messages')

        subject = request.POST.get('subject', '').strip()
        body = request.POST.get('message', '').strip()
        if subject and body:
            assignment = TrainerAssignment.objects.filter(
                customer=customer,
                is_active=True,
            ).select_related('trainer__profile__user').first()
            if assignment:
                TrainerMessage.objects.create(
                    customer=customer,
                    trainer=assignment.trainer,
                    subject=subject,
                    message=f'Message from customer:\n\n{body}',
                )
                Notification.objects.create(
                    customer=customer,
                    title='Message sent to trainer',
                    message=f'Your message "{subject}" was sent to {assignment.trainer.profile.user.get_full_name()}.',
                    notification_type='message',
                )
                messages.success(request, 'Your message has been sent to your trainer.')
            else:
                messages.warning(request, 'No trainer assigned yet. Message could not be sent.')
        else:
            messages.error(request, 'Subject and message are required.')
        return redirect('customer_messages')
    
    messages_list = customer.trainer_messages.all().order_by('-created_at')
    
    # Mark message as read
    if request.GET.get('mark_read'):
        message_id = request.GET.get('mark_read')
        try:
            message = get_object_or_404(TrainerMessage, id=message_id, customer=customer)
            message.is_read = True
            message.save()
            return JsonResponse({'status': 'success'})
        except Exception:
            return JsonResponse({'status': 'error'})
    
    # Calculate message statistics
    try:
        total_count = messages_list.count()
        unread_count = messages_list.filter(is_read=False).count()
        today_count = messages_list.filter(created_at__date=timezone.now().date()).count()
    except Exception:
        total_count = 0
        unread_count = 0
        today_count = 0
    
    paginator = Paginator(messages_list, 10)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    
    context = {
        'customer': customer,
        'page_obj': page_obj,
        'total_count': total_count,
        'unread_count': unread_count,
        'today_count': today_count,
    }
    
    return render(request, 'accounts/dashboard/customer_messages.html', context)

# Account Management Views
@login_required
def delete_account(request):
    """Delete customer account (with confirmation)"""
    customer, redirect_response = get_customer_or_redirect(request.user)
    if redirect_response:
        return redirect_response
    
    if request.method == 'POST':
        confirmation = request.POST.get('confirmation')
        if confirmation == 'DELETE':
            user = request.user
            logout(request)
            user.delete()  # This will cascade delete profile and customer
            messages.success(request, "Account deleted successfully.")
            return redirect('login')
        else:
            messages.error(request, "Please type 'DELETE' to confirm account deletion.")
    
    return render(request, 'accounts/dashboard/delete_account.html', {
        'customer': customer,
    })

# Utility and Helper Views

def _send_customer_trainer_request(customer, *, subject, body, customer_notification_title, customer_notification_message):
    """Send a request from customer to assigned trainer via message + notification."""
    assignment = get_active_trainer_assignment(customer)
    if not assignment:
        return False, 'You need an assigned trainer to complete this request.'

    TrainerMessage.objects.create(
        customer=customer,
        trainer=assignment.trainer,
        subject=subject,
        message=body,
    )
    Notification.objects.create(
        customer=customer,
        title=customer_notification_title,
        message=customer_notification_message,
        notification_type='message',
    )
    return True, None


@login_required
def schedule_session(request):
    """Customer requests a training session from their assigned trainer."""
    customer, redirect_response = get_customer_or_redirect(request.user)
    if redirect_response:
        return redirect_response

    assignment = get_active_trainer_assignment(customer)
    if not assignment:
        messages.warning(request, 'You need an assigned trainer to request a session.')
        return redirect('trainer_info')

    if request.method == 'POST':
        preferred_date = request.POST.get('preferred_date', '').strip()
        preferred_time = request.POST.get('preferred_time', '').strip()
        notes = request.POST.get('notes', '').strip()
        body = (
            f'Session request from customer.\n\n'
            f'Preferred date: {preferred_date or "Flexible"}\n'
            f'Preferred time: {preferred_time or "Flexible"}\n'
            f'Notes: {notes or "None"}'
        )
        ok, error = _send_customer_trainer_request(
            customer,
            subject='Session scheduling request',
            body=body,
            customer_notification_title='Session request sent',
            customer_notification_message='Your trainer has been notified of your session request.',
        )
        if ok:
            messages.success(request, 'Session request sent to your trainer.')
        else:
            messages.error(request, error)
        return redirect('trainer_info')

    return render(request, 'accounts/dashboard/customer_trainer_request.html', {
        'customer': customer,
        'page_title': 'Request Training Session',
        'page_description': 'Send a session request to your trainer. They will confirm scheduling.',
        'form_action': 'schedule_session',
        'show_datetime_fields': True,
        'submit_label': 'Send Session Request',
    })


@login_required
def request_workout_plan(request):
    """Customer requests a personalized workout plan from their trainer."""
    customer, redirect_response = get_customer_or_redirect(request.user)
    if redirect_response:
        return redirect_response

    if request.method == 'POST':
        goals = request.POST.get('goals', '').strip()
        notes = request.POST.get('notes', '').strip()
        body = (
            f'Workout plan request.\n\n'
            f'Goals: {goals or "Not specified"}\n'
            f'Additional notes: {notes or "None"}'
        )
        ok, error = _send_customer_trainer_request(
            customer,
            subject='Workout plan request',
            body=body,
            customer_notification_title='Workout plan request sent',
            customer_notification_message='Your trainer has been notified of your workout plan request.',
        )
        if ok:
            messages.success(request, 'Workout plan request sent to your trainer.')
        else:
            messages.error(request, error)
        return redirect('trainer_info')

    return render(request, 'accounts/dashboard/customer_trainer_request.html', {
        'customer': customer,
        'page_title': 'Request Workout Plan',
        'page_description': 'Tell your trainer what you want to achieve so they can prepare a plan.',
        'form_action': 'request_workout_plan',
        'show_goals_field': True,
        'submit_label': 'Send Request',
    })


@login_required
def request_trainer_change(request):
    """Customer requests a trainer change (admin review)."""
    customer, redirect_response = get_customer_or_redirect(request.user)
    if redirect_response:
        return redirect_response

    if request.method == 'POST':
        reason = request.POST.get('reason', '').strip()
        if not reason:
            messages.error(request, 'Please provide a reason for your request.')
            return redirect('request_trainer_change')

        assignment = get_active_trainer_assignment(customer)
        if assignment:
            TrainerMessage.objects.create(
                customer=customer,
                trainer=assignment.trainer,
                subject='Trainer change request',
                message=f'Customer requested a trainer change.\n\nReason: {reason}',
            )

        Notification.objects.create(
            customer=customer,
            title='Trainer change request submitted',
            message='Your request has been recorded. An administrator will review it.',
            notification_type='trainer',
        )
        messages.success(request, 'Trainer change request submitted for review.')
        return redirect('trainer_info')

    return render(request, 'accounts/dashboard/customer_trainer_request.html', {
        'customer': customer,
        'page_title': 'Request Trainer Change',
        'page_description': 'Submit a request to change your assigned trainer.',
        'form_action': 'request_trainer_change',
        'show_reason_field': True,
        'submit_label': 'Submit Request',
    })


@login_required
def download_invoice(request, subscription_id):
    """Download a simple text invoice for a customer subscription."""
    customer, redirect_response = get_customer_or_redirect(request.user)
    if redirect_response:
        return redirect_response

    subscription = get_object_or_404(
        CustomerSubscription,
        id=subscription_id,
        customer=customer,
    )
    payment = Payment.objects.filter(
        customer=customer,
        subscription=subscription,
        status='completed',
    ).order_by('-payment_date').first()

    invoice_lines = [
        'FitnessHub — Subscription Invoice',
        '=' * 40,
        f'Customer: {customer.profile.user.get_full_name() or customer.profile.user.username}',
        f'Email: {customer.profile.user.email}',
        f'Plan: {subscription.plan.name}',
        f'Period: {subscription.start_date.date()} to {subscription.end_date.date()}',
        f'Status: {"Active" if subscription.is_active else "Inactive"}',
        f'Amount: PKR {subscription.plan.price}',
    ]
    if payment:
        invoice_lines.extend([
            f'Transaction ID: {payment.transaction_id}',
            f'Payment date: {payment.payment_date.strftime("%Y-%m-%d %H:%M")}',
            f'Payment method: {payment.get_payment_method_display()}',
        ])
    invoice_lines.append('=' * 40)

    content = '\n'.join(invoice_lines)
    response = HttpResponse(content, content_type='text/plain; charset=utf-8')
    response['Content-Disposition'] = (
        f'attachment; filename="fitnesshub-invoice-{subscription.id}.txt"'
    )
    return response


@login_required
def customer_message_detail(request, message_id):
    """Return a single trainer message for the logged-in customer."""
    customer, redirect_response = get_customer_or_redirect(request.user)
    if redirect_response:
        return JsonResponse({'error': 'Unauthorized'}, status=403)

    message = get_object_or_404(TrainerMessage, id=message_id, customer=customer)
    return JsonResponse({
        'id': message.id,
        'subject': message.subject,
        'message': message.message or message.content,
        'trainer': message.trainer.get_full_name,
        'date': message.created_at.strftime('%B %d, %Y at %I:%M %p'),
    })

# API Endpoints for AJAX calls
@login_required
def api_notifications_count(request):
    """Get unread notifications count"""
    try:
        customer, redirect_response = get_customer_or_redirect(request.user)
        if redirect_response:
            return JsonResponse({'count': 0})
        
        count = customer.notifications.filter(is_read=False).count()
        return JsonResponse({'count': count})
    except Exception:
        return JsonResponse({'count': 0})

@login_required
def api_subscription_status(request):
    """Get subscription status"""
    try:
        customer, redirect_response = get_customer_or_redirect(request.user)
        if redirect_response:
            return JsonResponse({'has_subscription': False})
        
        subscription = getattr(customer, 'subscription', None)
        
        if subscription and subscription.is_active:
            return JsonResponse({
                'has_subscription': True,
                'plan_name': subscription.plan.name,
                'is_active': subscription.is_active,
                'days_remaining': subscription.days_remaining,
                'is_expired': subscription.is_expired,
            })
        
        return JsonResponse({'has_subscription': False})
    except Exception:
        return JsonResponse({'has_subscription': False})

# Enhanced Email Functions for Subscription Workflow
def send_subscription_confirmation_email(customer, plan):
    """Send email when subscription process starts"""
    subject = f"Subscription Process Started - {plan.name}"
    
    html_content = f"""
    <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto;">
        <div style="background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white; padding: 20px; text-align: center;">
            <h1>🏋️ FitnessHub</h1>
        </div>
        
        <div style="padding: 20px; background: #f8f9fa;">
            <h2>Hello {customer.profile.user.get_full_name() or customer.profile.user.username}!</h2>
            
            <p>Thank you for choosing FitnessHub! You have started the subscription process for:</p>
            
            <div style="background: white; padding: 15px; border-radius: 8px; margin: 20px 0;">
                <h3 style="color: #667eea; margin: 0;">{plan.name}</h3>
                <p style="color: #666; margin: 5px 0;">{plan.description}</p>
                <p style="font-size: 24px; font-weight: bold; color: #28a745; margin: 10px 0;">PKR {plan.price}</p>
                <p style="color: #666; margin: 0;">Duration: {plan.duration_days} days</p>
            </div>
            
            <p>Please complete the payment process to activate your subscription.</p>
            
            <div style="margin: 20px 0; padding: 15px; background: #e3f2fd; border-left: 4px solid #2196f3; border-radius: 4px;">
                <p style="margin: 0; color: #1976d2;"><strong>Next Steps:</strong></p>
                <p style="margin: 5px 0; color: #1976d2;">Complete the payment process to activate your subscription and start your fitness journey!</p>
            </div>
            
            <p>If you have any questions, feel free to contact our support team.</p>
            
            <p>Best regards,<br>The FitnessHub Team</p>
        </div>
        
        <div style="background: #667eea; color: white; padding: 15px; text-align: center; font-size: 12px;">
            <p>© 2024 FitnessHub. All rights reserved.</p>
        </div>
    </div>
    """
    
    text_content = f"""
    Hello {customer.profile.user.get_full_name() or customer.profile.user.username}!
    
    Thank you for choosing FitnessHub! You have started the subscription process for:
    
    Plan: {plan.name}
    Description: {plan.description}
    Price: PKR {plan.price}
    Duration: {plan.duration_days} days
    
    Please complete the payment process to activate your subscription.
    
    If you have any questions, feel free to contact our support team.
    
    Best regards,
    The FitnessHub Team
    """
    
    try:
        send_mail(
            subject=subject,
            message=text_content,
            html_message=html_content,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[customer.profile.user.email],
            fail_silently=False,
        )
    except Exception as e:
        print(f"Error sending confirmation email: {e}")

def send_payment_success_email(customer, plan, subscription, payment):
    """Send email when payment is successful"""
    subject = f"Payment Successful - {plan.name} Subscription"
    
    html_content = f"""
    <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto;">
        <div style="background: linear-gradient(135deg, #28a745 0%, #20c997 100%); color: white; padding: 20px; text-align: center;">
            <h1>🎉 Payment Successful!</h1>
        </div>
        
        <div style="padding: 20px; background: #f8f9fa;">
            <h2>Hello {customer.profile.user.get_full_name() or customer.profile.user.username}!</h2>
            
            <p>Great news! Your payment has been processed successfully.</p>
            
            <div style="background: white; padding: 15px; border-radius: 8px; margin: 20px 0; border: 2px solid #28a745;">
                <h3 style="color: #28a745; margin: 0;">Payment Details</h3>
                <p><strong>Transaction ID:</strong> {payment.transaction_id}</p>
                <p><strong>Amount:</strong> PKR {payment.amount}</p>
                <p><strong>Payment Method:</strong> {payment.get_payment_method_display()}</p>
                <p><strong>Date:</strong> {payment.payment_date.strftime('%B %d, %Y at %I:%M %p')}</p>
            </div>
            
            <div style="background: white; padding: 15px; border-radius: 8px; margin: 20px 0;">
                <h3 style="color: #667eea; margin: 0;">Subscription Details</h3>
                <p><strong>Plan:</strong> {plan.name}</p>
                <p><strong>Start Date:</strong> {subscription.start_date.strftime('%B %d, %Y')}</p>
                <p><strong>End Date:</strong> {subscription.end_date.strftime('%B %d, %Y')}</p>
                <p><strong>Status:</strong> <span style="color: #28a745;">Active</span></p>
            </div>
            
            <p>Your subscription is now being activated. You'll receive another email shortly with your welcome information and access details.</p>
            
            <p>Thank you for choosing FitnessHub!</p>
            
            <p>Best regards,<br>The FitnessHub Team</p>
        </div>
        
        <div style="background: #667eea; color: white; padding: 15px; text-align: center; font-size: 12px;">
            <p>© 2024 FitnessHub. All rights reserved.</p>
        </div>
    </div>
    """
    
    try:
        send_mail(
            subject=subject,
            message=f"Payment successful for {plan.name} subscription. Transaction ID: {payment.transaction_id}",
            html_message=html_content,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[customer.profile.user.email],
            fail_silently=False,
        )
    except Exception as e:
        print(f"Error sending payment success email: {e}")

def send_payment_failure_email(customer, plan, transaction_id):
    """Send email when payment fails"""
    subject = f"Payment Failed - {plan.name} Subscription"
    
    html_content = f"""
    <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto;">
        <div style="background: linear-gradient(135deg, #dc3545 0%, #c82333 100%); color: white; padding: 20px; text-align: center;">
            <h1>❌ Payment Failed</h1>
        </div>
        
        <div style="padding: 20px; background: #f8f9fa;">
            <h2>Hello {customer.profile.user.get_full_name() or customer.profile.user.username},</h2>
            
            <p>Unfortunately, your payment for the <strong>{plan.name}</strong> subscription could not be processed.</p>
            
            <div style="background: white; padding: 15px; border-radius: 8px; margin: 20px 0; border: 2px solid #dc3545;">
                <h3 style="color: #dc3545; margin: 0;">Payment Information</h3>
                <p><strong>Plan:</strong> {plan.name}</p>
                <p><strong>Amount:</strong> PKR {plan.price}</p>
                <p><strong>Transaction ID:</strong> {transaction_id}</p>
                <p><strong>Status:</strong> <span style="color: #dc3545;">Failed</span></p>
            </div>
            
            <div style="margin: 20px 0; padding: 15px; background: #fff3cd; border-left: 4px solid #ffc107; border-radius: 4px;">
                <p style="margin: 0; color: #856404;"><strong>What's Next?</strong></p>
                <p style="margin: 5px 0; color: #856404;">• Check your payment details and try again</p>
                <p style="margin: 5px 0; color: #856404;">• Contact your bank if you continue to experience issues</p>
                <p style="margin: 5px 0; color: #856404;">• Reach out to our support team for assistance</p>
            </div>
            
            <p>If you continue to experience issues, please don't hesitate to contact our support team.</p>
            
            <p>Best regards,<br>The FitnessHub Team</p>
        </div>
        
        <div style="background: #667eea; color: white; padding: 15px; text-align: center; font-size: 12px;">
            <p>© 2024 FitnessHub. All rights reserved.</p>
        </div>
    </div>
    """
    
    try:
        send_mail(
            subject=subject,
            message=f"Payment failed for {plan.name} subscription. Transaction ID: {transaction_id}. Please try again.",
            html_message=html_content,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[customer.profile.user.email],
            fail_silently=False,
        )
    except Exception as e:
        print(f"Error sending payment failure email: {e}")

def send_subscription_welcome_email(customer, plan, subscription):
    """Send welcome email with subscription details"""
    subject = f"Welcome to {plan.name}! Your Subscription is Active"
    
    # Build features list
    features = []
    if plan.workout_videos:
        features.append("✅ Access to Workout Videos")
    if plan.meal_plans:
        features.append("✅ Personalized Meal Plans")
    if plan.trainer_support:
        features.append("✅ Personal Trainer Support")
    if plan.progress_tracking:
        features.append("✅ Progress Tracking Tools")
    if plan.live_sessions:
        features.append("✅ Live Group Sessions")
    if plan.personal_sessions:
        features.append("✅ 1-on-1 Personal Sessions")
    if plan.nutrition_guidance:
        features.append("✅ Nutrition Guidance")
    if plan.premium_content:
        features.append("✅ Premium Content Access")
    
    features_html = "<br>".join(features)
    
    html_content = f"""
    <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto;">
        <div style="background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white; padding: 20px; text-align: center;">
            <h1>🎉 Welcome to FitnessHub!</h1>
            <h2>Your {plan.name} Subscription is Active</h2>
        </div>
        
        <div style="padding: 20px; background: #f8f9fa;">
            <h2>Hello {customer.profile.user.get_full_name() or customer.profile.user.username}!</h2>
            
            <p>Congratulations! Your <strong>{plan.name}</strong> subscription is now active and ready to use.</p>
            
            <div style="background: white; padding: 15px; border-radius: 8px; margin: 20px 0; border: 2px solid #28a745;">
                <h3 style="color: #28a745; margin: 0;">🎯 Your Plan Features</h3>
                <div style="margin: 10px 0; line-height: 1.6;">
                    {features_html}
                </div>
            </div>
            
            <div style="background: white; padding: 15px; border-radius: 8px; margin: 20px 0;">
                <h3 style="color: #667eea; margin: 0;">📅 Subscription Details</h3>
                <p><strong>Plan:</strong> {plan.name}</p>
                <p><strong>Active Until:</strong> {subscription.end_date.strftime('%B %d, %Y')}</p>
                <p><strong>Days Remaining:</strong> {subscription.days_remaining} days</p>
                <p><strong>Auto-Renewal:</strong> {'Enabled' if subscription.auto_renew else 'Disabled'}</p>
            </div>
            
            {"<div style='background: #e8f5e8; padding: 15px; border-radius: 8px; margin: 20px 0; border-left: 4px solid #28a745;'><p style='margin: 0; color: #155724;'><strong>🏃‍♂️ Personal Trainer Assigned!</strong></p><p style='margin: 5px 0; color: #155724;'>Since you have a personal training plan, we're assigning you a certified trainer. They will contact you soon to schedule your first session!</p></div>" if plan.trainer_support else ""}
            
            <div style="margin: 20px 0; padding: 15px; background: #e3f2fd; border-left: 4px solid #2196f3; border-radius: 4px;">
                <p style="margin: 0; color: #1976d2;"><strong>🚀 Getting Started:</strong></p>
                <p style="margin: 5px 0; color: #1976d2;">• Log into your dashboard to explore your new features</p>
                <p style="margin: 5px 0; color: #1976d2;">• Set up your fitness goals and track your progress</p>
                <p style="margin: 5px 0; color: #1976d2;">• Download resources and start your workout routines</p>
                {"<p style='margin: 5px 0; color: #1976d2;'>• Wait for your trainer to contact you for session scheduling</p>" if plan.trainer_support else ""}
            </div>
            
            <p>We're excited to be part of your fitness journey! If you have any questions, our support team is here to help.</p>
            
            <p>Best regards,<br>The FitnessHub Team</p>
        </div>
        
        <div style="background: #667eea; color: white; padding: 15px; text-align: center; font-size: 12px;">
            <p>© 2024 FitnessHub. All rights reserved.</p>
            <p>Questions? Contact us at support@fitnesshub.com</p>
        </div>
    </div>
    """
    
    try:
        send_mail(
            subject=subject,
            message=f"Welcome to {plan.name}! Your subscription is now active.",
            html_message=html_content,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[customer.profile.user.email],
            fail_silently=False,
        )
    except Exception as e:
        print(f"Error sending welcome email: {e}")

def assign_trainer_for_subscription(customer, subscription):
    """Assign trainer for personal training subscriptions"""
    try:
        from django.db.models import Count, Q
        
        # Find available trainer with least assignments
        available_trainer = Trainer.objects.annotate(
            assignment_count=Count('assigned_customers', filter=Q(assigned_customers__is_active=True))
        ).filter(
            is_verified=True
        ).order_by('assignment_count').first()
        
        if available_trainer:
            # Check if customer already has trainer assignment
            trainer_assignment, assignment_created = TrainerAssignment.objects.get_or_create(
                customer=customer,
                defaults={
                    'trainer': available_trainer,
                    'assigned_date': timezone.now(),
                    'is_active': True,
                    'notes': f"Automatically assigned with {subscription.plan.name} subscription."
                }
            )
            
            if not assignment_created:
                # Update existing assignment
                trainer_assignment.trainer = available_trainer
                trainer_assignment.is_active = True
                trainer_assignment.notes = f"Reassigned with {subscription.plan.name} subscription upgrade."
                trainer_assignment.save()
            
            # Send trainer assignment notification
            Notification.objects.create(
                customer=customer,
                title="Trainer Assigned",
                message=f"You have been assigned to trainer {available_trainer.profile.user.get_full_name()}. They will contact you soon!",
                notification_type='trainer',
            )
            
    except Exception as e:
        print(f"Error assigning trainer: {e}")  # Log the error but don't fail the subscription